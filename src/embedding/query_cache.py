"""可选的在线查询向量持久化缓存（内存或 JSON 落盘）。

仅用于在线查询编码（批量建库应关闭以避免污染缓存）；绝不持久化 API Key 或原始 URL。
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

from src.embedding.base import BaseEmbedding
from src.logging_utils import get_logger
from src.paths import PROJECT_ROOT

logger = get_logger("embedding.query_cache")

EMBEDDING_CACHE_SCHEMA_VERSION = 1


def _stable(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def query_cache_key(
    text: str,
    *,
    model_id: str,
    backend: str,
    normalize: bool = True,
    extra: dict[str, Any] | None = None,
) -> str:
    payload = {
        "text": text,
        "model_id": model_id,
        "backend": backend,
        "normalize": normalize,
        "extra": extra or {},
    }
    return hashlib.sha256(_stable(payload).encode("utf-8")).hexdigest()


@dataclass
class EmbeddingCacheStats:
    hits: int = 0
    misses: int = 0
    texts_encoded: int = 0
    calls: int = 0

    def as_dict(self) -> dict[str, Any]:
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "texts_encoded": self.texts_encoded,
            "calls": self.calls,
            "hit_rate": (self.hits / total) if total else None,
        }


def _valid_vector(value: Any) -> list[float] | None:
    if not isinstance(value, list) or not value:
        return None
    out: list[float] = []
    for item in value:
        if isinstance(item, (bool, str, bytes)):
            return None
        try:
            num = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(num):
            return None
        out.append(num)
    return out


@dataclass
class EmbeddingQueryCache:
    """按完整文本 + 模型/后端/端点摘要缓存查询向量。"""

    enabled: bool = False
    model_id: str = "unknown"
    backend: str = "api"
    normalize: bool = True
    extra: dict[str, Any] = field(default_factory=dict)
    path: Path | str | None = None
    max_entries: int = 5000
    _store: dict[str, list[float]] = field(default_factory=dict)
    stats: EmbeddingCacheStats = field(default_factory=EmbeddingCacheStats)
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
            logger.warning(
                "查询向量缓存无法读取或已损坏，将按空缓存重建 (%s): %s",
                target.name,
                type(exc).__name__,
            )
            return
        if not isinstance(raw, dict) or raw.get("schema") != EMBEDDING_CACHE_SCHEMA_VERSION:
            return
        entries = raw.get("entries")
        if not isinstance(entries, dict):
            return
        loaded: dict[str, list[float]] = {}
        for k, v in entries.items():
            if not isinstance(k, str):
                continue
            vec = _valid_vector(v)
            if vec is not None:
                loaded[k] = vec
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
            "schema": EMBEDDING_CACHE_SCHEMA_VERSION,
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
            logger.warning("查询向量缓存落盘失败 (%s): %s", target.name, type(exc).__name__)
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._loaded = True
            self.stats = EmbeddingCacheStats()
            self._flush_locked()

    def __len__(self) -> int:
        with self._lock:
            self._ensure_loaded_locked()
            return len(self._store)

    def get_many(self, texts: list[str]) -> tuple[list[list[float] | None], list[int]]:
        out: list[list[float] | None] = []
        missing: list[int] = []
        with self._lock:
            self._ensure_loaded_locked()
            for i, text in enumerate(texts):
                key = query_cache_key(
                    text,
                    model_id=self.model_id,
                    backend=self.backend,
                    normalize=self.normalize,
                    extra=self.extra,
                )
                if key in self._store:
                    out.append(list(self._store[key]))
                    self.stats.hits += 1
                else:
                    out.append(None)
                    missing.append(i)
                    self.stats.misses += 1
        return out, missing

    def put_many(self, texts: list[str], vectors: list[list[float]]) -> None:
        with self._lock:
            self._ensure_loaded_locked()
            wrote = False
            for text, vector in zip(texts, vectors):
                valid = _valid_vector(vector)
                if valid is None:
                    continue
                key = query_cache_key(
                    text,
                    model_id=self.model_id,
                    backend=self.backend,
                    normalize=self.normalize,
                    extra=self.extra,
                )
                self._store[key] = valid
                wrote = True
            if wrote:
                self._evict_locked()
                self._flush_locked()


class CachingEmbedding(BaseEmbedding):
    """查询向量缓存包装器；缓存关闭时行为与内层一致。"""

    def __init__(self, inner: BaseEmbedding, cache: EmbeddingQueryCache) -> None:
        self.inner = inner
        self.cache = cache
        self.dimension = getattr(inner, "dimension", 0)

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.cache.stats.calls += 1
        if not self.cache.enabled or not texts:
            vectors = self.inner.encode(texts)
            self.cache.stats.texts_encoded += len(texts)
            if vectors and self.dimension == 0:
                self.dimension = len(vectors[0])
            return vectors
        found, missing = self.cache.get_many(texts)
        if not missing:
            out = [list(vec) for vec in found if vec is not None]
            if out and self.dimension == 0:
                self.dimension = len(out[0])
            return out
        miss_texts = [texts[i] for i in missing]
        miss_vectors = self.inner.encode(miss_texts)
        self.cache.stats.texts_encoded += len(miss_texts)
        self.cache.put_many(miss_texts, miss_vectors)
        out_all: list[list[float]] = []
        it = iter(miss_vectors)
        for vec in found:
            out_all.append(next(it) if vec is None else list(vec))
        if out_all and self.dimension == 0:
            self.dimension = len(out_all[0])
        return out_all
