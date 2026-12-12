"""Pluggable translation providers. Add a new one by subclassing TranslationProvider and
registering it in PROVIDERS; nothing else in the package knows how translation happens."""
from __future__ import annotations
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .languages import Lang


class ProviderError(Exception):
    """Permanent failure for this request."""


class TransientProviderError(ProviderError):
    """Worth retrying (rate limit, 5xx, network)."""


@dataclass
class Item:
    id: int
    text: str                    # protected text containing ⟦n⟧ tokens
    hint: Optional[str] = None   # reference translation (meaning disambiguation only)
    kind: str = "string"


class TranslationProvider:
    name = "base"

    def translate_batch(self, items: Sequence[Item], lang: Lang, context: str,
                        preferred_terms: Dict[str, str]) -> List[Optional[str]]:
        """Return one result per item (same order); None marks an item that failed."""
        raise NotImplementedError


SYSTEM = """You are a senior software localisation specialist translating Windows UI resource strings \
from English into {lang} ({code}). Product context: {context}.
Rules:
1. Tokens such as ⟦0⟧ stand for placeholders, escapes or product names. Copy every token EXACTLY, once, \
unchanged, in a grammatically sensible position. Never translate, reorder digits inside, add or drop tokens.
2. Keep '&' keyboard-mnemonic markers: same number of '&' as the source, placed before a suitable letter.
3. Use concise, standard UI terminology and imperative style for instructions; keep the source's \
sentence-final punctuation style and capitalisation conventions of the target language.
4. Translate only from the English text. A reference translation (if given) is only there to disambiguate \
the technical meaning; do not copy its mistakes.
5. Do not add quotes, explanations or line breaks. Keep leading/trailing spaces out; they are handled for you.
6. If a preferred-terms table is supplied, use those renderings.
Return ONLY a JSON array: [{{"id": <int>, "text": "<translation>"}}, ...] with exactly one entry per input id."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Prevent API-key forwarding to another endpoint."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AnthropicProvider(TranslationProvider):
    name = "anthropic"
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, model: Optional[str] = None, api_key: Optional[str] = None, timeout: int = 120):
        self.model = model or os.environ.get("RC_TRANSLATE_MODEL", "claude-sonnet-5-5")
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.timeout = timeout
        if not self.api_key:
            raise ProviderError("ANTHROPIC_API_KEY is not set (or use --provider mock for an offline dry run)")

    def translate_batch(self, items, lang, context, preferred_terms):
        payload = {"target_language": lang.name, "preferred_terms": preferred_terms or {},
                   "items": [{k: v for k, v in {"id": it.id, "text": it.text, "ui_kind": it.kind,
                                                "reference_translation": it.hint}.items() if v is not None}
                             for it in items]}
        body = {"model": self.model, "max_tokens": 8000,
                "system": SYSTEM.format(lang=lang.name, code=lang.code, context=context),
                "messages": [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]}
        req = urllib.request.Request(self.URL, data=json.dumps(body).encode(), method="POST", headers={
            "content-type": "application/json", "x-api-key": self.api_key, "anthropic-version": "2023-06-01"})
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = f"HTTP {e.code}"
            raise (TransientProviderError if e.code in (408, 409, 429, 500, 502, 503, 504, 529) else ProviderError)(msg)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise TransientProviderError("provider network failure")
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        m = re.search(r"\[.*\]", text, re.S)
        if not m:
            raise TransientProviderError("no JSON array in model response")
        try:
            arr = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise TransientProviderError(f"bad JSON from model: {e}")
        by_id = {int(x["id"]): x.get("text") for x in arr if isinstance(x, dict) and "id" in x}
        return [by_id.get(it.id) for it in items]


class MockProvider(TranslationProvider):
    """Offline provider for testing the pipeline: prefixes a script-appropriate marker.
    --mock-fail REGEX makes matching strings fail permanently (tests the failure path)."""
    name = "mock"
    SAMPLE = {"ja-JP": "テスト", "ko-KR": "테스트", "ru-RU": "Тест", "zh-CN": "测试", "zh-TW": "測試"}

    def __init__(self, fail_regex: Optional[str] = None, **_):
        self.fail = re.compile(fail_regex) if fail_regex else None
        self.calls = 0

    def translate_batch(self, items, lang, context, preferred_terms):
        self.calls += 1
        mark = self.SAMPLE.get(lang.code, f"[{lang.code[:2]}]")
        return [None if (self.fail and self.fail.search(it.text)) else f"{mark} {it.text}" for it in items]


PROVIDERS = {"anthropic": AnthropicProvider, "mock": MockProvider}


def make_provider(name: str, **opts) -> TranslationProvider:
    if name not in PROVIDERS:
        raise ValueError(f"Unknown provider '{name}'. Known: {', '.join(PROVIDERS)}")
    return PROVIDERS[name](**opts)
