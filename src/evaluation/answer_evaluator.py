"""答案侧检查。不调用大模型，也不把 Mock 通过写成真实评测。"""

from __future__ import annotations

from src.schemas.answer import AnswerResult, AnswerStatus


def score_answer(answer: AnswerResult, gold: dict) -> dict:
    """对照人工给定的检查项打分。

    ``gold`` 可包含：

    - ``expect_insufficient``：是否应当无法确定
    - ``relevant_evidence_ids``：可接受的证据 ID
    - ``required_evidence_ids``：必须被引用的证据 ID
    """

    cited = set(answer.evidence_ids)
    relevant = set(gold.get("relevant_evidence_ids") or [])
    required = set(gold.get("required_evidence_ids") or [])
    expect_insufficient = bool(gold.get("expect_insufficient"))
    citation_precision = 1.0
    if cited:
        citation_precision = len(cited & relevant) / len(cited) if relevant else 0.0
    citation_recall = 1.0 if not required else len(cited & required) / len(required)
    status_ok = (
        answer.status == AnswerStatus.INSUFFICIENT
        if expect_insufficient
        else answer.status == AnswerStatus.ANSWERED
    )
    return {
        "status_ok": status_ok,
        "citation_precision": citation_precision,
        "required_citation_recall": citation_recall,
        "unsupported_citations": sorted(cited - relevant) if relevant else [],
        "uses_mock_notice": bool(answer.notice and "Mock" in answer.notice),
    }
