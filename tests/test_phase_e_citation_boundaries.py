"""阶段 E：引用校验边界修复回归测试（离线，不访问网络/不调用真实模型）。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.evaluation.answer_diagnostic import (
    OfflineReplayCacheMiss,
    OfflineReplayLLM,
)
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.llm_channel import LLMChannel
from src.schemas.answer import AnswerStatus
from src.schemas.retrieval import RetrievalResult

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "eval_answer_diagnostic.py"

_H3_QUESTION = "RAG-Sequence 在 Open MS-MARCO NLG 上比 BART 高出多少？"
_H3_ANSWER = (
    "RAG-Sequence outperforms BART on Open MS-MARCO NLG by 2.6 Bleu points "
    "and 2.6 Rouge-L points [vector:P002:c0063]."
)
_C0063 = (
    "As shown in Table 2, RAG-Sequence outperforms BART on Open MS-MARCO NLG "
    "by 2.6 Bleu points and 2.6 Rouge-L points. RAG approaches state-of-the-art "
    "model performance, which is impressive given that (i) those models access "
    "gold passages with specific information required to generate the reference "
    "answer, (ii) many questions are unanswerable without the gold passages, "
    "and (iii) not all questions are answerable from Wikipedia alone."
)

_H4_QUESTION = "人工评估中 BART 比 RAG 更事实性的比例是多少？"
_H4_ANSWER = (
    "人工评估中 BART 比 RAG 更事实性的比例是 7.1% "
    "[vector:P002:c0066] [vector:P002:c0065] [vector:P002:c0089]"
)
_C0066 = (
    "Evaluators indicated that BART was more factual than RAG in only 7.1% of "
    "cases, while RAG was more factual in 42.7% of cases, and both RAG and BART "
    "were factual in a further 17% of cases, clearly demonstrating the "
    "effectiveness of RAG on the task over a state-of-the-art generation model. "
    "Evaluators also find RAG generations to be more specific by a large margin. "
    "Table 3 shows typical generations from each model."
)
_C0065 = (
    "Table 2 shows that RAG-Token performs better than RAG-Sequence on Jeopardy "
    "question generation, with both models outperforming BART on Q-BLEU-1. 4 "
    "shows human evaluation results, over 452 pairs of generations from BART and "
    "RAG-Token. Evaluators indicated that BART was more factual than RAG in only "
    "7.1% of cases, while RAG was more factual in 42.7% of cases, and both RAG "
    "and BART were factual in a further 17% of cases, clearly demonstrating the "
    "effectiveness of RAG on the task over a state-of-the-art generation model."
)
_C0089 = (
    "|  | Factuality | Specificity |\n| --- | --- | --- |\n"
    "| BART better | $7.1\\%$ | $16.8\\%$ |\n"
    "| RAG better | 42.7% | 37.4% |\n"
    "| Both good | $11.7\\%$ | $11.8\\%$ |\n"
    "| Both poor | $17.7\\%$ | $6.9\\%$ |\n"
    "| No majority | $20.8\\%$ | $20.1\\%$ |"
)

_DATASETS_QUESTION = (
    "该论文中 English Wikipedia dump (2018-12) 在数据或语料方面起什么作用？"
)
_DATASETS_ANSWER = (
    "该论文使用 2018 年 11 月的 Wikipedia dump 作为所有实验的非参数化知识源，"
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


def test_bracketed_declared_id_is_accepted_after_outer_whitespace_normalization():
    evidence = [_evidence("P002:c0063", _C0063)]

    checked = _validate(_H3_ANSWER, ["[vector:P002:c0063]"], evidence, question=_H3_QUESTION)
    grounded = checked.details["answer"]
    assert checked.ok is True
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["answer"] == _H3_ANSWER
    assert grounded["evidence_ids"] == ["vector:P002:c0063"]
    assert [item["chunk_id"] for item in grounded["citations"]] == ["P002:c0063"]
    assert grounded["citations"][0]["citation_index"] == 1
    assert not any("丢弃" in warning for warning in checked.warnings)

    padded = _validate(
        _H3_ANSWER, ["  [vector:P002:c0063]  "], evidence, question=_H3_QUESTION
    ).details["answer"]
    assert padded["status"] == AnswerStatus.ANSWERED
    assert padded["evidence_ids"] == ["vector:P002:c0063"]

    bare = _validate(
        _H3_ANSWER, ["[P002:c0063]"], evidence, question=_H3_QUESTION
    ).details["answer"]
    assert bare["status"] == AnswerStatus.ANSWERED
    assert bare["evidence_ids"] == ["vector:P002:c0063"]


@pytest.mark.parametrize(
    "declared_id",
    ["[vector:P002:c9999]", " [vector:P002:c9999] ", "[C1]"],
)
def test_bracketed_unknown_or_parent_ids_are_still_rejected(declared_id):
    evidence = [_evidence("P002:c0063", _C0063)]
    checked = _validate(
        "结论见 [vector:P002:c9999]。",
        [declared_id],
        evidence,
        question=_H3_QUESTION,
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert grounded["citations"] == []
    assert grounded["evidence_ids"] == []
    assert any(declared_id.strip() in warning for warning in checked.warnings)
    assert "模型给出的引用都不在检索证据中" in checked.errors


def test_partially_invalid_bracketed_ids_keep_only_grounded_declaration():
    evidence = [_evidence("P002:c0063", _C0063)]
    checked = _validate(
        _H3_ANSWER,
        ["[vector:P002:c0063]", "[vector:P002:c9999]"],
        evidence,
        question=_H3_QUESTION,
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["evidence_ids"] == ["vector:P002:c0063"]
    assert [item["chunk_id"] for item in grounded["citations"]] == ["P002:c0063"]
    assert any("vector:P002:c9999" in warning for warning in checked.warnings)


def test_indirect_citation_pruning_keeps_citations_and_evidence_ids_in_sync():
    evidence = [
        _evidence("P002:c0066", _C0066),
        _evidence("P002:c0065", _C0065),
        _evidence("P002:c0089", _C0089),
    ]
    checked = _validate(
        _H4_ANSWER,
        ["vector:P002:c0066", "vector:P002:c0065", "vector:P002:c0089"],
        evidence,
        question=_H4_QUESTION,
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "7.1%" in grounded["answer"]
    assert "vector:P002:c0089" not in grounded["answer"]
    assert "vector:P002:c0066" in grounded["answer"]
    assert "vector:P002:c0065" in grounded["answer"]
    assert grounded["evidence_ids"] == ["vector:P002:c0066", "vector:P002:c0065"]
    assert [item["chunk_id"] for item in grounded["citations"]] == [
        "P002:c0066",
        "P002:c0065",
    ]
    assert [item["citation_index"] for item in grounded["citations"]] == [1, 2]
    assert any(
        "移除仅主题相关" in warning and "vector:P002:c0089" in warning
        for warning in checked.warnings
    )


def test_deleted_sentence_removes_its_citations_and_evidence_ids():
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
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "2018 年 11 月" not in grounded["answer"]
    assert "它" in grounded["answer"]
    assert "vector:P002:c0041" not in grounded["answer"]
    assert grounded["evidence_ids"] == ["vector:P002:c0085", "vector:P002:c0086"]
    assert [item["chunk_id"] for item in grounded["citations"]] == [
        "P002:c0085",
        "P002:c0086",
    ]
    assert [item["citation_index"] for item in grounded["citations"]] == [1, 2]
    assert any("删除未在所引证据中出现的数字/指标" in w for w in checked.warnings)
    assert any("已删除无证据支撑的句子" in w for w in checked.warnings)


def test_citations_and_indexes_follow_final_answer_body_only():
    evidence = [
        _evidence("P001:c0001", "无关内容。"),
        _evidence("P001:c0002", "内容一。"),
        _evidence("P001:c0003", "内容二。"),
    ]
    checked = _validate(
        "内容一 [vector:P001:c0002]。内容二 [vector:P001:c0003]。",
        ["vector:P001:c0001", "vector:P001:c0002", "vector:P001:c0003"],
        evidence,
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["evidence_ids"] == ["vector:P001:c0002", "vector:P001:c0003"]
    assert [item["chunk_id"] for item in grounded["citations"]] == [
        "P001:c0002",
        "P001:c0003",
    ]
    assert [item["citation_index"] for item in grounded["citations"]] == [1, 2]


def test_all_inline_citations_removed_by_sentence_deletion_downgrades():
    evidence = [_evidence("P001:c0001", "检索器在 NQ 上达到 44.5% 准确率。")]
    checked = _validate(
        "它在额外数据上达到 11.8%。 [vector:P001:c0001]",
        ["vector:P001:c0001"],
        evidence,
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert grounded["answer"] == "根据当前检索证据，无法确定。"
    assert grounded["citations"] == []
    assert grounded["evidence_ids"] == []


def test_legacy_answer_without_inline_citations_keeps_declared_union():
    evidence = [
        _evidence("P001:c0001", "结果达到 10。"),
        _evidence("P001:c0002", "结果达到 20。"),
    ]
    checked = _validate(
        "结果达到 10，额外结果达到 20。",
        ["vector:P001:c0001", "vector:P001:c0002"],
        evidence,
    )
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["evidence_ids"] == ["vector:P001:c0001", "vector:P001:c0002"]
    assert [item["citation_index"] for item in grounded["citations"]] == [1, 2]


def test_offline_replay_llm_aborts_immediately_without_retry_or_sleep():
    sleeps: list[float] = []
    channel = LLMChannel(
        OfflineReplayLLM(),
        max_retries=3,
        base_delay=10.0,
        max_delay=40.0,
        sleep=sleeps.append,
    )
    assert issubclass(OfflineReplayCacheMiss, BaseException)
    assert not issubclass(OfflineReplayCacheMiss, Exception)
    with pytest.raises(OfflineReplayCacheMiss):
        channel.complete([{"role": "user", "content": "问题"}])
    assert sleeps == []


def test_cli_offline_replay_with_missing_cache_exits_before_runtime(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--offline-replay",
            "--tasks",
            str(tmp_path / "tasks.json"),
            "--output",
            str(tmp_path / "diag.json"),
            "--cache-path",
            str(tmp_path / "missing_cache.json"),
            "--summary-path",
            str(tmp_path / "summary.json"),
            "--attempts-log",
            str(tmp_path / "attempts.json"),
            "--retrieval-log",
            str(tmp_path / "retrieval.json"),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert result.returncode == 4, result.stdout + result.stderr
    assert "OFFLINE_REPLAY_CACHE_MISSING" in result.stderr
