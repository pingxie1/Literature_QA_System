"""向量库适配器。核心流程只依赖 ``BaseVectorStore``，不绑定具体产品。"""

from __future__ import annotations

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
    def search(self, query_vector: list[float], top_k: int) -> list[tuple[Chunk, float]]:
        """按相似度降序返回。"""

    @abstractmethod
    def delete_by_paper_id(self, paper_id: str) -> int:
        """删除一篇文献的全部向量。返回删除条数。"""


class InMemoryVectorStore(BaseVectorStore):
    """进程内向量库。可选择把快照写到 JSON，便于测试持久化接口。"""

    def __init__(self, persist_path: Path | None = None) -> None:
        self.persist_path = persist_path
        self._items: dict[str, tuple[Chunk, list[float]]] = {}
        if persist_path is not None and persist_path.is_file():
            self._load(persist_path)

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

    def search(self, query_vector: list[float], top_k: int) -> list[tuple[Chunk, float]]:
        if top_k <= 0:
            return []
        scored = [
            (chunk, cosine(query_vector, vector))
            for chunk, vector in self._items.values()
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
        payload = [
            {"chunk": chunk.model_dump(mode="json"), "vector": vector}
            for chunk, vector in self._items.values()
        ]
        self.persist_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _load(self, path: Path) -> None:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for item in payload:
            chunk = Chunk.model_validate(item["chunk"])
            self._items[chunk.chunk_id] = (chunk, list(item["vector"]))
