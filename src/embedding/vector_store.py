"""向量库适配器。核心流程只依赖 ``BaseVectorStore``，不绑定具体产品。"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from pathlib import Path

from src.schemas.chunk import Chunk
from src.text_utils import cosine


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
        if persist_path is not None and persist_path.is_file():
            self._load(persist_path)

    def __len__(self) -> int:
        return len(self._items)

    def add_documents(self, chunks: list[Chunk], vectors: list[list[float]]) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks 与 vectors 数量不一致")
        created = 0
        for chunk, vector in zip(chunks, vectors):
            if chunk.chunk_id not in self._items:
                created += 1
            self._items[chunk.chunk_id] = (chunk, list(vector))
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
        scored = [
            (chunk, cosine(query_vector, vector))
            for chunk, vector in self._items.values()
            if paper_id is None or chunk.paper_id == paper_id
        ]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]

    def delete_by_paper_id(self, paper_id: str) -> int:
        keys = [key for key, (chunk, _) in self._items.items() if chunk.paper_id == paper_id]
        for key in keys:
            del self._items[key]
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
    return {
        "version": 1,
        "chunk_count": len(chunks),
        "chunk_text_sha256": digest.hexdigest(),
        "embedding": dict(embedding_config),
    }
