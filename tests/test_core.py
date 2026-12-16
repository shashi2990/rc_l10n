import re, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rc_localizer.cli import main
from rc_localizer.engine import TranslationEngine
from rc_localizer.languages import LANGS
from rc_localizer.protect import Protector, classify
from rc_localizer.providers import MockProvider, TransientProviderError
from rc_localizer.rc_file import parse_text
from rc_localizer.validate import validate_language
from rc_localizer.writer import apply_translations

SAMPLE = ('#pragma code_page(65001)\r\nLANGUAGE LANG_ENGLISH, SUBLANG_ENGLISH_US\r\n'
          'IDD_X DIALOGEX 0, 0, 10, 10\r\nCAPTION "Settings"\r\nBEGIN\r\n'
          '    LTEXT           "&Name: %s (%1!d!) {count}\\t""q""",IDC_STATIC,0,0,1,1\r\n'
          '    CONTROL         "",IDC_A,"Static",0,0,0,1,1\r\n    PUSHBUTTON      "Button1",IDC_B,0,0,1,1\r\nEND\r\n'
          'STRINGTABLE \r\nBEGIN\r\n    IDS_A "Open iMate"\r\n    IDS_B\r\n        "Line one"\r\n        "Line two"\r\nEND\r\n')
P = Protector(["iMate"])


def test_parse_units():
    s = parse_text(SAMPLE)
    assert [u.ctl for u in s.units] == ["CAPTION", "IDC_STATIC", "IDC_A", "IDC_B", "IDS_A", "IDS_B", "IDS_B"]
    assert s.units[1].raw.startswith("&Name: %s")
    assert [classify(u.raw, P.protect(u.raw)) for u in s.units][2:4] == ["empty", "identifier_like"]


def test_protection_roundtrip():
    raw = '&Name: %s (%1!d!) {count}\\t""q""'
    p = P.protect(raw)
    assert len(p.tokens) == 6 and "%s" not in p.text
    assert P.restore(p.text, p) == raw
    assert P.restore(p.text + ' "x" \\ y', p).endswith(' ""x"" \\\\ y')


class Flaky(MockProvider):
    def __init__(self): super().__init__(); self.n = 0
    def translate_batch(self, items, lang, ctx, terms):
        self.n += 1
        if self.n < 3: raise TransientProviderError("429")
        out = super().translate_batch(items, lang, ctx, terms)
        out[0] = out[0].replace("⟦0⟧", "") if "⟦0⟧" in out[0] else out[0]   # corrupt a token once
        return out


def test_retry_and_validation(tmp_path):
    s = parse_text(SAMPLE)
    eng = TranslationEngine(Flaky(), P, retries=4, sleep=lambda _: None, log=lambda *_: None)
    lang = LANGS["fr-FR"]
    res = eng.run(s.units, lang)
    assert all(r.status in ("translated", "skipped") for r in res.values())
    dest = tmp_path / "o.rc"
    dest.write_bytes("".join(apply_translations(s, s.units, res, lang)).encode())
    rep = validate_language(s, dest, res, lang, P, set(), glossary_terms=P.terms)
    assert rep.passed, [i.message for i in rep.issues]


def test_failure_keeps_english_and_is_reported(tmp_path):
    s = parse_text(SAMPLE)
    eng = TranslationEngine(MockProvider(fail_regex="Settings"), P, retries=1, sleep=lambda _: None, log=lambda *_: None)
    lang = LANGS["de-DE"]
    res = eng.run(s.units, lang)
    assert res[s.units[0].uid].status == "failed"
    lines = apply_translations(s, s.units, res, lang)
    assert 'CAPTION "Settings"' in lines[3] and "L10N-FAILED:de-DE" in lines[3]
    dest = tmp_path / "o.rc"; dest.write_bytes("".join(lines).encode())
    rep = validate_language(s, dest, res, lang, P, set(), glossary_terms=P.terms)
    assert rep.status("translation_failures") == "FAIL" and rep.status("structure") == "PASS" and rep.status("completeness") == "PASS"


def _mutate(tmp_path, fn):
    s = parse_text(SAMPLE)
    lang = LANGS["ja-JP"]
    eng = TranslationEngine(MockProvider(), P, sleep=lambda _: None, log=lambda *_: None)
    res = eng.run(s.units, lang)
    lines = fn(apply_translations(s, s.units, res, lang))
    dest = tmp_path / "o.rc"; dest.write_bytes("".join(lines).encode("utf-8"))
    return validate_language(s, dest, res, lang, P, set(), glossary_terms=P.terms)


def test_validator_catches_placeholder_loss(tmp_path):
    rep = _mutate(tmp_path, lambda L: [l.replace("%s", "") for l in L])
    assert rep.status("placeholders") == "FAIL"


def test_validator_catches_structure_change(tmp_path):
    rep = _mutate(tmp_path, lambda L: [l.replace("IDC_STATIC", "IDC_OTHER") for l in L])
    assert rep.status("structure") == "FAIL"


def test_validator_catches_line_loss(tmp_path):
    rep = _mutate(tmp_path, lambda L: L[:-1])
    assert rep.status("line_order") == "FAIL"


def test_validator_catches_lf_and_bad_bytes(tmp_path):
    rep = _mutate(tmp_path, lambda L: [l.replace("\r\n", "\n") for l in L])
    assert rep.status("encoding") == "FAIL"


def test_missing_output_is_reported(tmp_path):
    src = parse_text(SAMPLE)
    report = validate_language(src, tmp_path / "missing.rc", {}, LANGS["de-DE"], P, set())
    assert not report.passed
    assert report.status("completeness") == "FAIL"
    assert "cannot read output file" in report.issues[0].message
