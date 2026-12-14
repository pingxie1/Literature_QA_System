"""检索结果去重。合并时保留全部检索路径，不丢证据来源。"""

from __future__ import annotations

import re

from src.schemas.retrieval import RetrievalResult


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _identity(result: RetrievalResult) -> str:
    if result.chunk_id:
        return f"chunk:{result.chunk_id}"
    if result.metadata.get("relation_id"):
        return f"relation:{result.metadata['relation_id']}"
    return f"text:{result.paper_id}:{_normalize(result.content)}"


def deduplicate_results(results: list[RetrievalResult]) -> list[RetrievalResult]:
    """相同文本块或相同关系只留一条，分数取较高者，路径取并集。"""

    ordered: dict[str, RetrievalResult] = {}
    for result in results:
        identity = _identity(result)
        existing = ordered.get(identity)
        if existing is None:
            ordered[identity] = result.model_copy(deep=True)
            continue
        paths = list(existing.metadata.get("retrieval_paths") or [])
        paths.extend(result.metadata.get("retrieval_paths") or [])
        if not paths:
            paths = [
                {"source_type": existing.source_type.value, "result_id": existing.result_id, "score": existing.score},
                {"source_type": result.source_type.value, "result_id": result.result_id, "score": result.score},
            ]
        metadata = dict(existing.metadata)
        metadata["retrieval_paths"] = paths
        entity_ids = list(dict.fromkeys([*existing.entity_ids, *result.entity_ids]))
        kept = existing if existing.score >= result.score else result.model_copy(deep=True)
        kept_metadata = dict(kept.metadata)
        kept_metadata["retrieval_paths"] = paths
        ordered[identity] = kept.model_copy(
            update={"metadata": {**metadata, **kept_metadata, "retrieval_paths": paths}, "entity_ids": entity_ids}
        )
    return list(ordered.values())
