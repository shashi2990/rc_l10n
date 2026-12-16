"""Independent validation of a generated file against the English source. Re-parses the OUTPUT
from disk, so it checks what was actually written, not what the engine believes it wrote."""
from __future__ import annotations
import difflib
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

from .engine import UnitResult
from .languages import Lang, localize_header
from .protect import Protector
from .rc_file import ParsedRC, decode_bytes, parse_text
from .reference import mask
from .writer import FAIL_RE

CHECKS = ["encoding", "line_order", "structure", "completeness", "placeholders", "translation_failures", "quality"]
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass
class Issue:
    check: str
    severity: str   # error | warning | info
    message: str
    uid: str = ""
    line: int = 0


@dataclass
class LangReport:
    code: str
    path: str
    issues: List[Issue] = field(default_factory=list)
    stats: Dict[str, object] = field(default_factory=dict)

    def add(self, *a, **k):
        self.issues.append(Issue(*a, **k))

    def status(self, check: str) -> str:
        sev = {i.severity for i in self.issues if i.check == check}
        return "FAIL" if "error" in sev else ("WARN" if "warning" in sev else "PASS")

    @property
    def errors(self):
        return sum(i.severity == "error" for i in self.issues)

    @property
    def warnings(self):
        return sum(i.severity == "warning" for i in self.issues)

    @property
    def passed(self):
        return self.errors == 0


def _amp(raw: str) -> int:
    return raw.replace("&&", "").count("&")


def validate_language(src: ParsedRC, out_path: str, results: Dict[str, UnitResult], lang: Lang,
                      protector: Protector, allowed_same: Set[str], reference: Optional[ParsedRC] = None,
                      glossary_terms=(), max_ratio=3.0, extra_notes=()) -> LangReport:
    R = LangReport(lang.code, str(out_path))
    for n in extra_notes:
        R.add("encoding", "info", n)
    try:
        raw = Path(out_path).read_bytes()
    except OSError as exc:
        R.add("completeness", "error", f"cannot read output file: {exc}")
        return R

    # ---- 1. encoding -------------------------------------------------------------------------
    try:
        text, enc, bom = decode_bytes(raw)
        if enc == "cp1252" and not src.encoding == "cp1252":
            R.add("encoding", "error", "output is not valid UTF-8 (fell back to cp1252)")
    except UnicodeDecodeError as e:
        R.add("encoding", "error", f"cannot decode output: {e}")
        return R
    if bom != src.bom and not (not src.bom and bom == b"\xef\xbb\xbf"):
        R.add("encoding", "error", f"BOM changed (source {src.bom!r}, output {bom!r})")
    if "\ufffd" in text:
        R.add("encoding", "error", "contains U+FFFD replacement character (corrupted text)")
    if _CTRL.search(text):
        R.add("encoding", "error", "contains control characters (NUL etc.)")
    out = parse_text(text, str(out_path), enc, bom)
    if (out.crlf, out.lf_only) != (src.crlf, src.lf_only):
        R.add("encoding", "error", f"line endings changed (CRLF {src.crlf}->{out.crlf}, LF {src.lf_only}->{out.lf_only})")
    if not text.isascii() and enc == "utf-8" and not bom and out.code_page != 65001:
        R.add("encoding", "error", "non-ASCII UTF-8 without BOM and without #pragma code_page(65001)")
    if out.code_page != src.code_page:
        R.add("encoding", "error", f"code_page pragma changed {src.code_page}->{out.code_page}")

    # ---- 2. line count / ordering --------------------------------------------------------------
    if len(out.lines) != len(src.lines):
        R.add("line_order", "error", f"line count {len(src.lines)} -> {len(out.lines)}")
    if [u.uid for u in out.units] != [u.uid for u in src.units]:
        R.add("line_order", "error", "translatable-unit sequence (ids/positions) differs from source")
    out_by_uid = {u.uid: u for u in out.units}

    # ---- 3. structure: everything outside string bodies must be identical (modulo header edits) -
    if len(out.lines) == len(src.lines) and len(out.units) == len(src.units):
        exp = mask([localize_header(l, lang) for l in src.lines], src.units)
        got = mask([FAIL_RE.sub("", l) if "L10N-FAILED" in l else l for l in out.lines], out.units)
        bad = [i for i, (a, b) in enumerate(zip(exp, got)) if a != b]
        for i in bad[:20]:
            R.add("structure", "error", f"non-string content changed: expected {exp[i].rstrip()[:90]!r} got {got[i].rstrip()[:90]!r}", line=i + 1)
        if len(bad) > 20:
            R.add("structure", "error", f"... and {len(bad) - 20} more structural differences")
        # LANGUAGE header present and correct
        if not any(lang.lang in l and lang.sublang in l for l in out.lines):
            R.add("structure", "error", f"LANGUAGE {lang.lang}, {lang.sublang} not found")
    else:
        R.add("structure", "error", "structure check skipped: line/unit count mismatch")

    # ---- 4/5. completeness + per-string content / placeholders ----------------------------------
    cnt = Counter()
    sims = []
    ref_by_uid = {}
    if reference and len(reference.units) == len(src.units):
        ref_by_uid = {e.uid: r for e, r in zip(src.units, reference.units)}
    script = re.compile(lang.script) if lang.script else None
    for u in src.units:
        r = results.get(u.uid)
        o = out_by_uid.get(u.uid)
        if r is None:
            R.add("completeness", "error", "no translation result recorded", u.uid, u.line + 1)
            continue
        if o is None:
            R.add("completeness", "error", "unit missing in output", u.uid, u.line + 1)
            continue
        cnt[r.status] += 1
        line = u.line + 1
        if r.status == "skipped":
            if o.raw != u.raw:
                R.add("completeness", "error", "string marked skipped but changed in output", u.uid, line)
            continue
        if r.status == "failed":
            R.add("translation_failures", "error", f"not translated, English kept: {r.reason}", u.uid, line)
            if o.raw != u.raw:
                R.add("completeness", "error", "failed string differs from English source", u.uid, line)
            if "L10N-FAILED" not in out.lines[u.line]:
                R.add("completeness", "error", "failure not recorded in output file", u.uid, line)
            continue
        # translated
        if o.raw != r.output_raw:
            R.add("completeness", "error", "output text differs from recorded translation", u.uid, line)
        if not o.raw.strip():
            R.add("completeness", "error", "empty string inserted", u.uid, line)
            continue
        if Counter(protector.spans(u.raw)) != Counter(protector.spans(o.raw)):
            R.add("placeholders", "error",
                  f"protected tokens differ: {sorted(Counter(protector.spans(u.raw)).items())} vs {sorted(Counter(protector.spans(o.raw)).items())}",
                  u.uid, line)
        for t in glossary_terms:
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])", u.raw) and t not in o.raw:
                R.add("placeholders", "error", f"do-not-translate term '{t}' missing", u.uid, line)
        if _amp(u.raw) != _amp(o.raw):
            R.add("placeholders", "warning", f"mnemonic '&' count {_amp(u.raw)} -> {_amp(o.raw)}", u.uid, line)
        if (u.raw[:len(u.raw) - len(u.raw.lstrip())], u.raw[len(u.raw.rstrip()):]) != \
           (o.raw[:len(o.raw) - len(o.raw.lstrip())], o.raw[len(o.raw.rstrip()):]):
            R.add("quality", "warning", "leading/trailing whitespace differs from source", u.uid, line)
        if o.raw == u.raw and u.raw not in allowed_same:
            R.add("quality", "warning", "translation identical to English (untranslated?)", u.uid, line)
        a, b = len(u.raw.strip()), len(o.raw.strip())
        if a >= 8 and b / a > max_ratio:
            R.add("quality", "warning", f"translation {b / a:.1f}x longer than source (UI truncation risk)", u.uid, line)
        if script and re.search(r"[A-Za-z]{4,}", re.sub(r"⟦\d+⟧", "", protector.protect(u.raw).text)) and not script.search(o.raw):
            R.add("quality", "warning", f"no {lang.name} script characters found", u.uid, line)
        rf = ref_by_uid.get(u.uid)
        if rf is not None:
            sims.append(difflib.SequenceMatcher(None, o.raw, rf.raw).ratio())
    if not out_by_uid.keys() >= {u.uid for u in src.units}:
        R.add("completeness", "error", "some source units are absent from the output")
    R.stats = {"units": len(src.units), "translated": cnt["translated"], "skipped": cnt["skipped"], "failed": cnt["failed"],
               "lines": len(out.lines), "bytes": len(raw), "encoding": enc + (" +BOM" if bom else "")}
    if sims:
        R.stats["reference_similarity_avg"] = round(sum(sims) / len(sims), 3)
        R.stats["reference_exact_matches"] = sum(1 for s in sims if s == 1.0)
    return R
