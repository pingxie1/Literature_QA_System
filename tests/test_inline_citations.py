"""S28：逐句内联引用缩小证据边界，同时兼容没有内联引用的旧答案。"""

from __future__ import annotations

import json

from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.prompt_builder import PROMPT_VERSION, PROMPT_VERSION_STRUCTURED_GRAPH, build_prompt
from src.schemas.answer import AnswerStatus
from src.schemas.retrieval import RetrievalResult


def _evidence(chunk_id: str, content: str) -> RetrievalResult:
    result_id = f"vector:{chunk_id}"
    return RetrievalResult(
        result_id=result_id,
        source_type="vector",
        content=content,
        score=0.9,
        paper_id=chunk_id.split(":")[0],
        chunk_id=chunk_id,
        evidence=content,
        metadata={},
    )


def _validate(answer: str, ids: list[str], evidence: list[RetrievalResult]):
    draft = parse_answer(
        json.dumps(
            {"answer": answer, "evidence_ids": ids, "status": "answered"},
            ensure_ascii=False,
        ),
        question="问",
        mode="hybrid",
    )
    return validate_citations(draft, evidence)


def test_inline_citation_limits_sentence_to_its_own_chunk():
    first = _evidence("P001:c0001", "检索器达到 44.5%。")
    second = _evidence("P001:c0002", "额外数据达到 11.8%。")
    # 第二句引用了错块：A 不在证据里，虽然 B 含有 11.8%，也不能用全局并集放行。
    checked = _validate(
        "检索器达到 44.5%。 [vector:P001:c0001] "
        "额外数据达到 11.8%。 [vector:P001:c0001]",
        ["vector:P001:c0001", "vector:P001:c0002"],
        [first, second],
    )
    grounded = checked.details["answer"]
    assert "44.5%" in grounded["answer"]
    assert "11.8%" not in grounded["answer"]
    assert any("11.8%" in warning for warning in checked.warnings)


def test_sentence_can_cite_multiple_chunks():
    first = _evidence("P001:c0001", "在 NQ 上评测。")
    second = _evidence("P001:c0002", "评价指标为 Exact Match。")
    checked = _validate(
        "在 NQ 上评测，评价指标为 Exact Match。 [vector:P001:c0001] [vector:P001:c0002]",
        ["vector:P001:c0001", "vector:P001:c0002"],
        [first, second],
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "Exact Match" in grounded["answer"]


def test_multiple_ids_inside_one_bracket_are_parsed():
    first = _evidence("P001:c0001", "在 NQ 上评测。")
    second = _evidence("P001:c0002", "评价指标为 Exact Match。")
    checked = _validate(
        "在 NQ 上评测，评价指标为 Exact Match。 "
        "[vector:P001:c0001, vector:P001:c0002]",
        ["vector:P001:c0001", "vector:P001:c0002"],
        [first, second],
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "Exact Match" in grounded["answer"]


def test_citation_after_sentence_punctuation_belongs_to_previous_sentence():
    first = _evidence("P001:c0001", "结果达到 10。")
    second = _evidence("P001:c0002", "结果达到 20。")
    # 句号后的 [A] 应归属第一句；第一句的 20 在 A 中不存在，必须删掉。
    checked = _validate(
        "结果达到 20。 [vector:P001:c0001] 结果达到 10。",
        ["vector:P001:c0001", "vector:P001:c0002"],
        [first, second],
    )
    grounded = checked.details["answer"]
    assert "20" not in grounded["answer"]
    assert "10" in grounded["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED


def test_legacy_answer_without_inline_citations_keeps_global_union_behavior():
    first = _evidence("P001:c0001", "结果达到 10。")
    second = _evidence("P001:c0002", "结果达到 20。")
    checked = _validate(
        "结果达到 10，额外结果达到 20。",
        ["vector:P001:c0001", "vector:P001:c0002"],
        [first, second],
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "10" in grounded["answer"]
    assert "20" in grounded["answer"]


def test_prompt_requires_per_sentence_inline_citations():
    assert PROMPT_VERSION == "qa-answer-v11-pdf-pages"
    assert PROMPT_VERSION_STRUCTURED_GRAPH == "qa-answer-v12-structured-graph-pdf-pages"
    prompt = build_prompt("问", [_evidence("P001:c0001", "内容。")])[1]["content"]
    assert "每句事实性表述末尾" in prompt
    assert "内联" in prompt
    assert "[vector:P002:c0045]" in prompt
    assert "直接包含该句的关键事实" in prompt
    assert "自行计数、加减或做数值换算" in prompt
    assert "共 4 个数据集" in prompt
    assert "每句只引用直接包含该句事实的 evidence id" in prompt
