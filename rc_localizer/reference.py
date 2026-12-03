"""Analyse an English file against an existing translation (e.g. the German one) to learn conventions."""
from __future__ import annotations
import difflib
import re
from collections import Counter, defaultdict
from typing import Dict, List, Set, Tuple

from .languages import localize_header, LANGS
from .protect import Protector, classify
from .rc_file import ParsedRC, split_eol
from .writer import FAIL_RE


def mask(lines: List[str], units) -> List[str]:
    spans = defaultdict(list)
    for u in units:
        spans[u.line].append((u.start, u.end))
    out = []
    for i, l in enumerate(lines):
        body, eol = split_eol(l)
        for a, b in sorted(spans.get(i, []), reverse=True):
            body = body[:a] + "\x00" + body[b:]
        out.append(body + eol)
    return out


def analyze(en: ParsedRC, ref: ParsedRC, protector: Protector) -> dict:
    A: dict = {"english_lines": len(en.lines), "reference_lines": len(ref.lines),
               "english_units": len(en.units), "reference_units": len(ref.units)}
    A["encoding"] = {"english": f"{en.encoding}{' +BOM' if en.bom else ''}", "reference": f"{ref.encoding}{' +BOM' if ref.bom else ''}",
                     "english_code_page": en.code_page, "reference_code_page": ref.code_page,
                     "english_crlf_lines": en.crlf, "reference_crlf_lines": ref.crlf}
    sk_en = [u.uid.split("@")[0] + "@" + str(u.line) for u in en.units]
    sk_rf = [u.uid.split("@")[0] + "@" + str(u.line) for u in ref.units]
    A["units_aligned"] = sk_en == sk_rf
    pairs = list(zip(en.units, ref.units)) if A["units_aligned"] else []
    translated, unchanged = [], []
    ph_mismatch = []
    by_en = defaultdict(set)
    for e, r in pairs:
        if e.raw != r.raw:
            translated.append(e.uid)
            by_en[e.raw].add(r.raw)
        else:
            unchanged.append({"uid": e.uid, "text": e.raw, "heuristic_skip": classify(e.raw, protector.protect(e.raw)) or None})
        if Counter(protector.spans(e.raw)) != Counter(protector.spans(r.raw)):
            ph_mismatch.append({"uid": e.uid, "en": e.raw, "ref": r.raw})
    A["translated_units"] = len(translated)
    A["unchanged_units"] = unchanged
    A["unchanged_not_explained_by_heuristics"] = [x for x in unchanged if not x["heuristic_skip"]]
    A["placeholder_mismatches_in_reference"] = ph_mismatch
    A["inconsistent_reference_translations"] = {k: sorted(v) for k, v in by_en.items() if len(v) > 1}
    # structural differences outside translatable strings
    me, mr = mask(en.lines, en.units), mask(ref.lines, ref.units)
    diffs = []
    if len(me) == len(mr):
        for i, (a, b) in enumerate(zip(me, mr)):
            if a != b:
                diffs.append({"line": i + 1, "english": a.rstrip()[:160], "reference": b.rstrip()[:160]})
    A["structural_differences"] = diffs
    # classify: header (expected, automated) vs other (not reproducible, report only)
    de = LANGS.get("de-DE")
    hdr = [d for d in diffs if localize_header(d["english"], de) == d["reference"]] if de else []
    A["header_edits_reproduced_by_tool"] = len(hdr)
    A["other_structural_differences"] = [d for d in diffs if d not in hdr]
    return A


def hints_and_allowed_same(en: ParsedRC, ref: ParsedRC) -> Tuple[Dict[str, str], Set[str]]:
    hints, same = {}, set()
    if len(en.units) != len(ref.units):
        return hints, same
    for e, r in zip(en.units, ref.units):
        if e.raw != r.raw:
            hints[e.uid] = r.raw
        else:
            same.add(e.raw)
    return hints, same


def to_markdown(A: dict) -> str:
    L = ["# Reference analysis (English vs reference translation)", ""]
    L += [f"- Lines: English {A['english_lines']} / reference {A['reference_lines']}",
          f"- Translatable units: English {A['english_units']} / reference {A['reference_units']} (aligned by position: {A['units_aligned']})",
          f"- Encoding: {A['encoding']}",
          f"- Units translated in reference: {A['translated_units']}; unchanged: {len(A['unchanged_units'])}",
          f"- Header edits (LANGUAGE / AFX_TARG) reproduced automatically: {A['header_edits_reproduced_by_tool']}",
          ""]
    L += ["## Unchanged in reference", ""]
    for x in A["unchanged_units"]:
        L.append(f"- `{x['uid']}` \"{x['text']}\" - " + (f"tool skips: {x['heuristic_skip']}" if x["heuristic_skip"] else "translated by tool; same-as-English tolerated"))
    L += ["", "## Structural differences outside strings that are NOT reproduced (report only)", ""]
    for d in A["other_structural_differences"] or []:
        L.append(f"- line {d['line']}: `{d['english']}` -> `{d['reference']}`")
    if not A["other_structural_differences"]:
        L.append("- none")
    L += ["", "## Reference quality observations", "",
          f"- Placeholder mismatches between English and reference: {len(A['placeholder_mismatches_in_reference'])}",
          f"- Identical English strings translated inconsistently: {len(A['inconsistent_reference_translations'])}"]
    for k, v in A["inconsistent_reference_translations"].items():
        L.append(f"  - \"{k}\" -> " + " | ".join(f'"{x}"' for x in v))
    return "\n".join(L) + "\n"
