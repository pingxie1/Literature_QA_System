"""向量库适配器。核心流程只依赖 ``BaseVectorStore``，不绑定具体产品。"""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
from zipfile import BadZipFile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Sequence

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


def snapshot_paths(path: Path) -> tuple[Path, Path, Path]:
    stem = path.name.removesuffix(".json").removesuffix(".meta").removesuffix(".npz").removesuffix(".vectors")
    return (path.with_name(stem + ".json"), path.with_name(stem + ".meta.json"),
            path.with_name(stem + ".vectors.npz"))


def index_exists(path: Path) -> bool:
    legacy, meta, vectors = snapshot_paths(path)
    return legacy.is_file() or (meta.is_file() and vectors.is_file())


class InMemoryVectorStore(BaseVectorStore):
    """自动优先读取 v3 二进制快照，兼容旧 JSON 及无持久化的内存模式。"""

    def __init__(
        self,
        persist_path: Path | None = None,
        *,
        manifest: dict | None = None,
        format: str | None = None,
    ) -> None:
        if format not in {None, "npz", "json"}:
            raise ValueError("不支持的向量索引格式")
        self.format = format or ("npz" if persist_path and persist_path.suffix == ".npz" else "json")
        self.persist_path = persist_path
        self.manifest = dict(manifest) if manifest is not None else None
        self._items: dict[str, tuple[Chunk, Sequence[float]]] = {}
        self._cache: dict | None = None
        if persist_path is not None:
            legacy, meta, vectors = snapshot_paths(persist_path)
            if format != "json" and meta.is_file() and vectors.is_file():
                self._load(legacy)
            elif persist_path.is_file() and persist_path.suffix != ".npz":
                self._load(persist_path, prefer_binary=False)
            elif legacy.is_file() and persist_path.suffix == ".npz":
                self._load(legacy, prefer_binary=False)
            elif meta.exists() or vectors.exists():
                raise ValueError("二进制向量索引文件不完整")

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
        vectors: list[Sequence[float]] = []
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
            # 旧 JSON 与内存接口保留原双精度余弦契约，v3 全程单精度。
            dtype = _np.float32 if self.format == "npz" else _np.float64
            matrix = _np.asarray(vectors, dtype=dtype)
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
            query = _np.asarray(query_vector, dtype=matrix.dtype)
            query_norm = float(_np.sqrt(_np.dot(query, query)))
            norms = cache["norms"] if matched_indices is None else cache["norms"][matched_indices]
            rows = matrix if matched_indices is None else matrix[matched_indices]
            if matched_indices is None and len(cache["chunks"]) == 0:
                return []
            if query_norm == 0.0:
                return _np.zeros(rows.shape[0], dtype=matrix.dtype)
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

    def save(self, path: Path, format: str) -> None:
        if format not in {"npz", "json"}:
            raise ValueError("不支持的向量索引格式")
        if format != self.format:
            self._invalidate_cache()
        self.persist_path, self.format = path, format
        self._dump()

    def _dump_npz(self, path: Path) -> None:
        if _np is None:
            raise RuntimeError("二进制向量索引需要 numpy")
        _, meta, vectors = snapshot_paths(path)
        cache = self._build_cache()
        if cache is None:
            raise ValueError("向量维度必须一致")
        matrix = cache["matrix"] if len(self) else _np.empty((0, 0), dtype=_np.float32)
        matrix = matrix.astype(_np.float32, copy=False)
        if not _np.isfinite(matrix).all():
            raise ValueError("向量包含非有限数值")
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            data = Path(tmp) / vectors.name
            info = Path(tmp) / meta.name
            norms = _np.sqrt(_np.einsum("ij,ij->i", matrix, matrix))
            _np.savez_compressed(data, vectors=matrix, norms=norms)
            payload = dict(format="literature-qa-vector-index", version=3, manifest=self.manifest,
                           vectors_sha256=hashlib.sha256(data.read_bytes()).hexdigest(),
                           chunks=[c.model_dump(mode="json") for c in cache["chunks"]])
            info.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
            data.replace(vectors)
            info.replace(meta)

    def _dump(self) -> None:
        if self.persist_path is None:
            return
        self.persist_path.parent.mkdir(parents=True, exist_ok=True)
        if self.format == "npz":
            self._dump_npz(self.persist_path)
            return
        payload = {
            "format": "literature-qa-vector-index",
            "version": 2,
            "manifest": self.manifest,
            "entries": [
                {"chunk": chunk.model_dump(mode="json"), "vector": [float(x) for x in vector]}
                for chunk, vector in self._items.values()
            ],
        }
        with tempfile.TemporaryDirectory(dir=self.persist_path.parent) as tmp:
            data = Path(tmp) / self.persist_path.name
            data.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
            data.replace(self.persist_path)
        # 显式刷新 JSON 时同步已有副本，防止自动加载过期的二进制索引。
        _, meta, vectors = snapshot_paths(self.persist_path)
        if meta.is_file() and vectors.is_file():
            self._dump_npz(self.persist_path)

    def _load_npz(self, meta: Path, vectors: Path) -> None:
        if _np is None:
            raise RuntimeError("二进制向量索引需要 numpy")
        payload = json.loads(meta.read_bytes())
        if (not isinstance(payload, dict) or payload.get("version") != 3
                or payload.get("format") != "literature-qa-vector-index"
                or not isinstance(payload.get("chunks"), list)):
            raise ValueError("二进制向量索引元数据损坏")
        with vectors.open("rb") as stream:
            if payload.get("vectors_sha256") and hashlib.file_digest(stream, "sha256").hexdigest() != payload["vectors_sha256"]:
                raise ValueError("向量快照与元数据不匹配")
            stream.seek(0)
            try:
                with _np.load(stream, allow_pickle=False) as data:
                    matrix, norms = data["vectors"], data["norms"]
            except (BadZipFile, KeyError, EOFError, OSError) as exc:
                raise ValueError("二进制向量索引损坏") from exc
        chunks = [Chunk.model_validate(c) for c in payload["chunks"]]
        if (matrix.dtype != _np.float32 or norms.dtype != _np.float32
                or matrix.ndim != 2 or matrix.shape[0] != len(chunks) or norms.shape != (len(chunks),)
                or len({c.chunk_id for c in chunks}) != len(chunks)
                or not _np.isfinite(matrix).all() or not _np.isfinite(norms).all()
                or not _np.allclose(norms, _np.linalg.norm(matrix, axis=1), rtol=1e-5)):
            raise ValueError("向量矩阵、模长或块编号无效")
        self.manifest = payload.get("manifest")
        self.format = "npz"
        matrix.flags.writeable = norms.flags.writeable = False
        self._items = {c.chunk_id: (c, row) for c, row in zip(chunks, matrix)}
        self._cache = dict(chunks=chunks, dim=matrix.shape[1], matrix=matrix, vectors=None, norms=norms)

    def _load(self, path: Path, *, prefer_binary: bool = True) -> None:
        _, meta, vectors = snapshot_paths(path)
        if prefer_binary and meta.is_file() and vectors.is_file():
            self._load_npz(meta, vectors)
            return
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


_LEGACY_LOCAL_MANIFEST_KEYS = (
    "provider",
    "model_name",
    "model_path",
    "batch_size",
    "max_length",
    "hash_dimension",
)
_SECRET_KEY_MARKERS = ("api_key", "secret", "password", "token", "authorization")


def embedding_manifest_identity(embedding_config: object) -> dict:
    """把 embedding 配置收敛为可落盘的向量空间白名单身份，绝不写入密钥或运行参数。

    - ``local`` / ``hash``：严格保留既有 6 字段，确保与历史本地快照 100% 兼容；
    - ``api``：只保留 ``provider``、``model_name`` 与 ``endpoint_digest``，
      修改超时/重试/批量/缓存/回退或密钥不会污染磁盘也不会导致索引失效。
    """

    if hasattr(embedding_config, "model_dump"):
        raw = dict(embedding_config.model_dump())  # type: ignore[union-attr]
    elif isinstance(embedding_config, dict):
        raw = dict(embedding_config)
    else:
        raise TypeError("embedding_config 必须是 dict 或 EmbeddingConfig")

    provider = str(raw.get("provider") or "").strip().lower()
    if provider == "api":
        from src.embedding.api_model import embedding_endpoint_digest

        digest = raw.get("endpoint_digest")
        if not digest:
            digest = embedding_endpoint_digest(raw.get("base_url"))
        return {
            "provider": "api",
            "model_name": (raw.get("model_name") or "").strip() or None,
            "endpoint_digest": digest,
        }
    if provider in {"local", "hash"}:
        return {key: raw.get(key) for key in _LEGACY_LOCAL_MANIFEST_KEYS}
    return {
        key: value
        for key, value in raw.items()
        if not any(marker in str(key).lower() for marker in _SECRET_KEY_MARKERS)
    }


def build_index_manifest(
    embedding_config: object,
    chunks: list[Chunk],
    index_texts: list[str],
) -> dict:
    """向量索引身份：白名单向量空间配置 + 建库时的 chunk id / 索引文本摘要。"""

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
        "embedding": embedding_manifest_identity(embedding_config),
    }
