# rc_localizer - structure-preserving .rc translation + validation

    python translate_rc.py FDUIAuthoringToolsRes.rc --reference FDUIAuthoringToolsRes_de.rc \
        --glossary glossary.json --context "CAD component authoring" --out output --cache .tm.json
    # offline dry run of the whole pipeline (no API key):  --provider mock
    # CI: exit code 0 = all checks pass, 1 = errors/failed strings, 2 = bad input/config

Input filename is a positional argument, so any .rc works. Output: `output/<locale>/<same filename>` for 12 locales,
plus `output/reports/validation_report.{md,json}` and (with --reference) `reference_analysis.{md,json}`.
Real provider: `export ANTHROPIC_API_KEY=...` (model via --model or RC_TRANSLATE_MODEL). Add other engines
(DeepL, Google, ...) by subclassing `TranslationProvider` in providers.py.

Modules: rc_file (parse/write) | protect (placeholders, escapes, glossary) | providers | engine (dedupe, cache,
batch, retry, isolate) | writer (patch original lines) | validate | reference | report | cli.

What is translated: dialog control captions (LTEXT, GROUPBOX, PUSHBUTTON, CONTROL caption...), DIALOG CAPTION,
MENUITEM/POPUP text, STRINGTABLE values. Never touched: IDs, geometry, styles, FONT, icon/PNG paths, GUIDs, TEXTINCLUDE,
VERSIONINFO, comments, #pragma/#include. Skips are reported with a reason (empty, identifier_like, only_protected_terms...).
Only other edits: `LANGUAGE ...` and `AFX_TARG_xxx` (same as the German reference).
Failure policy: English kept, `// [L10N-FAILED:xx]` appended on that line, error in the report, exit code 1.
Known limits: multi-literal STRINGTABLE entries are translated per fragment (flagged `#n` ids); dialog geometry
changes seen in the German reference (resized dialog) are reported but not reproduced; tests: `pytest tests`.

Security: offline mock is now the default; use `--provider anthropic` only for approved inputs. Mock output is not a real translation. See SECURITY.md.
