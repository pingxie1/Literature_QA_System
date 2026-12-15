"""S29：同句多引里「仅主题相关、未直接支撑」的引用被移除，但不误伤跨块综合。"""

from __future__ import annotations

import json

from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.schemas.answer import AnswerStatus
from src.schemas.retrieval import RetrievalResult

_C0015 = (
    "We combine these components in a probabilistic model trained end-to-end (Fig. 1). "
    "The retriever (Dense Passage Retriever [26], henceforth DPR) provides latent documents "
    "conditioned on the input, and the seq2seq model (BART [32]) then conditions on these "
    "latent documents together with the input to generate the output."
)
_C0021 = (
    "We explore RAG models, which use the input sequence x to retrieve text documents z and "
    "use them as additional context when generating the target sequence y. As shown in "
    "Figure 1, our models leverage two components: (i) a retriever with parameters that "
    "returns (top-K truncated) distributions over text passages given a query x and "
    "(ii) a generator that generates a current token based on a context of the previous "
    "tokens, the original input x and a retrieved passage z."
)
_C0032 = (
    "The generator component could be modelled using any encoder-decoder. We use BART-large "
    "[32], a pre-trained seq2seq transformer. To combine the input x with the retrieved "
    "content z when generating from BART, we simply concatenate them."
)

#: S28 真实 Q1 回答（来自 storage/cache/s28_e2e_pilot_responses.json，离线回归）。
_REAL_Q1_ANSWER = (
    "RAG 使用 Dense Passage Retriever (DPR) 作为检索器，使用 BART 作为生成器 "
    "[vector:P002:c0015][vector:P002:c0021]。"
    "检索器返回 top-K 截断分布 [vector:P002:c0021]，"
    "生成器基于上下文生成当前 token [vector:P002:c0021]。"
)


def _evidence(chunk_id: str, content: str) -> RetrievalResult:
    return RetrievalResult(
        result_id=f"vector:{chunk_id}",
        source_type="vector",
        content=content,
        score=0.9,
        paper_id="P002",
        chunk_id=chunk_id,
        evidence=content,
        metadata={},
    )


def _validate(answer: str, ids: list[str], evidence: list[RetrievalResult], question: str = "RAG 使用什么检索器和生成器？"):
    draft = parse_answer(
        json.dumps({"answer": answer, "evidence_ids": ids, "status": "answered"}, ensure_ascii=False),
        question=question,
        mode="hybrid",
    )
    return validate_citations(draft, evidence)


def _evidence_set() -> tuple[list[RetrievalResult], list[str]]:
    evidence = [
        _evidence("P002:c0015", _C0015),
        _evidence("P002:c0021", _C0021),
        _evidence("P002:c0032", _C0032),
    ]
    return evidence, [item.result_id for item in evidence]


def test_real_q1_overcitation_is_pruned_from_first_sentence_without_deleting_it():
    evidence, ids = _evidence_set()
    checked = _validate(_REAL_Q1_ANSWER, ids[:2], evidence[:2])
    grounded = checked.details["answer"]

    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "Dense Passage Retriever" in grounded["answer"]
    assert "BART" in grounded["answer"]
    first_sentence = grounded["answer"].split("。")[0]
    assert "vector:P002:c0015" in first_sentence
    assert "vector:P002:c0021" not in first_sentence
    # 后面两句仍然由 c0021 支撑，不能被连坐删掉
    assert "top-K" in grounded["answer"]
    assert "token" in grounded["answer"]
    assert any(
        "移除仅主题相关" in warning and "vector:P002:c0021" in warning
        for warning in checked.warnings
    )


def test_cross_chunk_synthesis_is_not_pruned():
    evidence, ids = _evidence_set()
    checked = _validate(
        "RAG 使用 DPR 检索器 [vector:P002:c0015] 与 BART 生成器 [vector:P002:c0032]。",
        ids[:3],
        evidence,
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "[vector:P002:c0015]" in grounded["answer"]
    assert "[vector:P002:c0032]" in grounded["answer"]
    assert not any("移除仅主题相关" in warning for warning in checked.warnings)


def test_paraphrase_without_proper_noun_anchors_is_not_pruned():
    evidence, ids = _evidence_set()
    checked = _validate(
        "该模型先检索相关段落，再交给生成器拼接上下文 [vector:P002:c0021][vector:P002:c0032]。",
        ids[:3],
        evidence,
        question="该方法如何工作？",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "[vector:P002:c0021]" in grounded["answer"]
    assert "[vector:P002:c0032]" in grounded["answer"]
    assert not any("移除仅主题相关" in warning for warning in checked.warnings)


def test_single_citation_sentence_is_never_pruned():
    evidence, ids = _evidence_set()
    checked = _validate(
        "该组件内部细节见证据 [vector:P002:c0021]。",
        ids[:2],
        evidence[:2],
        question="问",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "[vector:P002:c0021]" in grounded["answer"]
    assert not any("移除仅主题相关" in warning for warning in checked.warnings)


def test_multiple_ids_in_one_bracket_keep_only_direct_id():
    evidence, ids = _evidence_set()
    checked = _validate(
        "RAG 使用 DPR 与 BART [vector:P002:c0015, vector:P002:c0021]。",
        ids[:2],
        evidence[:2],
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "[vector:P002:c0015]" in grounded["answer"]
    assert "c0021]" not in grounded["answer"]


def test_legacy_answer_without_inline_citations_keeps_global_union_behavior():
    evidence, ids = _evidence_set()
    checked = _validate(
        "检索器基于 DPR，生成器使用 BART。",
        ids[:2],
        evidence[:2],
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "DPR" in grounded["answer"]
    assert not any("移除仅主题相关" in warning for warning in checked.warnings)
