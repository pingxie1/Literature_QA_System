"""Optional verifiable rerank score cache. Default OFF. Does not invent scores for graph slots."""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from typing import Any

from src.retrieval.reranker import BaseReranker, render_rerank_text
from src.schemas.retrieval import RetrievalResult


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
    """In-memory pair score cache. Not keyed by question_id/chunk_id alone."""

    enabled: bool = False
    model_id: str = "unknown"
    tokenizer_id: str | None = None
    max_length: int = 512
    precision: str = "fp32"
    backend: str = "flagembedding"
    normalize: bool = True
    extra: dict[str, Any] = field(default_factory=dict)
    _store: dict[str, float] = field(default_factory=dict)
    stats: RerankCacheStats = field(default_factory=RerankCacheStats)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.stats = RerankCacheStats()

    def get_many(self, query: str, texts: list[str]) -> tuple[list[float | None], list[int]]:
        out: list[float | None] = []
        missing: list[int] = []
        with self._lock:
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
            for text, score in zip(texts, scores):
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
                self._store[key] = float(score)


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
