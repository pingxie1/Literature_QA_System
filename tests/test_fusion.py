"""RRF 与去重保留来源。"""

from src.fusion.deduplicator import deduplicate_results
from src.fusion.rank_fusion import rrf_fusion
from src.schemas.retrieval import RetrievalResult


def _result(result_id: str, source: str, chunk_id: str | None, score: float) -> RetrievalResult:
    return RetrievalResult(
        result_id=result_id,
        source_type=source,
        content="同一段模拟证据",
        score=score,
        paper_id="M001",
        chunk_id=chunk_id,
        evidence="同一段模拟证据",
        metadata={"page": 3, "retrieval_path": source},
    )


def test_rrf_keeps_both_paths_for_same_chunk():
    vector = [_result("vector:c1", "vector", "M001:c1", 0.9)]
    bm25 = [_result("bm25:c1", "bm25", "M001:c1", 2.0)]
    fused = rrf_fusion([vector, bm25], k=60)
    assert len(fused) == 1
    assert fused[0].score == pytest_score()
    paths = {item["source_type"] for item in fused[0].metadata["retrieval_paths"]}
    assert paths == {"vector", "bm25"}
    assert fused[0].metadata["page"] == 3


def pytest_score() -> float:
    return 1 / 61 + 1 / 61


def test_deduplicate_unions_paths():
    results = rrf_fusion(
        [
            [_result("vector:c1", "vector", "M001:c1", 0.2)],
            [_result("bm25:c1", "bm25", "M001:c1", 0.4)],
        ]
    )
    deduped = deduplicate_results(results + results)
    assert len(deduped) == 1
    assert {item["source_type"] for item in deduped[0].metadata["retrieval_paths"]} == {"vector", "bm25"}
