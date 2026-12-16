"""Reciprocal Rank Fusion。融合后仍保留每一路的来源。"""

from __future__ import annotations

from src.schemas.retrieval import RetrievalResult


def _key(result: RetrievalResult) -> str:
    return result.chunk_id or result.result_id


def rrf_fusion(result_lists: list[list[RetrievalResult]], k: int = 60) -> list[RetrievalResult]:
    """按名次融合多路结果。``k`` 是 RRF 常数，默认 60。"""

    if k <= 0:
        raise ValueError("rrf k 必须大于 0")
    scores: dict[str, float] = {}
    chosen: dict[str, RetrievalResult] = {}
    paths: dict[str, list[dict]] = {}
    contributors: dict[str, list[RetrievalResult]] = {}

    for results in result_lists:
        for rank, result in enumerate(results, start=1):
            identity = _key(result)
            scores[identity] = scores.get(identity, 0.0) + 1.0 / (k + rank)
            contributor = {
                "source_type": result.source_type.value,
                "result_id": result.result_id,
                "rank": rank,
                "score": result.score,
            }
            paths.setdefault(identity, []).append(contributor)
            contributors.setdefault(identity, []).append(result)
            current = chosen.get(identity)
            if current is None:
                chosen[identity] = result.model_copy(deep=True)
                continue
            # 同一文本块被多路命中时，保留证据更完整的那一条正文。
            if result.evidence and not current.evidence:
                chosen[identity] = result.model_copy(deep=True)

    fused: list[RetrievalResult] = []
    for identity, result in chosen.items():
        metadata = dict(result.metadata)
        metadata["retrieval_paths"] = paths[identity]
        metadata["rrf_score"] = scores[identity]
        entity_ids = list(result.entity_ids)
        for contributor_result in contributors[identity]:
            entity_ids.extend(contributor_result.entity_ids)
        fused.append(
            result.model_copy(
                update={
                    "score": scores[identity],
                    "metadata": metadata,
                    "entity_ids": list(dict.fromkeys(entity_ids)),
                }
            )
        )
    fused.sort(key=lambda item: item.score, reverse=True)
    return fused
