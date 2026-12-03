"""Reading, parsing and (byte-exact) writing of .rc files. No translation logic here."""
from __future__ import annotations
import codecs
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

LINE_RE = re.compile(r"[^\r\n]*(?:\r\n|\n|\r)|[^\r\n]+")
_BOMS = [(codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be")]

DIALOG_KINDS = {"DIALOG", "DIALOGEX"}
MENU_KINDS = {"MENU", "MENUEX"}
HEADER_RE = re.compile(
    r"^(?:(?P<id>[^\s\"]+)\s+)?(?P<kind>DIALOGEX|DIALOG|MENUEX|MENU|STRINGTABLE|TEXTINCLUDE|VERSIONINFO|"
    r"ACCELERATORS|TOOLBAR|DESIGNINFO|RCDATA|POPUP)\b")
CTRL_PREFIX = re.compile(
    r"^\s*(LTEXT|RTEXT|CTEXT|GROUPBOX|PUSHBUTTON|DEFPUSHBUTTON|CHECKBOX|AUTOCHECKBOX|RADIOBUTTON|"
    r"AUTORADIOBUTTON|STATE3|AUTO3STATE|CONTROL)\s+L?$")
MENU_PREFIX = re.compile(r"^\s*(MENUITEM|POPUP)\s+L?$")
CAPTION_PREFIX = re.compile(r"^\s*CAPTION\s+L?$")
STR_ID = re.compile(r"^\s*([A-Za-z_]\w*|\d+)\s*(?=L?\"|$|//)")
BEGIN_RE = re.compile(r"^\s*(BEGIN|\{)\s*(//.*)?$")
END_RE = re.compile(r"^\s*(END|\})\s*(//.*)?$")


@dataclass
class Unit:
    uid: str
    kind: str          # dialog | caption | menu | stringtable
    res_id: str
    ctl: str
    line: int          # 0-based line index
    start: int         # char offsets of the literal *body* (between the quotes)
    end: int
    raw: str           # body exactly as in the file (still RC-escaped)
    fragment: bool = False


@dataclass
class ParsedRC:
    path: str
    lines: List[str]
    encoding: str
    bom: bytes
    code_page: Optional[int]
    units: List[Unit]

    @property
    def crlf(self) -> int:
        return sum(1 for l in self.lines if l.endswith("\r\n"))

    @property
    def lf_only(self) -> int:
        return sum(1 for l in self.lines if l.endswith("\n") and not l.endswith("\r\n"))


def decode_bytes(raw: bytes) -> Tuple[str, str, bytes]:
    """Strict decode. Raises UnicodeDecodeError for invalid UTF-8 without BOM *and* cp1252 failure."""
    for bom, enc in _BOMS:
        if raw.startswith(bom):
            return raw[len(bom):].decode(enc), enc, bom
    try:
        return raw.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        return raw.decode("cp1252"), "cp1252", b""


def split_eol(line: str) -> Tuple[str, str]:
    m = re.search(r"(\r\n|\n|\r)$", line)
    return (line[:m.start()], m.group(1)) if m else (line, "")


def scan_literals(s: str) -> List[Tuple[int, int]]:
    """Return (start, end) of every string-literal body on a line; honours "" and backslash
    escapes and ignores // and /* */ comments."""
    spans, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c == "/" and s.startswith("//", i):
            break
        if c == "/" and s.startswith("/*", i):
            j = s.find("*/", i + 2)
            if j < 0:
                break
            i = j + 2
            continue
        if c == '"':
            j = i + 1
            while j < n:
                if s[j] == "\\":
                    j += 2
                    continue
                if s[j] == '"':
                    if j + 1 < n and s[j + 1] == '"':
                        j += 2
                        continue
                    break
                j += 1
            if j >= n:
                break
            spans.append((i + 1, j))
            i = j + 1
            continue
        i += 1
    return spans


def parse_text(text: str, path: str = "", encoding: str = "utf-8", bom: bytes = b"") -> ParsedRC:
    lines = LINE_RE.findall(text)
    units: List[Unit] = []
    stack: List[Tuple[str, str]] = []
    pending: Optional[Tuple[str, str]] = None
    entry: Optional[dict] = None
    code_page: Optional[int] = None

    def flush():
        nonlocal entry
        if entry and entry["spans"]:
            sp = entry["spans"]
            for k, (ln, a, b) in enumerate(sp):
                suffix = "" if len(sp) == 1 else f"#{k + 1}"
                body = split_eol(lines[ln])[0][a:b]
                units.append(Unit(f"STR:{entry['id']}{suffix}@L{ln + 1}", "stringtable", "STRINGTABLE",
                                  entry["id"], ln, a, b, body, fragment=len(sp) > 1))
        entry = None

    for i, full in enumerate(lines):
        s, _ = split_eol(full)
        st = s.strip()
        if st.startswith("#"):
            m = re.match(r"#\s*pragma\s+code_page\(\s*(\d+)\s*\)", st)
            if m:
                code_page = int(m.group(1))
            continue
        if not stack:
            if s and not s[0].isspace():
                m = HEADER_RE.match(s)
                if m:
                    pending = (m.group("kind"), m.group("id") or "")
                    continue
            if pending and pending[0] in DIALOG_KINDS:
                lits = scan_literals(s)
                if lits and CAPTION_PREFIX.match(s[:lits[0][0] - 1]):
                    a, b = lits[0]
                    units.append(Unit(f"{pending[1]}:CAPTION@L{i + 1}", "caption", pending[1], "CAPTION",
                                      i, a, b, s[a:b]))
        if BEGIN_RE.match(s):
            stack.append(pending or (stack[-1] if stack else ("", "")))
            pending = None
            continue
        if END_RE.match(s):
            flush()
            if stack:
                stack.pop()
            continue
        if not stack:
            continue
        kind, rid = stack[-1]
        lits = scan_literals(s)
        if kind in DIALOG_KINDS and lits:
            a, b = lits[0]
            m = CTRL_PREFIX.match(s[:a - 1])
            if m:
                m2 = re.match(r"\s*,\s*([A-Za-z_]\w*|-?\d+)", s[b + 1:])
                ctl = m2.group(1) if m2 else m.group(1)
                units.append(Unit(f"{rid}:{ctl}@L{i + 1}", "dialog", rid, ctl, i, a, b, s[a:b]))
        elif kind in MENU_KINDS and lits:
            a, b = lits[0]
            if MENU_PREFIX.match(s[:a - 1]):
                m2 = re.match(r"\s*,\s*([A-Za-z_]\w*|-?\d+)", s[b + 1:])
                units.append(Unit(f"{rid}:{m2.group(1) if m2 else 'item'}@L{i + 1}", "menu", rid,
                                  m2.group(1) if m2 else "item", i, a, b, s[a:b]))
        elif kind == "STRINGTABLE":
            m = STR_ID.match(s)
            if m and m.group(1) != "L":
                flush()
                entry = {"id": m.group(1), "spans": []}
            if entry is not None:
                for a, b in lits:
                    entry["spans"].append((i, a, b))
    flush()
    return ParsedRC(path, lines, encoding, bom, code_page, units)


def parse_file(path) -> ParsedRC:
    text, enc, bom = decode_bytes(Path(path).read_bytes())
    return parse_text(text, str(path), enc, bom)


def encode_lines(lines: List[str], encoding: str, bom: bytes) -> bytes:
    return bom + "".join(lines).encode(encoding)
