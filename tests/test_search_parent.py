"""S19：子块命中 + 父块上下文（FIX-4）。

验收要点（`IMPLEMENTATION_PLAN.md` S20 / 设计 §8）：

1. ``Matched.child.content`` 不被父块替换；
2. 同父块多子块命中 → 上下文只渲染一份；
3. ``citations`` 仍指向 ``child.chunk_id``；
4. ``enabled: false`` 时结果字段与旧版一致（``parent=None``）；
5. ``top_k`` 不降额。
"""

from __future__ import annotations

import json

from src.config.settings import load_config
from src.generation.citation_validator import validate_citations
from src.generation.llm_cache import LLMResponseCache
from src.generation.prompt_builder import build_prompt
from src.pipeline.qa_pipeline import QAPipeline, build_runtime
from src.retrieval.parent import collect_contexts, expand_to_parents, parent_index
from src.schemas.answer import AnswerStatus
from src.schemas.chunk import Chunk
from src.schemas.retrieval import Matched, RetrievalResult


def _hash_settings():
    settings = load_config()
    settings.embedding.provider = "hash"
    settings.retrieval.rerank.enabled = False
    return settings


def _chunk(chunk_id: str, content: str, *, parent_id: str | None = None) -> Chunk:
    metadata = {"level": "child"}
    if parent_id:
        metadata["parent_id"] = parent_id
    return Chunk(
        chunk_id=chunk_id,
        paper_id=chunk_id.split(":")[0],
        content=content,
        section="实验",
        page=3,
        block_type="paragraph",
        metadata=metadata,
    )


def _child(chunk_id: str, content: str, *, parent_id: str | None = None) -> RetrievalResult:
    metadata = {"page": 3, "section": "实验"}
    if parent_id:
        metadata["parent_id"] = parent_id
    return RetrievalResult(
        result_id=f"vector:{chunk_id}",
        source_type="vector",
        content=content,
        score=0.5,
        paper_id=chunk_id.split(":")[0],
        chunk_id=chunk_id,
        evidence=content,
        metadata=metadata,
    )


def _parent(chunk_id: str, content: str, children: list[str]) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        paper_id=chunk_id.split(":")[0],
        content=content,
        section="实验",
        page=3,
        block_type="paragraph",
        metadata={"level": "parent", "child_ids": children},
    )


class _EchoLLM:
    name = "test-echo"

    def generate(self, messages, **kwargs):
        del kwargs
        user = next((item["content"] for item in reversed(messages) if item.get("role") == "user"), "")
        ids = __import__("re").findall(r"^\[(.+?)\] paper=", user, flags=__import__("re").MULTILINE)
        if not ids:
            return json.dumps(
                {"answer": "根据当前检索证据，无法确定。", "evidence_ids": [], "status": "insufficient_evidence"},
                ensure_ascii=False,
            )
        return json.dumps(
            {"answer": "根据检索证据：" + " ".join(ids[:3]), "evidence_ids": ids[:3], "status": "answered"},
            ensure_ascii=False,
        )


# --- 1. content 不被替换 -------------------------------------------------


def test_matched_keeps_child_content_and_parent_separate():
    child = _child("P001:c0001", "DPR 在 Natural Questions 上评测。", parent_id="P001:p0001")
    parent = _parent("P001:p0001", "DPR 提出双编码器检索器，实验在 NQ 与 TriviaQA 上进行。" * 10, ["P001:c0001"])
    matched = expand_to_parents([child], [parent])[0]
    assert matched.child.content == child.content
    assert matched.parent is not None and matched.parent.content == parent.content
    assert matched.content == child.content  # 代理属性也不返回父块
    assert matched.chunk_id == "P001:c0001"
    assert matched.score == child.score


def test_expand_dedups_context_for_same_parent():
    children = [
        _child("P001:c0001", "第一段。", parent_id="P001:p0001"),
        _child("P001:c0002", "第二段。", parent_id="P001:p0001"),
        _child("P001:c0003", "另一父块。", parent_id="P001:p0002"),
    ]
    parents = [
        _parent("P001:p0001", "父块一", ["P001:c0001", "P001:c0002"]),
        _parent("P001:p0002", "父块二", ["P001:c0003"]),
    ]
    matched = expand_to_parents(children, parents)
    assert len(matched) == 3  # 子块一条不丢
    assert matched[0].context_index == matched[1].context_index == 1
    assert matched[2].context_index == 2
    contexts = collect_contexts(matched)
    assert [number for number, _parent_chunk, _hits in contexts] == [1, 2]
    assert [hits for _number, _parent_chunk, hits in contexts] == [2, 1]


def test_expand_keeps_all_children_when_context_cap_reached():
    """超出 ``max_contexts`` 只丢上下文，不丢子块（否则等于静默降 top_k）。"""

    settings = load_config()
    settings.retrieval.parent_context.max_contexts = 2
    children = [
        _child(f"P001:c000{index}", f"第{index}段。", parent_id=f"P001:p000{index}")
        for index in range(1, 5)
    ]
    parents = [_parent(f"P001:p000{index}", f"父块{index}", [f"P001:c000{index}"]) for index in range(1, 5)]
    matched = expand_to_parents(children, parents, settings.retrieval.parent_context)
    assert [item.chunk_id for item in matched] == [f"P001:c000{index}" for index in range(1, 5)]
    assert [item.context_index for item in matched] == [1, 2, None, None]
    assert len(collect_contexts(matched)) == 2


def test_expand_without_parent_is_none_and_does_not_guess():
    matched = expand_to_parents(
        [_child("P001:c0001", "无父块。", parent_id="P001:p9999")],
        [_parent("P001:p0001", "别的父块", ["P001:c0001"])],
    )
    assert matched[0].parent is None
    assert matched[0].context_index is None


def test_expand_disabled_returns_plain_children():
    settings = load_config()
    settings.retrieval.parent_context.enabled = False
    child = _child("P001:c0001", "正文。", parent_id="P001:p0001")
    matched = expand_to_parents([child], [_parent("P001:p0001", "父块", ["P001:c0001"])], settings.retrieval.parent_context)
    assert matched[0].parent is None
    assert matched[0].child.content == child.content


def test_parent_index_accepts_list_and_mapping():
    parents = [_parent("P001:p0001", "父块", ["P001:c0001"])]
    assert set(parent_index(parents)) == {"P001:p0001"}
    assert set(parent_index(parent_index(parents))) == {"P001:p0001"}


# --- 2. 提示词两段渲染 / D-3 ---------------------------------------------


def test_prompt_without_parent_has_no_context_block():
    child = _child("P001:c0001", "DPR 在 NQ 上评测。")
    text = build_prompt("问", [child])[1]["content"]
    assert "CONTEXT" not in text
    assert "context=" not in text
    # 与「纯 RetrievalResult」调用逐字一致
    assert text == build_prompt("问", [Matched(child=child)])[1]["content"]


def test_prompt_renders_one_context_for_shared_parent():
    children = [
        _child("P001:c0001", "第一段证据。", parent_id="P001:p0001"),
        _child("P001:c0002", "第二段证据。", parent_id="P001:p0001"),
    ]
    parent = _parent("P001:p0001", "父块完整段落内容。", ["P001:c0001", "P001:c0002"])
    matched = expand_to_parents(children, [parent])
    text = build_prompt("问", matched)[1]["content"]
    assert "CONTEXT_COUNT: 1" in text
    assert "父块完整段落内容。" not in text  # 父块正文不再进入提示词
    assert "章节路径" in text
    assert text.index("第一段证据。") < text.index("CONTEXT C1 |")  # 证据段在前，上下文段在后
    assert "context=C1" in text
    # 父块不得有「像 evidence id」的外观：方括号编号只属于子块
    assert "[C1]" not in text


def test_prompt_never_renders_parent_body():
    parent = _parent("P001:p0001", "句一。" * 100, ["P001:c0001"])
    matched = expand_to_parents([_child("P001:c0001", "证据。", parent_id="P001:p0001")], [parent])
    text = build_prompt("问", matched, parent_max_chars=30)[1]["content"]
    assert "句一。" not in text
    body = text.split("CONTEXT C1 |")[1]
    assert "章节路径：" in body


# --- 3. citations 仍指向子块 ---------------------------------------------


def test_citations_point_to_child_chunk_id():
    child = _child("P001:c0001", "DPR 在 NQ 上评测。", parent_id="P001:p0001")
    parent = _parent("P001:p0001", "父块内容。", ["P001:c0001"])
    matched = expand_to_parents([child], [parent])
    from src.generation.answer_parser import parse_answer

    draft = parse_answer(
        json.dumps({"answer": "见 [vector:P001:c0001]。", "evidence_ids": ["vector:P001:c0001"], "status": "answered"}),
        question="问",
        mode="hybrid",
    )
    grounded = validate_citations(draft, matched).details["answer"]
    assert grounded["citations"][0]["chunk_id"] == "P001:c0001"
    assert grounded["citations"][0]["chunk_id"] != "P001:p0001"
    assert [item["result_id"] for item in grounded["retrieval_results"]] == ["vector:P001:c0001"]


# --- 4. 运行时：top_k 不降额、两种模式都带父块 ---------------------------


def test_runtime_retrieve_returns_matched_without_replacing_child():
    pipeline = build_runtime(settings=_hash_settings(), llm=_EchoLLM())
    matched = pipeline._retrieve("DPR 在 Natural Questions 上如何评测？", "hybrid", 5)
    assert matched and len(matched) <= 5
    for item in matched:
        assert isinstance(item, Matched)
        assert item.parent is None or item.child.content in item.parent.content
        assert item.parent is None or item.parent.chunk_id != item.chunk_id
    assert sum(1 for item in matched if item.parent is not None) >= 1


def test_runtime_hybrid_kg_also_carries_parent_context():
    pipeline = build_runtime(settings=_hash_settings(), llm=_EchoLLM())
    matched = pipeline._retrieve("HippoRAG 使用了什么检索方法？", "hybrid_kg", 5)
    assert matched
    assert any(item.parent is not None for item in matched)


def test_runtime_top_k_not_reduced():
    pipeline = build_runtime(settings=_hash_settings(), llm=_EchoLLM())
    matched = pipeline._retrieve("DPR 在 Natural Questions 上如何评测？", "hybrid", 5)
    assert len(matched) == 5


def test_runtime_answer_fields_unchanged_when_parent_disabled():
    settings = _hash_settings()
    settings.retrieval.parent_context.enabled = False
    pipeline = build_runtime(settings=settings, llm=_EchoLLM())
    answer = pipeline.answer_question("DPR 用了什么数据集？", mode="hybrid", top_k=3)
    assert answer.status in {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT}
    assert all("chunk_id" in citation for citation in answer.citations)
    assert all(citation["chunk_id"] and ":c" in citation["chunk_id"] for citation in answer.citations)
    assert all("result_id" in item and "parent" not in item for item in answer.retrieval_results)


def test_runtime_answer_with_parent_still_cites_child():
    pipeline = build_runtime(settings=_hash_settings(), llm=_EchoLLM())
    answer = pipeline.answer_question("DPR 在 Natural Questions 上如何评测？", mode="hybrid", top_k=3)
    assert answer.status in {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT}
    assert all(":c" in citation["chunk_id"] for citation in answer.citations)
    # retrieval_results 仍是子块结构，字段与旧版一致（没有嵌套 child/parent）
    assert all("result_id" in item for item in answer.retrieval_results)


def test_disabled_parent_context_is_field_identical_to_legacy_pipeline(tmp_path):
    """S20 第 4 条：``enabled:false`` 与「没有父块表」两种组装必须逐字段一致。"""

    settings = _hash_settings()
    settings.retrieval.parent_context.enabled = False
    # 两边都用关闭的缓存：比较的是「有没有父块表」，不该被一次命中与否影响
    cold = LLMResponseCache(tmp_path / "cold.json", enabled=False)
    legacy = build_runtime(settings=settings, llm=_EchoLLM(), cache=cold)
    legacy.parents = {}

    question = "DPR 在 Natural Questions 上如何评测？"
    first = build_runtime(settings=settings, llm=_EchoLLM(), cache=cold).answer_question(
        question, mode="hybrid", top_k=3
    )
    second = legacy.answer_question(question, mode="hybrid", top_k=3)
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
