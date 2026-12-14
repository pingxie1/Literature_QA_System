"""向量检索。没有正式索引时必须显式传入 Mock 索引，不能假装已经建库。"""

from __future__ import annotations

from src.embedding.base import BaseEmbedding
from src.embedding.vector_store import BaseVectorStore
from src.exceptions import RetrievalError
from src.schemas.retrieval import RetrievalResult, SourceType


class VectorSearcher:
    """绑定一个编码器与一个向量库。"""

    def __init__(self, embedder: BaseEmbedding, store: BaseVectorStore) -> None:
        self.embedder = embedder
        self.store = store

    def search(
        self,
        query: str,
        top_k: int = 5,
        *,
        paper_id: str | None = None,
    ) -> list[RetrievalResult]:
        if not query.strip():
            return []
        vector = self.embedder.encode([query])[0]
        hits = self.store.search(vector, top_k, paper_id=paper_id)
        results: list[RetrievalResult] = []
        for rank, (chunk, score) in enumerate(hits, start=1):
            results.append(
                RetrievalResult(
                    result_id=f"vector:{chunk.chunk_id}",
                    source_type=SourceType.VECTOR,
                    content=chunk.content,
                    score=float(score),
                    paper_id=chunk.paper_id,
                    chunk_id=chunk.chunk_id,
                    evidence=chunk.content,
                    metadata={
                        "rank": rank,
                        "section": chunk.section,
                        "page": chunk.page,
                        "block_type": chunk.block_type.value,
                        "paper_title": chunk.metadata.get("paper_title"),
                        "caption_text": chunk.metadata.get("caption_text"),
                        "retrieval_path": "vector",
                        # FIX-4：父块关联必须随命中带上来，否则 expand_to_parents 拿不到上下文
                        "parent_id": chunk.metadata.get("parent_id"),
                        "section_path": list(chunk.metadata.get("section_path") or []),
                    },
                )
            )
        return results


_default_searcher: VectorSearcher | None = None


def configure_vector_search(searcher: VectorSearcher | None) -> None:
    """设置进程内默认检索器。测试应传入自己的实例，不要依赖全局状态。"""

    global _default_searcher
    _default_searcher = searcher


def vector_search(
    query: str,
    top_k: int = 5,
    searcher: VectorSearcher | None = None,
    paper_id: str | None = None,
) -> list[RetrievalResult]:
    """向量语义检索。Stage 0 的默认实现是哈希向量，不是正式语义模型。"""

    active = searcher or _default_searcher
    if active is None:
        raise RetrievalError("向量索引未配置。当前阶段没有正式向量库。")
    return active.search(query, top_k, paper_id=paper_id)
