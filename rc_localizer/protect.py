"""Placeholder / escape / glossary protection. Technical content is swapped for opaque
tokens before translation and swapped back afterwards, so providers can never alter it."""
from __future__ import annotations
import re
from collections import Counter
from dataclasses import dataclass
from typing import List, Sequence

TOKEN_RE = re.compile(r"⟦(\d+)⟧")

_ESC = r'""|\\(?:x[0-9A-Fa-f]{1,4}|[0-7]{1,3}|.)'
_PRINTF = (r"%(?:\d+\$)?[-+ 0#]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|ll|l|j|z|t|L|I32|I64|I|w)?[diouxXeEfgGaAcCsSpn]")
_FMTMSG = r"%\d+!(?:[-+ 0#]*\d*(?:\.\d+)?[A-Za-z]*)!"
_NUMERIC = r"%%|%\d{1,2}(?![\d!])"
_BRACE = r"\{[A-Za-z_0-9.:,#\-]*\}"
_VARS = r"\$\([A-Za-z_0-9]+\)|\$\{[^}\s]+\}"
_TAGS = r"</?[A-Za-z][^<>\n]{0,40}>"
_AMP = r"&&"
BASE = "|".join([_ESC, _FMTMSG, _PRINTF, _NUMERIC, _BRACE, _VARS, _TAGS, _AMP])


@dataclass
class Protected:
    text: str            # core text with ⟦n⟧ tokens (no lead/trail whitespace)
    tokens: List[str]    # raw substrings, index == token number
    lead: str
    trail: str


class Protector:
    def __init__(self, do_not_translate: Sequence[str] = (), extra_patterns: Sequence[str] = ()):
        terms = sorted(set(do_not_translate), key=len, reverse=True)
        parts = [BASE] + list(extra_patterns)
        if terms:
            parts.append(r"(?<![A-Za-z0-9])(?:" + "|".join(re.escape(t) for t in terms) + r")(?![A-Za-z0-9])")
        self.rx = re.compile("|".join(parts))
        self.terms = terms

    def protect(self, raw: str) -> Protected:
        body = raw.strip()
        lead = raw[: len(raw) - len(raw.lstrip())]
        trail = raw[len(raw.rstrip()):]
        tokens: List[str] = []

        def sub(m):
            tokens.append(m.group(0))
            return f"⟦{len(tokens) - 1}⟧"
        return Protected(self.rx.sub(sub, body), tokens, lead, trail)

    def spans(self, raw: str) -> List[str]:
        return [m.group(0) for m in self.rx.finditer(raw)]

    def restore(self, translated: str, p: Protected) -> str:
        """Provider text (with tokens) -> RC-safe raw body."""
        t = " ".join(translated.split("\n")).replace("\r", " ").strip()
        # escape anything the provider introduced outside tokens
        pieces = TOKEN_RE.split(t)  # text, idx, text, idx, ...
        out = []
        for k, piece in enumerate(pieces):
            if k % 2:
                out.append(p.tokens[int(piece)])
            else:
                out.append(piece.replace("\\", "\\\\").replace('"', '""'))
        return p.lead + "".join(out) + p.trail

    @staticmethod
    def tokens_ok(p: Protected, translated: str) -> bool:
        return Counter(TOKEN_RE.findall(translated)) == Counter(str(i) for i in range(len(p.tokens)))


_GUID = re.compile(r"^\{?[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}?$")
_PATHLIKE = re.compile(r"(\\\\|/).*\.\w{1,5}$|^\w+\.\w{2,5}$|^https?://|^[\w.+-]+@[\w-]+\.\w+$")
_IDENT = re.compile(r"^(?:[A-Za-z]+\d+|[A-Z][A-Z0-9_]{2,}|(?:IDC|IDS|IDD|IDI|IDR|AT)_[A-Za-z0-9_]+)$")


def classify(raw: str, p: Protected) -> str:
    """'' = translate, otherwise the reason this string is intentionally left untouched."""
    core = p.text
    bare = TOKEN_RE.sub("", core).strip()
    if not raw.strip():
        return "empty"
    if not re.search(r"[^\W\d_]", bare):
        return "no_letters" if p.tokens == [] or not any(re.search(r"[^\W\d_]", t) for t in p.tokens) else "only_protected_terms"
    if _GUID.match(raw.strip()):
        return "guid"
    if _PATHLIKE.search(raw.strip()):
        return "path_or_url"
    if _IDENT.match(raw.strip()):
        return "identifier_like"
    return ""
