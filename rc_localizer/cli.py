from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

from .engine import Cache, TranslationEngine
from .languages import select_languages
from .protect import Protector
from .providers import ProviderError, make_provider
from .rc_file import encode_lines, parse_file
from .reference import analyze, hints_and_allowed_same, to_markdown
from .report import console_summary, write_reports
from .validate import validate_language
from .writer import apply_translations, choose_output_encoding


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Translate a Windows .rc resource file into multiple languages, preserving structure, and validate the result.")
    ap.add_argument("input", help="English .rc file (any filename)")
    ap.add_argument("--reference", help="existing translation of the same file (e.g. German) used for analysis, context hints and comparison")
    ap.add_argument("--out", default="output")
    ap.add_argument("--languages", default="all", help="'all' or comma list, e.g. de-DE,fr-FR")
    ap.add_argument("--provider", default="mock", help="mock (offline default) | anthropic (explicit opt-in)")
    ap.add_argument("--model", help="model name for the anthropic provider (or env RC_TRANSLATE_MODEL)")
    ap.add_argument("--glossary", help="JSON: {do_not_translate:[...], protect_patterns:[...], terms:{lang:{src:tgt}}}")
    ap.add_argument("--context", default="Windows desktop application UI")
    ap.add_argument("--batch-size", type=int, default=25)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--backoff", type=float, default=2.0)
    ap.add_argument("--cache", help="translation-memory cache file (JSON) to reuse results across runs")
    ap.add_argument("--max-length-ratio", type=float, default=3.0)
    ap.add_argument("--fail-on-warning", action="store_true")
    ap.add_argument("--mock-fail", help="(mock provider) regex of strings that should fail, to test failure handling")
    a = ap.parse_args(argv)

    try:
        langs = select_languages(a.languages)
        src = parse_file(a.input)
        ref = parse_file(a.reference) if a.reference else None
        gl = json.loads(Path(a.glossary).read_text(encoding="utf-8")) if a.glossary else {}
        protector = Protector(gl.get("do_not_translate", []), gl.get("protect_patterns", []))
        opts = {"model": a.model} if a.provider == "anthropic" else {"fail_regex": a.mock_fail}
        provider = make_provider(a.provider, **opts)
    except (ValueError, ProviderError, OSError, UnicodeDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    out_root = Path(a.out)
    rep_dir = out_root / "reports"
    hints, allowed_same = ({}, set())
    if ref:
        analysis = analyze(src, ref, protector)
        rep_dir.mkdir(parents=True, exist_ok=True)
        (rep_dir / "reference_analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
        (rep_dir / "reference_analysis.md").write_text(to_markdown(analysis), encoding="utf-8")
        hints, allowed_same = hints_and_allowed_same(src, ref)
        print(f"reference analysis: {analysis['translated_units']} translated / {len(analysis['unchanged_units'])} unchanged units, "
              f"{len(analysis['other_structural_differences'])} non-header structural differences (report only)")

    engine = TranslationEngine(provider, protector, batch_size=a.batch_size, retries=a.retries, backoff=a.backoff,
                               cache=Cache(a.cache), context=a.context, preferred_terms=gl.get("terms", {}))
    print(f"{Path(a.input).name}: {len(src.lines)} lines, {len(src.units)} translatable units, {len(langs)} languages")
    reports, all_results = [], {}
    for lang in langs:
        print(f"-> {lang.code}")
        res = engine.run(src.units, lang, hints)
        lines = apply_translations(src, src.units, res, lang)
        enc, bom, notes = choose_output_encoding(src, lines)
        dest = out_root / lang.code / Path(a.input).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(encode_lines(lines, enc, bom))
        rep = validate_language(src, dest, res, lang, protector, allowed_same, ref if lang.code == "de-DE" else None,
                                glossary_terms=protector.terms, max_ratio=a.max_length_ratio, extra_notes=notes)
        reports.append(rep)
        all_results[lang.code] = res
    write_reports(rep_dir, Path(a.input).name, reports, all_results, {"provider": a.provider, "model": a.model})
    console_summary(reports)
    print(f"\nreports: {rep_dir}/validation_report.md | .json")
    bad = any(not r.passed for r in reports) or (a.fail_on_warning and any(r.warnings for r in reports))
    return 1 if bad else 0
