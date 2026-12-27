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


@pytest.mark.parametrize("marker", ["1.", "2)", "（1）", "(1)", "1、", "  4."])
def test_numbered_points_keep_supported_text(marker):
    block = _evidence("P001:c0001", "DPR uses NQ.")
    text = f"{marker} DPR 使用 NQ [vector:P001:c0001]。"
    checked = _validate(text, [block.result_id], [block])
    assert checked.details["answer"]["answer"] == text.strip()
    assert checked.details["dropped_sentences"] == 0


@pytest.mark.parametrize("claim", ["11.8% 准确率", "共 4 个", "top-1", "2018 年", "提升 2 倍"])
def test_numbered_points_still_reject_invented_numbers(claim):
    block = _evidence("P001:c0001", "DPR uses NQ.")
    checked = _validate(f"1. DPR [vector:P001:c0001]。\n2) {claim} [vector:P001:c0001]。",
                        [block.result_id], [block])
    assert checked.details["dropped_sentences"] == 1
    assert checked.details["answer"]["answer"] == "1. DPR [vector:P001:c0001]。"


@pytest.mark.parametrize("block,accepted", [
    ("Hit@1", True), ("Hits@1", True), ("Hit@k with k = 1", True),
    ("Hit@k", False), ("Hit@10", False), ("Hit@k with k=10", False),
    ("Hit@k with k=1.5", False), ("Hit@k with k=5", False), ("k = 1", False),
])
def test_metric_parameter_is_exact_and_block_local(block, accepted):
    evidence = [_evidence("P012:c0001", block), _evidence("P012:c0002", "k = 1")]
    checked = _validate("使用 Hit@1 [vector:P012:c0001][vector:P012:c0002]。",
                        [e.result_id for e in evidence], evidence)
    assert (checked.details["answer"]["status"] == AnswerStatus.ANSWERED) == accepted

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


@pytest.mark.parametrize("name,statement", [
    ("GPT-4", "P002 没有使用 GPT-4，其生成器是 BART-large（400M）"),
    ("GPT-4", "P002 未使用 GPT-4 作为生成器"),
    ("GPT-4", "生成器是 BART-large（400M 参数），而非 GPT-4"),
    ("GPT-4", "证据中未出现任何关于使用 GPT-4 的内容"),
    ("GPT-4", "文献中未提及 P002 使用 GPT-4，因此可以确定其生成器不是 GPT-4"),
    ("GPT-4", "没有证据表明 P002 采用了 GPT-4"),
    ("GPT-4", "证据中没有任何关于 GPT-4 作为生成器的记载"),
    ("GPT-4", "无法确定 P002 是否使用 GPT-4 作为生成器，但证据中没有任何关于 GPT-4 的内容"),
    ("GPT-4", "证据未提及 GPT-4，因此无法支持 P002 使用 GPT-4 作为生成器的说法"),
    ("GPT-4", "No evidence that P002 used GPT-4"),
    ("GPT-4", "证据中没有提到 GPT-4"),
    ("GPT-4", "证据中未提及使用 GPT-4 作为生成器，因此无法支持该说法"),
    ("GPT-4", "并非 GPT-4"), ("GPT-4", "不是 “GPT-4”"),
    ("GPT-4", "并未采用 GPT-4"), ("GPT-4", "不包含 GPT-4"),
    ("LLaMA-3", "未采用 LLaMA-3"), ("BLEU-4", "未评测 BLEU-4"),
    ("Top-100", "未在 Top-100 上评测"),
    ("GPT-4", "P002 does not use GPT-4"), ("GPT-4", "P002 did not use GPT-4"),
    ("GPT-4", "GPT-4 was not used"), ("GPT-4", "No evidence of GPT-4"),
    ("GPT-4", "BART-large instead of GPT-4"), ("GPT-4", "BART-large rather than GPT-4"),
])
def test_negated_question_name_keeps_original_text(name, statement):
    block = _evidence("P002:c0032", "The generator is BART-large (400M parameters).")
    text = f"{statement} [{block.result_id}]。"
    checked = _validate(text, [block.result_id], [block], question=f"P002 是否使用了 {name} 作为生成器？")
    assert checked.details["answer"]["answer"] == text
    assert checked.details["dropped_sentences"] == 0


@pytest.mark.parametrize("question,statement", [
    ("GPT-4", "P002 使用了 GPT-4"),
    ("GPT-4", "P002 没有使用 GPT-5"),
    ("GPT-4", "P002 没有使用 GPT-4，准确率提升了 88.8%"),
    ("GPT-4", "P002 没有使用 GPT-4，得分为 99.9%"),
    ("GPT-4 和 2025", "P002 在 2025 年没有使用 GPT-4"),
    ("GPT-40", "没有使用 GPT-4"), ("GPT-4.1", "没有使用 GPT-4"),
    ("GPT-4", "没有使用 GPT-40"), ("GPT-4", "没有使用 gpt-4"),
    ("GPT-4", "没有使用 BART，而是使用了 GPT-4"),
    ("GPT-4", "使用 GPT-4 而不是 BART"),
    ("GPT-4", "无法确定原因，但 P002 使用 GPT-4"),
    ("GPT-4", "不是 GPT-4 而是 GPT-5"),
    ("GPT-4", "并非没有使用 GPT-4"),
    ("GPT-4", "未采用 GPT-4，后来使用了 GPT-4"),
    ("BLEU-4", "采用了 BLEU-4"), ("", "没有使用 GPT-4"),
])
def test_negation_does_not_exempt_new_claims(question, statement):
    block = _evidence("P002:c0032", "The generator is BART-large (400M parameters).")
    checked = _validate(f"{statement} [{block.result_id}]。", [block.result_id], [block], question=question)
    assert checked.details["answer"]["status"] == AnswerStatus.INSUFFICIENT
    assert checked.details["dropped_sentences"] == 1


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


# --- V4.1：K1 历史引用校验误拒回放（P012 Hit@1 定义 & P006 英文句末年份） ---


@pytest.mark.parametrize("sentence,accepted", [
    ("按 k∈{20,100} 评测", True), ("按 k∈{20,101} 评测", False),
    ("样本数为 20,100", False), ("见 4.2 节 Datasets", True),
    ("见 4.2 Datasets 节", True), ("见 4.2 Methods 节", False),
    ("见 4.3 节", False), ("得分为 4.2", False),
])
def test_only_exact_sets_and_section_locators_are_exempt(sentence, accepted):
    block = _evidence("P001:c0068", r"top-k accuracy $(k \in \{20, 100\})$.")
    block.metadata["section"] = "4.2 Datasets"
    checked = _validate(sentence + " [vector:P001:c0068]。", [block.result_id], [block])
    assert (checked.details["answer"]["status"] == AnswerStatus.ANSWERED) == accepted


def test_p012_hit_at_1_definition_via_parameterized_hit_at_k_is_accepted():
    p012_c0076 = (
        "• Hit@k assesses whether the correct item is among the top-k results from "
        "the model. We used k = 1 and k = 5 for evaluation. At k = 1, it evaluates "
        "the accuracy of the top recommendation; at k = 5, it examines the model's "
        "precision in a wider recommendation set."
    )
    evidence = [_evidence("P012:c0076", p012_c0076)]
    answer = (
        "Hit@k 评估模型是否在 top-k 结果中找到正确项 [vector:P012:c0076]。"
        "在 k=1 时，它评估 top 推荐的准确性 [vector:P012:c0076]。"
    )
    checked = _validate(
        answer,
        ["vector:P012:c0076"],
        evidence,
        question="该论文中 Hit@1 评价指标的定义是什么？",
    )
    grounded = checked.details["answer"]
    assert checked.ok is True
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["evidence_ids"] == ["vector:P012:c0076"]
    assert not any(METRIC_DEFINITION_MISSING_WARNING in w for w in checked.warnings)


def test_hit_at_1_mention_without_definition_is_still_rejected():
    evidence = [_evidence("P016:c0068", "We evaluate models on MetaQA using Hit@k and report Hit@1 scores.")]
    answer = "该论文使用 Hit@1 评估模型在 MetaQA 上的表现 [vector:P016:c0068]。"
    checked = _validate(
        answer,
        ["vector:P016:c0068"],
        evidence,
        question="该论文中 Hit@1 评价指标的定义是什么？",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert any(METRIC_DEFINITION_MISSING_WARNING in w for w in checked.warnings)


def test_p006_english_sentence_ending_year_and_comma_year_are_accepted():
    g_kiros = RetrievalResult(
        result_id="graph:P006_R029",
        source_type="graph",
        content="Kiros, R., Zhu, Y., et al. Skip-thought vectors. NeurIPS, 2015.",
        score=0.9,
        paper_id="P006",
        chunk_id=None,
        evidence="Kiros, R., Zhu, Y., et al. Skip-thought vectors. NeurIPS, 2015.",
        metadata={"source_id": "P006_PAPER", "target_id": "P006_CITED029", "relation_type": "CITES"},
    )
    g_peters18 = RetrievalResult(
        result_id="graph:P006_R036",
        source_type="graph",
        content="Peters, M. E., Neumann, M., et al. Deep contextualized word representations. NAACL, 2018.",
        score=0.9,
        paper_id="P006",
        chunk_id=None,
        evidence="Peters, M. E., Neumann, M., et al. Deep contextualized word representations. NAACL, 2018.",
        metadata={"source_id": "P006_PAPER", "target_id": "P006_CITED036", "relation_type": "CITES"},
    )
    g_peters19 = RetrievalResult(
        result_id="graph:P006_R037",
        source_type="graph",
        content="Peters, M. E., Neumann, M., et al. Knowledge enhanced contextual word representations. EMNLP, 2019.",
        score=0.9,
        paper_id="P006",
        chunk_id=None,
        evidence="Peters, M. E., Neumann, M., et al. Knowledge enhanced contextual word representations. EMNLP, 2019.",
        metadata={"source_id": "P006_PAPER", "target_id": "P006_CITED037", "relation_type": "CITES"},
    )
    answer = (
        "此外，这篇论文还引用了 Skip-thought vectors (Kiros et al., 2015) [graph:P006_R029]、"
        "Deep contextualized word representations (Peters et al., 2018) [graph:P006_R036] 和 "
        "Knowledge enhanced contextual word representations (Peters et al., 2019) [graph:P006_R037]。"
    )
    checked = _validate(
        answer,
        ["graph:P006_R029", "graph:P006_R036", "graph:P006_R037"],
        [g_kiros, g_peters18, g_peters19],
        question="这篇论文引用了哪些工作？",
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["evidence_ids"] == ["graph:P006_R029", "graph:P006_R036", "graph:P006_R037"]
    assert not any("删除未在所引证据中出现的数字/指标" in w for w in checked.warnings)


def test_fabricated_numbers_and_decimal_slices_remain_blocked():
    evidence = [_evidence("P001:c0001", "The score is 1.5 on 1,000 samples in NAACL, 2018.")]
    for bad_answer in (
        "该实验发表于 2019 年 [vector:P001:c0001]。",
        "该模型得分为 1 分 [vector:P001:c0001]。",
        "该模型得分为 5 分 [vector:P001:c0001]。",
        "该实验包含 000 条样本 [vector:P001:c0001]。",
    ):
        checked = _validate(bad_answer, ["vector:P001:c0001"], evidence, question="实验结果是什么？")
        assert checked.details["answer"]["status"] == AnswerStatus.INSUFFICIENT
        assert any("删除未在所引证据中出现的数字/指标" in w for w in checked.warnings)


@pytest.mark.parametrize(
    "evidence_text,sentence,accepted",
    [
        ("OpenScholar retrieves passages from 45M open-access papers.", "系统从 4500 万篇开放获取论文中检索段落", True),
        ("OpenScholar retrieves passages from 45 million open-access papers.", "系统从 4,500 万篇论文中检索", True),
        ("The corpus contains 45,000,000 papers.", "语料包含 4500 万篇论文", True),
        ("The dataset has 100,000+ questions.", "该数据集包含 10 万道题", True),
        ("We train a 1.5 billion parameter model.", "作者训练了 15 亿参数模型", True),
        ("OpenScholar retrieves passages from 45M open-access papers.", "系统从 4600 万篇开放获取论文中检索段落", False),
        ("OpenScholar retrieves passages from 45M open-access papers.", "系统从 4500 篇论文中检索", False),
        ("We evaluate on 45 papers.", "系统从 4500 万篇论文中检索", False),
    ],
)
def test_exact_chinese_english_magnitude_equivalence(evidence_text, sentence, accepted):
    block = _evidence("P020:c0006", evidence_text)
    checked = _validate(sentence + " [vector:P020:c0006]。", [block.result_id], [block])
    assert (checked.details["answer"]["status"] == AnswerStatus.ANSWERED) == accepted


@pytest.mark.parametrize(
    "evidence_text,sentence,accepted",
    [
        ("OpenBookQA is a 4-way multiple choice QA task with 5,957 questions.", "这是 4 选 1（4-way）多项选择问答，含 5,957 道题", True),
        ("We evaluate on four-way multiple choice questions.", "这是一个 4选1 问答任务", True),
        ("CommonsenseQA has 5 choices per question.", "该任务为 5 选 1 选择题", True),
        ("OpenBookQA is a 4-way multiple choice QA task.", "这是 5 选 1 多项选择问答", False),
        ("OpenBookQA is a 4-way multiple choice QA task.", "这是 4 选 2 多项选择问答", False),
        ("We evaluate on 4 datasets.", "这是 4 选 1 问答任务", False),
    ],
)
def test_exact_chinese_english_multiple_choice_equivalence(evidence_text, sentence, accepted):
    block = _evidence("P019:c0062", evidence_text)
    checked = _validate(sentence + " [vector:P019:c0062]。", [block.result_id], [block])
    assert (checked.details["answer"]["status"] == AnswerStatus.ANSWERED) == accepted


@pytest.mark.parametrize("section,locator,accepted", [
    ("4 Experiments", "第 4 节", True), ("4", "4 节", True),
    ("4", "第4章", True), ("4", "4 章", True),
    ("4 Experiments", "Section 4", True), ("4", "Sec. 4", True),
    ("4 Experiments", "第 5 节", False), ("4 Experiments", "4.2 节", False),
    ("4 Experiments", "使用了 4 个数据集", False), ("4.2 Datasets", "4 节", False),
    ("14", "第4节", False), ("4", "14节", False), ("4", "1.4节", False),
    ("4", "Section 4.2", False), ("4", "第4节使用了 4 个数据集", False),
])
def test_top_section_requires_exact_cited_metadata(section, locator, accepted):
    block = _evidence("P001:c0068", "Experiments on datasets.")
    block.metadata["section"] = section
    checked = _validate(f"在其 {locator} 实验部分 [vector:P001:c0068]。", [block.result_id], [block])
    assert (checked.details["answer"]["status"] == AnswerStatus.ANSWERED) == accepted
