"""向量检索。没有正式索引时必须显式传入 Mock 索引，不能假装已经建库。"""

from __future__ import annotations

import time

from src.chunking.pages import page_metadata
from src.embedding.base import BaseEmbedding
from src.embedding.vector_store import BaseVectorStore
from src.exceptions import RetrievalError
from src.retrieval.index_text import matches_retrieval_scope
from src.schemas.retrieval import RetrievalResult, SourceType


class VectorSearcher:
    """绑定一个编码器与一个向量库。"""

    def __init__(self, embedder: BaseEmbedding, store: BaseVectorStore) -> None:
        self.embedder = embedder
        self.store = store
        #: 最近一次 ``search`` 的分项耗时（秒），供评测拆分 embed / store 延迟。
        self.last_timings: dict[str, float] = {"embed": 0.0, "store_search": 0.0}

    def search(
        self,
        query: str,
        top_k: int = 5,
        *,
        paper_id: str | None = None,
        retrieval_scope: str | None = "default",
    ) -> list[RetrievalResult]:
        if not query.strip():
            self.last_timings = {"embed": 0.0, "store_search": 0.0}
            return []
        started = time.perf_counter()
        vector = self.embedder.encode([query])[0]
        embed_seconds = time.perf_counter() - started
        return self.search_by_vector(
            vector,
            top_k,
            paper_id=paper_id,
            embed_seconds=embed_seconds,
            retrieval_scope=retrieval_scope,
        )

    def search_by_vector(
        self,
        vector: list[float],
        top_k: int = 5,
        *,
        paper_id: str | None = None,
        embed_seconds: float = 0.0,
        retrieval_scope: str | None = "default",
    ) -> list[RetrievalResult]:
        """用已编码的查询向量检索，便于把查询编码与向量库检索分开计时。"""

        if top_k <= 0:
            self.last_timings = {"embed": embed_seconds, "store_search": 0.0}
            return []
        started = time.perf_counter()
        fetch_k = top_k if retrieval_scope is None else max(top_k * 4, top_k + 20)
        hits = self.store.search(vector, fetch_k, paper_id=paper_id)
        if retrieval_scope is not None:
            hits = [(c, s) for c, s in hits if matches_retrieval_scope(c, retrieval_scope)][:top_k]
        else:
            hits = hits[:top_k]
        self.last_timings = {
            "embed": embed_seconds,
            "store_search": time.perf_counter() - started,
        }
        results: list[RetrievalResult] = []
        for rank, (chunk, score) in enumerate(hits, start=1):
            meta = {
                "rank": rank,
                "section": chunk.section,
                "page": chunk.page,
                **page_metadata(chunk.metadata),
                "block_type": chunk.block_type.value,
                "paper_title": chunk.metadata.get("paper_title"),
                "caption_text": chunk.metadata.get("caption_text"),
                "retrieval_path": "vector",
                # FIX-4：父块关联必须随命中带上来，否则 expand_to_parents 拿不到上下文
                "parent_id": chunk.metadata.get("parent_id"),
                "section_path": list(chunk.metadata.get("section_path") or []),
            }
            if "retrieval_scope" in chunk.metadata:
                meta["retrieval_scope"] = chunk.metadata.get("retrieval_scope")
                meta["purpose"] = chunk.metadata.get("purpose")
            results.append(
                RetrievalResult(
                    result_id=f"vector:{chunk.chunk_id}",
                    source_type=SourceType.VECTOR,
                    content=chunk.content,
                    score=float(score),
                    paper_id=chunk.paper_id,
                    chunk_id=chunk.chunk_id,
                    evidence=chunk.content,
                    metadata=meta,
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
