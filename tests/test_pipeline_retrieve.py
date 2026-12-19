"""A3：QAPipeline.retrieve 公开接口与向量检索分项计时。"""

from __future__ import annotations

import pytest

from src.config.settings import load_config
from src.exceptions import DependencyError
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.schemas.chunk import Chunk
from src.schemas.retrieval import RetrievalResult
from src.retrieval.vector_search import VectorSearcher


class _Embedding:
    def encode(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]


class _Store:
    def search(self, query_vector, top_k, *, paper_id=None):
        del query_vector, top_k, paper_id
        chunk = Chunk(
            chunk_id="P001:c0001",
            paper_id="P001",
            content="DPR",
            section="2",
            page=1,
            block_type="paragraph",
        )
        return [(chunk, 0.9)]


def test_vector_searcher_records_timings():
    searcher = VectorSearcher(_Embedding(), _Store())
    results = searcher.search("DPR", top_k=1)
    assert isinstance(results[0], RetrievalResult)
    assert searcher.last_timings["embed"] >= 0.0
    assert searcher.last_timings["store_search"] >= 0.0


def test_public_retrieve_modes_and_timings():
    settings = load_config()
    settings.neo4j.uri = "mock://reviewed-corpus"
    settings.neo4j.user = None
    settings.neo4j.password = None
    settings.embedding.provider = "hash"
    settings.retrieval.rerank.enabled = False
    pipeline = build_runtime(settings=settings, llm=MockLLM())
    for mode in ("bm25", "vector", "hybrid"):
        matched = pipeline.retrieve("DPR 在 Natural Questions 上如何评测？", mode, 5)
        assert isinstance(matched, list)
        timings = pipeline.last_retrieve_timings
        assert {"embed", "vector_search", "bm25", "fuse", "rerank", "total"} <= set(timings)
        assert timings["total"] >= 0.0
    with pytest.raises(ValueError):
        pipeline.retrieve("问题", "unknown", 5)
    with pytest.raises(ValueError):
        pipeline.retrieve("问题", "bm25", 0)
    # 配置关闭重排且未注入 reranker：显式要求重排必须失败
    with pytest.raises(DependencyError):
        pipeline.retrieve("问题", "hybrid", 5, rerank=True)
