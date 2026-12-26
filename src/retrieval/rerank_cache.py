"""Optional verifiable rerank score cache (memory or JSON-persisted).

Default OFF when constructed directly; ``build_reranker`` enables it per config.
Does not invent scores for graph slots and never persists keys or raw URLs.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.logging_utils import get_logger
from src.paths import PROJECT_ROOT
from src.retrieval.reranker import BaseReranker, render_rerank_text
from src.schemas.retrieval import RetrievalResult

logger = get_logger("retrieval.rerank_cache")

RERANK_CACHE_SCHEMA_VERSION = 1


def _stable(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def pair_cache_key(
    query: str,
    candidate_text: str,
    *,
    model_id: str,
    tokenizer_id: str | None,
    max_length: int,
    precision: str,
    backend: str,
    normalize: bool,
    extra: dict[str, Any] | None = None,
) -> str:
    payload = {
        "query": query,
        "candidate_text": candidate_text,
        "model_id": model_id,
        "tokenizer_id": tokenizer_id,
        "max_length": max_length,
        "precision": precision,
        "backend": backend,
        "normalize": normalize,
        "extra": extra or {},
    }
    return hashlib.sha256(_stable(payload).encode("utf-8")).hexdigest()


@dataclass
class RerankCacheStats:
    hits: int = 0
    misses: int = 0
    pairs_scored: int = 0
    calls: int = 0

    def as_dict(self) -> dict[str, Any]:
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "pairs_scored": self.pairs_scored,
            "calls": self.calls,
            "hit_rate": (self.hits / total) if total else None,
        }


@dataclass
class RerankScoreCache:
    """Pair score cache (in-memory, optionally persisted to JSON).

    Not keyed by question_id/chunk_id alone: every key hashes full query,
    candidate_text, model_id, backend, precision, max_length, normalize, extra.
    """

    enabled: bool = False
    model_id: str = "unknown"
    tokenizer_id: str | None = None
    max_length: int = 512
    precision: str = "fp32"
    backend: str = "flagembedding"
    normalize: bool = True
    extra: dict[str, Any] = field(default_factory=dict)
    path: Path | str | None = None
    max_entries: int = 5000
    _store: dict[str, float] = field(default_factory=dict)
    stats: RerankCacheStats = field(default_factory=RerankCacheStats)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _loaded: bool = field(default=False, init=False, repr=False)

    def _resolved_path(self) -> Path | None:
        if self.path is None:
            return None
        target = Path(self.path)
        if not target.is_absolute():
            target = PROJECT_ROOT / target
        return target

    def _ensure_loaded_locked(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        target = self._resolved_path()
        if target is None or not target.is_file():
            return
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            logger.warning("重排缓存文件无法读取或已损坏，将按空缓存重建 (%s): %s", target.name, type(exc).__name__)
            return
        if not isinstance(raw, dict) or raw.get("schema") != RERANK_CACHE_SCHEMA_VERSION:
            return
        entries = raw.get("entries")
        if not isinstance(entries, dict):
            return
        loaded: dict[str, float] = {}
        for k, v in entries.items():
            if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool):
                val = float(v)
                if math.isfinite(val):
                    loaded[k] = val
        # 保留内存里已有的新条目，磁盘条目作为底稿
        loaded.update(self._store)
        self._store = loaded
        self._evict_locked()

    def _evict_locked(self) -> None:
        limit = max(1, int(self.max_entries))
        while len(self._store) > limit:
            oldest = next(iter(self._store))
            self._store.pop(oldest, None)

    def _flush_locked(self) -> None:
        target = self._resolved_path()
        if target is None:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": RERANK_CACHE_SCHEMA_VERSION,
            "entries": self._store,
        }
        tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        try:
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            os.replace(tmp, target)
        except OSError as exc:
            logger.warning("重排缓存落盘失败 (%s): %s", target.name, type(exc).__name__)
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._loaded = True
            self.stats = RerankCacheStats()
            self._flush_locked()

    def __len__(self) -> int:
        with self._lock:
            self._ensure_loaded_locked()
            return len(self._store)

    def get_many(self, query: str, texts: list[str]) -> tuple[list[float | None], list[int]]:
        out: list[float | None] = []
        missing: list[int] = []
        with self._lock:
            self._ensure_loaded_locked()
            for i, text in enumerate(texts):
                key = pair_cache_key(
                    query,
                    text,
                    model_id=self.model_id,
                    tokenizer_id=self.tokenizer_id,
                    max_length=self.max_length,
                    precision=self.precision,
                    backend=self.backend,
                    normalize=self.normalize,
                    extra=self.extra,
                )
                if key in self._store:
                    out.append(self._store[key])
                    self.stats.hits += 1
                else:
                    out.append(None)
                    missing.append(i)
                    self.stats.misses += 1
        return out, missing

    def put_many(self, query: str, texts: list[str], scores: list[float]) -> None:
        with self._lock:
            self._ensure_loaded_locked()
            wrote = False
            for text, score in zip(texts, scores):
                val = float(score)
                if not math.isfinite(val):
                    continue
                key = pair_cache_key(
                    query,
                    text,
                    model_id=self.model_id,
                    tokenizer_id=self.tokenizer_id,
                    max_length=self.max_length,
                    precision=self.precision,
                    backend=self.backend,
                    normalize=self.normalize,
                    extra=self.extra,
                )
                self._store[key] = val
                wrote = True
            if wrote:
                self._evict_locked()
                self._flush_locked()


class CachingReranker(BaseReranker):
    """Wrapper: default behavior identical when cache.enabled is False."""

    def __init__(self, inner: BaseReranker, cache: RerankScoreCache):
        self.inner = inner
        self.cache = cache

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.cache.stats.calls += 1
        if not self.cache.enabled or not texts:
            scores = self.inner.score(query, texts)
            self.cache.stats.pairs_scored += len(texts)
            return scores
        found, missing = self.cache.get_many(query, texts)
        if not missing:
            return [float(x) for x in found]  # type: ignore[arg-type]
        miss_texts = [texts[i] for i in missing]
        miss_scores = self.inner.score(query, miss_texts)
        self.cache.stats.pairs_scored += len(miss_texts)
        self.cache.put_many(query, miss_texts, miss_scores)
        out: list[float] = []
        it = iter(miss_scores)
        for val in found:
            if val is None:
                out.append(next(it))
            else:
                out.append(float(val))
        return out
