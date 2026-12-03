"""Target-language catalogue and RC header localisation."""
from __future__ import annotations
import re
from dataclasses import dataclass
from typing import List, Optional


@dataclass(frozen=True)
class Lang:
    code: str          # folder name / BCP-47
    name: str          # English name, used in provider prompt
    lang: str          # LANG_xxx
    sublang: str       # SUBLANG_xxx
    afx: str           # AFX_TARG_xxx suffix
    script: Optional[str] = None  # regex of characters expected in non-Latin output


LANGS = {l.code: l for l in [
    Lang("cs-CZ", "Czech", "LANG_CZECH", "SUBLANG_DEFAULT", "CSY"),
    Lang("de-DE", "German", "LANG_GERMAN", "SUBLANG_GERMAN", "DEU"),
    Lang("es-ES", "Spanish (Spain)", "LANG_SPANISH", "SUBLANG_SPANISH_MODERN", "ESN"),
    Lang("fr-FR", "French (France)", "LANG_FRENCH", "SUBLANG_FRENCH", "FRA"),
    Lang("it-IT", "Italian", "LANG_ITALIAN", "SUBLANG_ITALIAN", "ITA"),
    Lang("ja-JP", "Japanese", "LANG_JAPANESE", "SUBLANG_DEFAULT", "JPN", r"[\u3040-\u30ff\u4e00-\u9fff]"),
    Lang("ko-KR", "Korean", "LANG_KOREAN", "SUBLANG_DEFAULT", "KOR", r"[\uac00-\ud7af]"),
    Lang("pl-PL", "Polish", "LANG_POLISH", "SUBLANG_DEFAULT", "PLK"),
    Lang("pt-BR", "Portuguese (Brazil)", "LANG_PORTUGUESE", "SUBLANG_PORTUGUESE_BRAZILIAN", "PTB"),
    Lang("ru-RU", "Russian", "LANG_RUSSIAN", "SUBLANG_DEFAULT", "RUS", r"[\u0400-\u04ff]"),
    Lang("zh-CN", "Chinese (Simplified)", "LANG_CHINESE_SIMPLIFIED", "SUBLANG_CHINESE_SIMPLIFIED", "CHS", r"[\u4e00-\u9fff]"),
    Lang("zh-TW", "Chinese (Traditional)", "LANG_CHINESE_TRADITIONAL", "SUBLANG_CHINESE_TRADITIONAL", "CHT", r"[\u4e00-\u9fff]"),
]}


def select_languages(arg: str) -> List[Lang]:
    if arg.strip().lower() == "all":
        return list(LANGS.values())
    out = []
    for c in (x.strip() for x in arg.split(",") if x.strip()):
        if c not in LANGS:
            raise ValueError(f"Unknown language '{c}'. Known: {', '.join(LANGS)}")
        out.append(LANGS[c])
    return out


_LANG_LINE = re.compile(r"^(\s*LANGUAGE\s+)LANG_\w+(\s*,\s*)SUBLANG_\w+")
_AFX = re.compile(r"AFX_TARG_[A-Z]{3}")


def localize_header(line: str, lang: Lang) -> str:
    """The only non-string edits made: LANGUAGE statement and AFX_TARG_xxx guard
    (this mirrors what the German reference file does)."""
    line = _LANG_LINE.sub(lambda m: f"{m.group(1)}{lang.lang}{m.group(2)}{lang.sublang}", line)
    return _AFX.sub("AFX_TARG_" + lang.afx, line)
