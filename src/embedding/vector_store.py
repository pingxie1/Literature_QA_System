"""向量库适配器。核心流程只依赖 ``BaseVectorStore``，不绑定具体产品。"""

from __future__ import annotations

import hashlib
import json
import math
from abc import ABC, abstractmethod
from pathlib import Path

from src.chunking.pages import page_metadata
from src.schemas.chunk import Chunk
from src.text_utils import cosine

try:
    import numpy as _np
except ImportError:  # pragma: no cover - 无 numpy 时退回纯 Python 路径
    _np = None


class BaseVectorStore(ABC):
    @abstractmethod
    def add_documents(self, chunks: list[Chunk], vectors: list[list[float]]) -> int:
        """写入文档。返回新增条数。相同 ``chunk_id`` 覆盖向量，不产生副本。"""

    @abstractmethod
    def search(
        self,
        query_vector: list[float],
        top_k: int,
        *,
        paper_id: str | None = None,
    ) -> list[tuple[Chunk, float]]:
        """按相似度降序返回；``paper_id`` 过滤在截断 top_k 之前生效。"""

    @abstractmethod
    def delete_by_paper_id(self, paper_id: str) -> int:
        """删除一篇文献的全部向量。返回删除条数。"""


class InMemoryVectorStore(BaseVectorStore):
    """进程内向量库。可选择把快照写到 JSON，便于测试持久化接口。"""

    def __init__(
        self,
        persist_path: Path | None = None,
        *,
        manifest: dict | None = None,
    ) -> None:
        self.persist_path = persist_path
        self.manifest = dict(manifest) if manifest is not None else None
        self._items: dict[str, tuple[Chunk, list[float]]] = {}
        self._cache: dict | None = None
        if persist_path is not None and persist_path.is_file():
            self._load(persist_path)

    def __len__(self) -> int:
        return len(self._items)

    def reuse_vectors(self, source: InMemoryVectorStore, chunks: list[Chunk], manifest: dict) -> None:
        """只允许相同模型、顺序、编号及索引文本的快照复用向量。"""
        def identity(data):
            return {k: v for k, v in (data or {}).items() if k != "page_sha256"}

        if (identity(source.manifest) != identity(manifest)
                or list(source._items) != [c.chunk_id for c in chunks]
                or any(source._items[c.chunk_id][0].content != c.content for c in chunks)):
            raise ValueError("索引文本、编号或模型不一致，无法复用旧向量")
        self.manifest = manifest
        self._items = {c.chunk_id: (c, source._items[c.chunk_id][1]) for c in chunks}
        self._invalidate_cache()
        self._dump()

    def add_documents(self, chunks: list[Chunk], vectors: list[list[float]]) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks 与 vectors 数量不一致")
        created = 0
        for chunk, vector in zip(chunks, vectors):
            if chunk.chunk_id not in self._items:
                created += 1
            self._items[chunk.chunk_id] = (chunk, list(vector))
        self._invalidate_cache()
        self._dump()
        return created

    def search(
        self,
        query_vector: list[float],
        top_k: int,
        *,
        paper_id: str | None = None,
    ) -> list[tuple[Chunk, float]]:
        if top_k <= 0:
            return []
        cache = self._build_cache()
        if cache is None:
            # 向量维度不一致时保留逐条 ``cosine`` 的旧语义（长度不一致记 0）。
            scored = [
                (chunk, cosine(query_vector, vector))
                for chunk, vector in self._items.values()
                if paper_id is None or chunk.paper_id == paper_id
            ]
            scored.sort(key=lambda item: item[1], reverse=True)
            return scored[:top_k]
        chunks: list[Chunk] = cache["chunks"]
        if not chunks:
            return []
        query_len = len(query_vector)
        if query_len != cache["dim"]:
            scored = [
                (chunk, 0.0)
                for chunk in chunks
                if paper_id is None or chunk.paper_id == paper_id
            ]
            scored.sort(key=lambda item: item[1], reverse=True)
            return scored[:top_k]
        if paper_id is None:
            matched_chunks = chunks
            matched_indices: list[int] | None = None
        else:
            matched_indices = [
                index for index, chunk in enumerate(chunks) if chunk.paper_id == paper_id
            ]
            if not matched_indices:
                return []
            matched_chunks = [chunks[index] for index in matched_indices]
        scores = self._score_matched(cache, query_vector, matched_indices)
        scored = [(chunk, float(score)) for chunk, score in zip(matched_chunks, scores)]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]

    def _invalidate_cache(self) -> None:
        self._cache = None

    def _build_cache(self) -> dict | None:
        if self._cache is not None:
            return self._cache
        chunks: list[Chunk] = []
        vectors: list[list[float]] = []
        for chunk, vector in self._items.values():
            chunks.append(chunk)
            vectors.append(vector)
        if not vectors:
            self._cache = {
                "chunks": [],
                "dim": 0,
                "matrix": None,
                "vectors": [],
                "norms": [],
            }
            return self._cache
        dims = {len(vector) for vector in vectors}
        if len(dims) != 1:
            return None
        dim = next(iter(dims))
        if _np is not None:
            matrix = _np.asarray(vectors, dtype=_np.float64)
            norms = _np.sqrt(_np.einsum("ij,ij->i", matrix, matrix))
            self._cache = {
                "chunks": chunks,
                "dim": dim,
                "matrix": matrix,
                "vectors": None,
                "norms": norms,
            }
        else:
            norms = [math.sqrt(sum(value * value for value in vector)) for vector in vectors]
            self._cache = {
                "chunks": chunks,
                "dim": dim,
                "matrix": None,
                "vectors": vectors,
                "norms": norms,
            }
        return self._cache

    def _score_matched(
        self,
        cache: dict,
        query_vector: list[float],
        matched_indices: list[int] | None,
    ) -> list[float] | object:
        matrix = cache["matrix"]
        if matrix is not None:
            query = _np.asarray(query_vector, dtype=_np.float64)
            query_norm = float(_np.sqrt(_np.dot(query, query)))
            norms = cache["norms"] if matched_indices is None else cache["norms"][matched_indices]
            rows = matrix if matched_indices is None else matrix[matched_indices]
            if matched_indices is None and len(cache["chunks"]) == 0:
                return []
            if query_norm == 0.0:
                return _np.zeros(rows.shape[0], dtype=_np.float64)
            dots = rows @ query
            denominator = norms * query_norm
            return _np.divide(
                dots,
                denominator,
                out=_np.zeros_like(dots),
                where=denominator != 0.0,
            )
        vectors: list[list[float]] = cache["vectors"]
        norms: list[float] = cache["norms"]
        indices = range(len(vectors)) if matched_indices is None else matched_indices
        query_norm = math.sqrt(sum(value * value for value in query_vector))
        if query_norm == 0.0:
            return [0.0 for _ in indices]
        sumprod = getattr(math, "sumprod", None)
        scores: list[float] = []
        for index in indices:
            norm = norms[index]
            if norm == 0.0:
                scores.append(0.0)
                continue
            if sumprod is not None:
                dot = sumprod(query_vector, vectors[index])
            else:
                dot = sum(a * b for a, b in zip(query_vector, vectors[index]))
            scores.append(dot / (query_norm * norm))
        return scores

    def delete_by_paper_id(self, paper_id: str) -> int:
        keys = [key for key, (chunk, _) in self._items.items() if chunk.paper_id == paper_id]
        for key in keys:
            del self._items[key]
        if keys:
            self._invalidate_cache()
        self._dump()
        return len(keys)

    def _dump(self) -> None:
        if self.persist_path is None:
            return
        self.persist_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": "literature-qa-vector-index",
            "version": 2,
            "manifest": self.manifest,
            "entries": [
                {"chunk": chunk.model_dump(mode="json"), "vector": vector}
                for chunk, vector in self._items.values()
            ],
        }
        self.persist_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _load(self, path: Path) -> None:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, list):
            # v1 快照（无 manifest）仍可加载，但运行时不会把它当作正式索引复用。
            entries = payload
        else:
            self.manifest = payload.get("manifest")
            entries = payload.get("entries") or []
        for item in entries:
            chunk = Chunk.model_validate(item["chunk"])
            self._items[chunk.chunk_id] = (chunk, list(item["vector"]))
        self._invalidate_cache()


def build_index_manifest(
    embedding_config: dict,
    chunks: list[Chunk],
    index_texts: list[str],
) -> dict:
    """向量索引身份：维度配置 + 建库时的 chunk id / 索引文本摘要。"""

    if len(chunks) != len(index_texts):
        raise ValueError("chunks 与 index_texts 数量不一致")
    digest = hashlib.sha256()
    for chunk, text in zip(chunks, index_texts):
        digest.update(chunk.chunk_id.encode("utf-8"))
        digest.update(b"\0")
        digest.update(text.encode("utf-8"))
        digest.update(b"\0")
    pages = [(c.page, page_metadata(c.metadata)) for c in chunks]
    return {
        "version": 1,
        "chunk_count": len(chunks),
        "chunk_text_sha256": digest.hexdigest(),
        "page_sha256": hashlib.sha256(json.dumps(pages, sort_keys=True).encode()).hexdigest(),
        "embedding": dict(embedding_config),
    }
