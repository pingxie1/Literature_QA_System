"""BM25 关键词检索。纯 Python 实现，避免 Stage 0 额外安装检索库。"""

from __future__ import annotations

import math
from collections import Counter

from src.chunking.pages import page_metadata
from src.exceptions import RetrievalError
from src.retrieval.index_text import matches_retrieval_scope
from src.schemas.chunk import Chunk
from src.schemas.retrieval import RetrievalResult, SourceType
from src.text_utils import tokenize


class BM25Searcher:
    """Okapi BM25。"""

    def __init__(
        self,
        chunks: list[Chunk],
        k1: float = 1.5,
        b: float = 0.75,
        texts: list[str] | None = None,
    ) -> None:
        self.chunks = list(chunks)
        self.k1 = k1
        self.b = b
        source = list(texts) if texts is not None else [chunk.content for chunk in self.chunks]
        if len(source) != len(self.chunks):
            raise RetrievalError("BM25 索引文本与块数量不一致")
        self._docs = [tokenize(text) for text in source]
        self._doc_freq: Counter[str] = Counter()
        for tokens in self._docs:
            self._doc_freq.update(set(tokens))
        lengths = [len(tokens) for tokens in self._docs]
        self._avg_len = (sum(lengths) / len(lengths)) if lengths else 0.0
        self._term_freqs = [Counter(tokens) for tokens in self._docs]

    def search(
        self,
        query: str,
        top_k: int = 5,
        *,
        paper_id: str | None = None,
        retrieval_scope: str | None = "default",
    ) -> list[RetrievalResult]:
        tokens = tokenize(query)
        if not tokens or not self.chunks or top_k <= 0:
            return []
        total = len(self.chunks)
        scores: list[tuple[int, float]] = []
        for index, term_freq in enumerate(self._term_freqs):
            if retrieval_scope is not None and not matches_retrieval_scope(
                self.chunks[index], retrieval_scope
            ):
                continue
            length = len(self._docs[index]) or 1
            score = 0.0
            for token in tokens:
                frequency = term_freq.get(token, 0)
                if frequency == 0:
                    continue
                document_frequency = self._doc_freq.get(token, 0)
                idf = math.log(1 + (total - document_frequency + 0.5) / (document_frequency + 0.5))
                numerator = frequency * (self.k1 + 1)
                denominator = frequency + self.k1 * (1 - self.b + self.b * length / (self._avg_len or 1))
                score += idf * numerator / denominator
            if score > 0:
                scores.append((index, score))
        if paper_id is not None:
            scores = [
                (index, score)
                for index, score in scores
                if self.chunks[index].paper_id == paper_id
            ]
        scores.sort(key=lambda item: item[1], reverse=True)
        results: list[RetrievalResult] = []
        for rank, (index, score) in enumerate(scores[:top_k], start=1):
            chunk = self.chunks[index]
            meta = {
                "rank": rank,
                "section": chunk.section,
                "page": chunk.page,
                **page_metadata(chunk.metadata),
                "block_type": chunk.block_type.value,
                "paper_title": chunk.metadata.get("paper_title"),
                "caption_text": chunk.metadata.get("caption_text"),
                "retrieval_path": "bm25",
                # FIX-4：父块关联必须随命中带上来，否则 expand_to_parents 拿不到上下文
                "parent_id": chunk.metadata.get("parent_id"),
                "section_path": list(chunk.metadata.get("section_path") or []),
            }
            if "retrieval_scope" in chunk.metadata:
                meta["retrieval_scope"] = chunk.metadata.get("retrieval_scope")
                meta["purpose"] = chunk.metadata.get("purpose")
            results.append(
                RetrievalResult(
                    result_id=f"bm25:{chunk.chunk_id}",
                    source_type=SourceType.BM25,
                    content=chunk.content,
                    score=float(score),
                    paper_id=chunk.paper_id,
                    chunk_id=chunk.chunk_id,
                    evidence=chunk.content,
                    metadata=meta,
                )
            )
        return results


_default_searcher: BM25Searcher | None = None


def configure_bm25_search(searcher: BM25Searcher | None) -> None:
    global _default_searcher
    _default_searcher = searcher


def bm25_search(
    query: str,
    top_k: int = 5,
    searcher: BM25Searcher | None = None,
    paper_id: str | None = None,
) -> list[RetrievalResult]:
    """关键词检索。未配置索引时失败，而不是返回空并假装没有命中。"""

    active = searcher or _default_searcher
    if active is None:
        raise RetrievalError("BM25 索引未配置。")
    return active.search(query, top_k, paper_id=paper_id)
