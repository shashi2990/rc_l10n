"""Builds the output file by patching string bodies in the ORIGINAL lines (never regenerates the file)."""
from __future__ import annotations
import re
from collections import defaultdict
from typing import Dict, List, Tuple

from .engine import UnitResult
from .languages import Lang, localize_header
from .rc_file import ParsedRC, Unit, split_eol

FAIL_MARK = "// [L10N-FAILED"
FAIL_RE = re.compile(r"[ \t]*// \[L10N-FAILED[^\r\n]*")


def apply_translations(src: ParsedRC, units: List[Unit], results: Dict[str, UnitResult], lang: Lang) -> List[str]:
    by_line = defaultdict(list)
    for u in units:
        by_line[u.line].append(u)
    out = list(src.lines)
    for i, line in enumerate(out):
        body, eol = split_eol(line)
        us = by_line.get(i)
        if not us:
            out[i] = localize_header(body, lang) + eol
            continue
        failed = []
        for u in sorted(us, key=lambda x: -x.start):
            r = results[u.uid]
            if r.status == "translated":
                body = body[:u.start] + r.output_raw + body[u.end:]
            elif r.status == "failed":
                failed.append(u.uid)
        if failed:
            body += f"  {FAIL_MARK}:{lang.code}] kept English: {', '.join(reversed(failed))}"
        out[i] = body + eol
    return out


def choose_output_encoding(src: ParsedRC, new_lines: List[str]) -> Tuple[str, bytes, List[str]]:
    """Keep source encoding/BOM. If the result is no longer representable (or UTF-8 content would be
    mis-read because no code_page pragma/BOM exists) upgrade deliberately and say so."""
    notes = []
    text = "".join(new_lines)
    enc, bom = src.encoding, src.bom
    if enc == "cp1252":
        try:
            text.encode("cp1252")
        except UnicodeEncodeError:
            enc, bom = "utf-8", b"\xef\xbb\xbf"
            notes.append("source was cp1252 and target text is not representable: wrote UTF-8 with BOM")
    if enc == "utf-8" and not bom and not text.isascii() and src.code_page != 65001:
        bom = b"\xef\xbb\xbf"
        notes.append("non-ASCII output without '#pragma code_page(65001)': added UTF-8 BOM so rc.exe reads it correctly")
    return enc, bom, notes
