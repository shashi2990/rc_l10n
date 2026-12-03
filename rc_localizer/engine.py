"""Translation engine: dedupe, cache, batch, retry, isolate failures. Knows nothing about RC syntax
beyond Unit.raw and never raises for a single bad string - it reports it."""
from __future__ import annotations
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .languages import Lang
from .protect import Protected, Protector, classify
from .providers import Item, ProviderError, TransientProviderError, TranslationProvider
from .rc_file import Unit


@dataclass
class UnitResult:
    uid: str
    status: str                 # translated | skipped | failed
    source_raw: str
    output_raw: str             # == source_raw unless translated
    reason: str = ""            # skip reason or failure message
    from_cache: bool = False


class Cache:
    def __init__(self, path: Optional[str]):
        self.path = Path(path) if path else None
        self.data: Dict[str, Dict[str, str]] = {}
        if self.path and self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def get(self, lang, key):
        return self.data.get(lang, {}).get(key)

    def put(self, lang, key, val):
        self.data.setdefault(lang, {})[key] = val

    def save(self):
        if self.path:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")


class TranslationEngine:
    def __init__(self, provider: TranslationProvider, protector: Protector, *, batch_size=25, max_chars=6000,
                 retries=3, backoff=2.0, cache: Optional[Cache] = None, context="Windows desktop application UI",
                 preferred_terms: Optional[Dict[str, Dict[str, str]]] = None, sleep=time.sleep, log=print):
        self.provider, self.protector = provider, protector
        self.batch_size, self.max_chars, self.retries, self.backoff = batch_size, max_chars, retries, backoff
        self.cache, self.context = cache or Cache(None), context
        self.preferred = preferred_terms or {}
        self.sleep, self.log = sleep, log

    # ------------------------------------------------------------------ public
    def run(self, units: List[Unit], lang: Lang, hints: Optional[Dict[str, str]] = None) -> Dict[str, UnitResult]:
        hints = hints or {}
        results: Dict[str, UnitResult] = {}
        prot: Dict[str, Protected] = {}
        groups: Dict[str, List[Unit]] = {}
        for u in units:
            p = self.protector.protect(u.raw)
            reason = classify(u.raw, p)
            if reason:
                results[u.uid] = UnitResult(u.uid, "skipped", u.raw, u.raw, reason)
                continue
            prot[u.uid] = p
            groups.setdefault(p.text, []).append(u)

        done: Dict[str, str] = {}      # key -> translated protected text
        failed: Dict[str, str] = {}    # key -> error
        cached = set()
        todo: List[str] = []
        for key in groups:
            c = self.cache.get(lang.code, key)
            if c is not None and self._valid(key, groups[key][0], prot, c):
                done[key] = c
                cached.add(key)
            else:
                todo.append(key)

        for batch in self._batches(todo):
            items = [Item(i, k, hints.get(groups[k][0].uid) if lang.code != "de-DE" else None,
                          groups[k][0].kind) for i, k in enumerate(batch)]
            ok, bad = self._solve(items, lang, groups, prot)
            done.update(ok)
            failed.update(bad)
            for k, v in ok.items():
                self.cache.put(lang.code, k, v)
            self.cache.save()

        for key, us in groups.items():
            for u in us:
                if key in done:
                    results[u.uid] = UnitResult(u.uid, "translated", u.raw,
                                                self.protector.restore(done[key], prot[u.uid]),
                                                from_cache=key in cached)
                else:
                    results[u.uid] = UnitResult(u.uid, "failed", u.raw, u.raw, failed.get(key, "unknown failure"))
        return results

    # ----------------------------------------------------------------- internals
    def _batches(self, keys: List[str]):
        cur, size = [], 0
        for k in keys:
            if cur and (len(cur) >= self.batch_size or size + len(k) > self.max_chars):
                yield cur
                cur, size = [], 0
            cur.append(k)
            size += len(k)
        if cur:
            yield cur

    def _valid(self, key: str, u: Unit, prot: Dict[str, Protected], out: str) -> bool:
        return bool(out and out.strip()) and Protector.tokens_ok(prot[u.uid], out) and TOKEN_STRIP(out) != ""

    def _solve(self, items: List[Item], lang: Lang, groups, prot):
        ok: Dict[str, str] = {}
        errors: Dict[str, str] = {}
        pending = list(items)
        last = "no attempt"
        for attempt in range(1, self.retries + 2):
            if not pending:
                break
            try:
                outs = self.provider.translate_batch(pending, lang, self.context, self.preferred.get(lang.code, {}))
                if len(outs) != len(pending):
                    raise TransientProviderError(f"provider returned {len(outs)} results for {len(pending)} items")
            except TransientProviderError as e:
                last = f"transient: {e}"
                self.log(f"  [{lang.code}] attempt {attempt} failed ({e}); retrying")
                self.sleep(self.backoff * 2 ** (attempt - 1))
                continue
            except ProviderError as e:
                if len(pending) > 1:           # isolate the poison item(s)
                    mid = len(pending) // 2
                    for half in (pending[:mid], pending[mid:]):
                        a, b = self._solve(half, lang, groups, prot)
                        ok.update(a)
                        errors.update(b)
                else:
                    errors[pending[0].text] = f"permanent: {e}"
                pending = []
                break
            nxt = []
            for it, out in zip(pending, outs):
                u = groups[it.text][0]
                if out is None:
                    last = "provider returned no result"
                    nxt.append(it)
                elif not self._valid(it.text, u, prot, out):
                    last = "placeholder tokens altered or empty output"
                    nxt.append(it)
                else:
                    ok[it.text] = out
            pending = nxt
            if pending and attempt <= self.retries:
                self.sleep(self.backoff * 2 ** (attempt - 1))
        for it in pending:
            errors[it.text] = f"gave up after {self.retries + 1} attempts: {last}"
        return ok, errors


def TOKEN_STRIP(s: str) -> str:
    from .protect import TOKEN_RE
    return TOKEN_RE.sub("", s).strip()
