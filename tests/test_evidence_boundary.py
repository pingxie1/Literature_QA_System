"""S21-B：Evidence / Context 的边界必须在提示词和校验两层同时成立。

只靠提示词里一句「父块不是证据」不够：模型完全可能把 ``C1`` 当 id 输出。
所以这里同时验提示词分区、父块不可引用、截断留痕和来源元数据。
"""

from __future__ import annotations

import json

from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.prompt_builder import build_prompt
from src.retrieval.parent import expand_to_parents
from src.schemas.answer import AnswerStatus
from src.schemas.chunk import Chunk
from src.schemas.retrieval import RetrievalResult

CHILD_TEXT = "本文在 Natural Questions 与 TriviaQA 上评测。"
PARENT_TEXT = "除此之外，本章前半段还交代了数据集的构造流程与标注规范，这些内容没有出现在命中的子块里。"


def _matched(*, parent_text: str | None = PARENT_TEXT):
    child = RetrievalResult(
        result_id="vector:P001:c0087",
        source_type="vector",
        content=CHILD_TEXT,
        score=0.9,
        paper_id="P001",
        chunk_id="P001:c0087",
        evidence=CHILD_TEXT,
        metadata={"page": 7, "section": "5 Experiments", "parent_id": "P001:p0031"},
    )
    if parent_text is None:
        return expand_to_parents([child], [])
    parent = Chunk(
        chunk_id="P001:p0031",
        paper_id="P001",
        content=parent_text,
        section="5 Experiments",
        page=7,
        block_type="paragraph",
        metadata={"level": "parent", "child_ids": ["P001:c0087"]},
    )
    return expand_to_parents([child], [parent])


def _user_prompt(items) -> str:
    return build_prompt("DPR 在哪些数据集上评测？", items)[1]["content"]


def test_evidence_and_context_are_separated_sections():
    text = _user_prompt(_matched())
    head, _, tail = text.partition("CONTEXT_COUNT:")
    assert "EVIDENCE（唯一可引用区域）" in head
    assert CHILD_TEXT in head
    # 父块独有的信息不能出现在证据区
    assert PARENT_TEXT not in head
    assert "CONTEXT（不可引用区域）" in tail
    assert PARENT_TEXT not in text
    assert "章节路径" in tail
    assert "不得从 CONTEXT 路径推断" in tail


def test_parent_only_facts_never_enter_prompt():
    """邻块正文不再进提示词（S22 数字跨块泄漏的修法）。"""

    parent_only = "92% 的准确率"
    items = _matched(parent_text=f"本章还报告了 {parent_only} 这一结果。" + PARENT_TEXT)
    text = _user_prompt(items)
    assert parent_only not in text
    assert PARENT_TEXT not in text


def test_context_has_no_citable_bracket_id():
    text = _user_prompt(_matched())
    assert "CONTEXT C1 |" in text
    assert "[C1]" not in text


def test_context_keeps_source_metadata():
    text = _user_prompt(_matched())
    assert "parent=P001:p0031" in text
    assert "paper=P001" in text
    assert "section=5 Experiments" in text
    assert "context=C1" in text  # 子块头指向它所属的上下文，但编号仍是子块 id


def test_parent_id_is_not_a_valid_evidence_id():
    items = _matched()
    draft = parse_answer(
        json.dumps(
            {
                "answer": "见 C1 与 [C1]。",
                "evidence_ids": ["C1", "vector:P999:c0001"],
                "status": "answered",
            },
            ensure_ascii=False,
        ),
        question="问",
        mode="hybrid",
    )
    checked = validate_citations(draft, items)
    grounded = checked.details["answer"]
    assert grounded["citations"] == []
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert any("C1" in warning for warning in checked.warnings)


def test_child_id_still_valid_when_context_present():
    items = _matched()
    draft = parse_answer(
        json.dumps(
            {"answer": "见 [vector:P001:c0087]。", "evidence_ids": ["vector:P001:c0087"], "status": "answered"},
            ensure_ascii=False,
        ),
        question="问",
        mode="hybrid",
    )
    grounded = validate_citations(draft, items).details["answer"]
    assert grounded["citations"][0]["chunk_id"] == "P001:c0087"
    assert grounded["citations"][0]["paper_id"] == "P001"


def test_parent_body_is_absent_and_not_truncated():
    items = _matched(parent_text="句一。" * 200)
    text = build_prompt("问", items, parent_max_chars=50)[1]["content"]
    assert "句一。" not in text
    assert "parent_max_chars" not in text


def test_no_context_section_without_parent():
    text = _user_prompt(_matched(parent_text=None))
    assert "CONTEXT" not in text
    assert "CONTEXT_COUNT" not in text
