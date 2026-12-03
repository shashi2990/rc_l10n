from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
from typing import Dict, List

from .engine import UnitResult
from .validate import CHECKS, LangReport


def write_reports(out_dir: Path, source_name: str, reports: List[LangReport], results: Dict[str, Dict[str, UnitResult]],
                  meta: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = {"source": source_name, "meta": meta, "languages": {}}
    for r in reports:
        res = results[r.code]
        data["languages"][r.code] = {
            "passed": r.passed, "errors": r.errors, "warnings": r.warnings, "stats": r.stats, "path": r.path,
            "checks": {c: r.status(c) for c in CHECKS},
            "skipped_reasons": dict(Counter(x.reason for x in res.values() if x.status == "skipped")),
            "failed_strings": [{"uid": x.uid, "source": x.source_raw, "error": x.reason} for x in res.values() if x.status == "failed"],
            "issues": [i.__dict__ for i in r.issues],
        }
    (out_dir / "validation_report.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    L = [f"# Localisation report - {source_name}", "", f"Provider: `{meta.get('provider')}`  |  Generated languages: {len(reports)}", "",
         "| Language | Result | Translated | Skipped | Failed | Errors | Warnings | " + " | ".join(CHECKS) + " |",
         "|---|---|---|---|---|---|---|" + "---|" * len(CHECKS)]
    for r in reports:
        s = r.stats
        L.append(f"| {r.code} | {'PASS' if r.passed else 'FAIL'} | {s.get('translated', '-')} | {s.get('skipped', '-')} | "
                 f"{s.get('failed', '-')} | {r.errors} | {r.warnings} | " + " | ".join(r.status(c) for c in CHECKS) + " |")
    first = next(iter(results.values()))
    reasons = Counter(x.reason for x in first.values() if x.status == "skipped")
    L += ["", "## Strings intentionally not translated (identical for every language)", ""]
    L += [f"- `{k}`: {v}" for k, v in reasons.items()] or ["- none"]
    for r in reports:
        if not r.issues:
            continue
        L += ["", f"## {r.code}", ""]
        for i in r.issues[:60]:
            loc = f"line {i.line} " if i.line else ""
            L.append(f"- **{i.severity.upper()}** [{i.check}] {loc}`{i.uid}` {i.message}")
        if len(r.issues) > 60:
            L.append(f"- ... {len(r.issues) - 60} more (see validation_report.json)")
    (out_dir / "validation_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def console_summary(reports: List[LangReport]) -> None:
    print(f"\n{'lang':7} {'result':6} {'transl':>6} {'skip':>5} {'fail':>5} {'err':>4} {'warn':>5}")
    for r in reports:
        s = r.stats
        print(f"{r.code:7} {'PASS' if r.passed else 'FAIL':6} {s.get('translated', '-'):>6} {s.get('skipped', '-'):>5} "
              f"{s.get('failed', '-'):>5} {r.errors:>4} {r.warnings:>5}")
