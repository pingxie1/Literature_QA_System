"""阶段 G：G2 答案边界（等价日期归一口径与指标定义不足拒答）离线测试。"""

from __future__ import annotations

import json

import pytest

from src.evaluation.answer_diagnostic import _validation_summary
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import (
    METRIC_DEFINITION_MISSING_WARNING,
    validate_citations,
)
from src.schemas.answer import AnswerStatus
from src.schemas.retrieval import RetrievalResult

_REFUSAL = "根据当前检索证据，无法确定。"

_DATASETS_QUESTION = (
    "该论文中 English Wikipedia dump (2018-12) 在数据或语料方面起什么作用？"
)
_DATASETS_ANSWER = (
    "该论文使用 2018 年 12 月的 Wikipedia dump 作为所有实验的非参数化知识源，"
    "将其分割成 100 字的块，总共 21M 文档，并构建 MIPS 索引 [vector:P002:c0041]。"
    "它是主要结果的索引，用于与 2016 年的 dump 进行比较，以展示知识更新 "
    "[vector:P002:c0085][vector:P002:c0086]。"
)
_C0041 = (
    "We experiment with RAG in a wide range of knowledge-intensive tasks. For all "
    "experiments, we use a single Wikipedia dump for our non-parametric knowledge "
    "source. Following Lee et al. $[31]$ and Karpukhin et al. $[26]$, we use the "
    "December 2018 dump. Each Wikipedia article is split into disjoint 100-word "
    "chunks, to make a total of 21M documents. We use the document encoder to "
    "compute an embedding for each document, and build a single MIPS index using "
    "FAISS $[23]$ with a Hierarchical Navigable Small World approximation for fast "
    "retrieval $[37]$."
)
_C0085 = (
    "Index hot-swapping An advantage of non-parametric memory models like RAG is "
    "that knowledge can be easily updated at test time. Parametric-only models "
    "like T5 or BART need further training to update their behavior as the world "
    "changes. To demonstrate, we build an index using the DrQA $[5]$ Wikipedia "
    "dump from December 2016 and compare outputs from RAG using this index to the "
    "newer index from our main results (December 2018)."
)
_C0086 = (
    "To demonstrate, we build an index using the DrQA $[5]$ Wikipedia dump from "
    "December 2016 and compare outputs from RAG using this index to the newer "
    "index from our main results (December 2018). We prepare a list of 82 world "
    "leaders who had changed between these dates and use a template "
    "\u201cWho is {position}?\u201d (e.g. \u201cWho is the President of Peru?\u201d) "
    "to query our NQ RAG model with each index. RAG answers 70% correctly using "
    "the 2016 index for 2016 world leaders and 68% using the 2018 index for 2018 "
    "world leaders."
)

_METRICS_QUESTION = "该论文中 Exact Match (EM) 评价指标的定义是什么？"
_METRICS_ANSWER = (
    "The provided evidence mentions reporting Exact Match (EM) scores but does "
    "not define the metric [vector:P002:c0045]."
)
_C0045 = (
    " We consider four popular open-domain QA datasets: Natural Questions (NQ) "
    "$[29]$, TriviaQA (TQA) $[24]$. WebQuestions (WQ) $[3]$ and CuratedTrec (CT) "
    "$[2]$. As CT and WQ are small, we follow DPR $[26]$ by initializing CT and WQ "
    "models with our NQ RAG model. We use the same train/dev/test splits as prior "
    "work $[31, 26]$ and report Exact Match (EM) scores. For TQA, to compare with "
    "T5 $[52]$, we also evaluate on the TQA Wiki test set."
)


def _evidence(chunk_id: str, content: str) -> RetrievalResult:
    return RetrievalResult(
        result_id=f"vector:{chunk_id}",
        source_type="vector",
        content=content,
        score=0.9,
        paper_id=chunk_id.split(":")[0],
        chunk_id=chunk_id,
        evidence=content,
        metadata={},
    )


def _validate(
    answer: str,
    ids: list[str],
    evidence: list[RetrievalResult],
    *,
    question: str = "问",
):
    draft = parse_answer(
        json.dumps(
            {"answer": answer, "evidence_ids": ids, "status": "answered"},
            ensure_ascii=False,
        ),
        question=question,
        mode="hybrid",
    )
    return validate_citations(draft, evidence)


def test_datasets_chinese_english_date_equivalence_keeps_first_sentence_and_c0041():
    evidence = [
        _evidence("P002:c0041", _C0041),
        _evidence("P002:c0085", _C0085),
        _evidence("P002:c0086", _C0086),
    ]
    checked = _validate(
        _DATASETS_ANSWER,
        ["vector:P002:c0041", "vector:P002:c0085", "vector:P002:c0086"],
        evidence,
        question=_DATASETS_QUESTION,
    )
    grounded = checked.details["answer"]
    assert checked.ok is True
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["answer"] == _DATASETS_ANSWER
    assert "2018 年 12 月" in grounded["answer"]
    assert grounded["answer"].startswith("该论文使用 2018 年 12 月")
    assert grounded["evidence_ids"] == [
        "vector:P002:c0041",
        "vector:P002:c0085",
        "vector:P002:c0086",
    ]
    assert [item["chunk_id"] for item in grounded["citations"]] == [
        "P002:c0041",
        "P002:c0085",
        "P002:c0086",
    ]
    assert [item["citation_index"] for item in grounded["citations"]] == [1, 2, 3]
    assert checked.warnings == []
    assert not any("删除未在所引证据中出现的数字/指标" in w for w in checked.warnings)


@pytest.mark.parametrize(
    ("sentence_date", "evidence_date"),
    [
        ("2018 年 12 月", "December 2018"),
        ("2018 年 12 月", "Dec. 2018"),
        ("2018 年 12 月 20 日", "December 20, 2018"),
        ("2018 年 12 月 20 日", "20 December 2018"),
        ("2018-12", "December 2018"),
        ("2018 年", "The December 2018 dump."),
        ("2020 年 1 月", "January 2020"),
        ("2018 年 12 月", "2018-12-20"),
    ],
)
def test_equivalent_date_expressions_are_supported(sentence_date, evidence_date):
    content = f"The corpus comes from {evidence_date}, as described in the paper."
    evidence = [_evidence("P001:c0001", content)]
    answer = f"该语料来自 {sentence_date} 的论文版本 [vector:P001:c0001]。"
    checked = _validate(
        answer,
        ["vector:P001:c0001"],
        evidence,
        question="该论文的数据来自哪里？",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["answer"] == answer
    assert grounded["evidence_ids"] == ["vector:P001:c0001"]
    assert not any("删除未在所引证据中出现的数字/指标" in w for w in checked.warnings)


@pytest.mark.parametrize(
    ("sentence_date", "evidence_date"),
    [
        ("2019 年 12 月", "December 2018"),
        ("2018 年 11 月", "December 2018"),
        ("2018 年 12 月 20 日", "December 2018"),
        ("2018 年 12 月", "The 2018 report mentions no month here."),
    ],
)
def test_mismatched_or_incomplete_date_expressions_are_still_rejected(
    sentence_date, evidence_date
):
    content = f"The corpus comes from {evidence_date}, as described in the paper."
    evidence = [_evidence("P001:c0001", content)]
    answer = f"该语料来自 {sentence_date} 的论文版本 [vector:P001:c0001]。"
    checked = _validate(
        answer,
        ["vector:P001:c0001"],
        evidence,
        question="该论文的数据来自哪里？",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert grounded["answer"] == _REFUSAL
    assert grounded["citations"] == []
    assert grounded["evidence_ids"] == []
    assert any("删除未在所引证据中出现的数字/指标" in w for w in checked.warnings)
    assert any("已删除无证据支撑的句子" in w for w in checked.warnings)


def test_ordinary_unsupported_numbers_are_still_rejected_even_with_valid_date():
    content = "The corpus comes from December 2018 dump."
    evidence = [_evidence("P001:c0001", content)]
    answer = (
        "该论文使用 12 个数据集，语料来自 2018 年 12 月 "
        "[vector:P001:c0001]。"
    )
    checked = _validate(
        answer,
        ["vector:P001:c0001"],
        evidence,
        question="该论文使用了多少数据集？",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert grounded["citations"] == []
    assert grounded["evidence_ids"] == []
    assert any(
        "删除未在所引证据中出现的数字/指标" in w and "12" in w
        for w in checked.warnings
    )

    percent_answer = "该语料在 2018 年 12 月上达到了 12% 的准确率 [vector:P001:c0001]。"
    checked_percent = _validate(
        percent_answer,
        ["vector:P001:c0001"],
        evidence,
        question="准确率是多少？",
    )
    assert checked_percent.details["answer"]["status"] == AnswerStatus.INSUFFICIENT
    assert any(
        "删除未在所引证据中出现的数字/指标" in w and "12%" in w
        for w in checked_percent.warnings
    )


def test_metrics_definition_question_downgraded_when_evidence_lacks_definition():
    evidence = [_evidence("P002:c0045", _C0045)]
    checked = _validate(
        _METRICS_ANSWER,
        ["vector:P002:c0045"],
        evidence,
        question=_METRICS_QUESTION,
    )
    grounded = checked.details["answer"]
    assert checked.ok is True
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert grounded["answer"] == _REFUSAL
    assert grounded["citations"] == []
    assert grounded["evidence_ids"] == []
    assert any(METRIC_DEFINITION_MISSING_WARNING in w for w in checked.warnings)


@pytest.mark.parametrize(
    "evidence_content",
    [
        (
            "We report Exact Match (EM), which is defined as the percentage of "
            "predictions that exactly match any reference answer."
        ),
        (
            "Exact Match (EM) measures the fraction of questions whose predicted "
            "answer matches a gold answer."
        ),
        (
            "We compute Exact Match (EM) as the proportion of correctly matched "
            "answers over the evaluation set."
        ),
    ],
)
def test_metrics_definition_question_stays_answered_when_evidence_defines_metric(
    evidence_content,
):
    evidence = [_evidence("P001:c0001", evidence_content)]
    answer = (
        "Exact Match (EM) is defined as the fraction of predictions that match "
        "the reference answer [vector:P001:c0001]."
    )
    checked = _validate(
        answer,
        ["vector:P001:c0001"],
        evidence,
        question="该论文中 Exact Match (EM) 评价指标的定义是什么？",
    )
    grounded = checked.details["answer"]
    assert checked.ok is True
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["answer"] == answer
    assert grounded["evidence_ids"] == ["vector:P001:c0001"]
    assert not any(METRIC_DEFINITION_MISSING_WARNING in w for w in checked.warnings)


@pytest.mark.parametrize(
    "question",
    [
        "RAG 在开放域问答和 FEVER 上分别使用什么评价指标？",
        "RAG 在 Jeopardy 问题生成任务上使用什么评价指标？",
        "What evaluation metrics are used for this task?",
    ],
)
def test_non_definition_metric_questions_are_not_downgraded(question):
    evidence = [_evidence("P001:c0001", "We report Exact Match (EM) scores.")]
    answer = "该任务使用 Exact Match 作为评价指标 [vector:P001:c0001]。"
    checked = _validate(
        answer, ["vector:P001:c0001"], evidence, question=question
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["answer"] == answer
    assert not any(METRIC_DEFINITION_MISSING_WARNING in w for w in checked.warnings)


def test_non_metric_definition_question_is_not_downgraded():
    evidence = [_evidence("P001:c0001", "We report Exact Match (EM) scores.")]
    answer = "该论文提出了 RAG [vector:P001:c0001]。"
    checked = _validate(
        answer,
        ["vector:P001:c0001"],
        evidence,
        question="该论文中 RAG 的定义是什么？",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["answer"] == answer


def test_answer_diagnostic_counts_metric_definition_warning_and_downgrade():
    notice = (
        "语料来源：19 篇已复核文献（PASS_WITH_REVIEW）。；"
        f"{METRIC_DEFINITION_MISSING_WARNING}（指标: exact match、em）"
    )
    summary = _validation_summary(
        {"notice": notice},
        status="insufficient_evidence",
        answer_text=_REFUSAL,
        valid_result_ids=set(),
    )
    assert summary["has_warning"] is True
    assert summary["warning_counts"]["metric_definition_missing"] == 1
    assert summary["downgraded_to_refusal"] is True
