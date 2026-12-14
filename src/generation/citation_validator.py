"""引用校验。页码和文献编号只来自检索证据，不相信模型自己写的出处。"""

from __future__ import annotations

from collections.abc import Sequence

from src.schemas.answer import AnswerResult, AnswerStatus
from src.schemas.retrieval import Matched, RetrievalResult
from src.schemas.validation import ValidationResult

_REFUSAL = "根据当前检索证据，无法确定。"


def _children(evidence: Sequence[Matched | RetrievalResult]) -> list[RetrievalResult]:
    """引用只能落到子块：父块是上下文附随品，不参与 citation（FIX-4 第 3 条）。"""

    return [item.child if isinstance(item, Matched) else item for item in evidence]


def validate_citations(
    answer: AnswerResult,
    evidence: Sequence[Matched | RetrievalResult],
) -> ValidationResult:
    """检查草稿引用是否都能落到证据上，并在 ``details['answer']`` 给出落地后的答案。"""

    evidence = _children(evidence)
    by_id = {item.result_id: item for item in evidence}
    warnings: list[str] = []
    errors: list[str] = []
    kept_ids: list[str] = []
    for evidence_id in answer.evidence_ids:
        if evidence_id in by_id and evidence_id not in kept_ids:
            kept_ids.append(evidence_id)
        elif evidence_id not in by_id:
            warnings.append(f"丢弃无法对应检索证据的引用: {evidence_id}")

    if answer.status == AnswerStatus.INSUFFICIENT or not kept_ids:
        if answer.status == AnswerStatus.ANSWERED and answer.evidence_ids:
            errors.append("模型给出的引用都不在检索证据中")
        grounded = answer.model_copy(
            update={
                "answer": _REFUSAL,
                "citations": [],
                "evidence_ids": [],
                "status": AnswerStatus.INSUFFICIENT,
                "retrieval_results": [item.model_dump(mode="json") for item in evidence],
            }
        )
        return ValidationResult(
            ok=not errors,
            errors=errors,
            warnings=warnings,
            details={"answer": grounded.model_dump(mode="json")},
        )

    citations = []
    for index, evidence_id in enumerate(kept_ids, start=1):
        item = by_id[evidence_id]
        citations.append(
            {
                "citation_index": index,
                "evidence_id": item.result_id,
                "paper_id": item.paper_id,
                "chunk_id": item.chunk_id,
                "page": item.metadata.get("page"),
                "section": item.metadata.get("section"),
                "source_type": item.source_type.value,
                "quote": (item.evidence or item.content)[:400],
            }
        )
    grounded = answer.model_copy(
        update={
            "citations": citations,
            "evidence_ids": kept_ids,
            "status": AnswerStatus.ANSWERED,
            "retrieval_results": [item.model_dump(mode="json") for item in evidence],
        }
    )
    return ValidationResult(
        ok=True,
        errors=errors,
        warnings=warnings,
        details={"answer": grounded.model_dump(mode="json")},
    )
