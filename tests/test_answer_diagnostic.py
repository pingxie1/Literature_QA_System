"""阶段 D：P002 固定 12 题诊断样本、离线汇总与观测包装测试（不访问网络）。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.evaluation.answer_diagnostic import (
    DEFAULT_ATTEMPTS_LOG_PATH,
    DEFAULT_CACHE_PATH,
    DEFAULT_OUTPUT_PATH,
    DEFAULT_RETRIEVAL_LOG_PATH,
    DEFAULT_S24_GOLD_PATH,
    DEFAULT_SUMMARY_PATH,
    DEFAULT_TASKS_PATH,
    RecordingLLM,
    RecordingRuntime,
    classify_attempt_exception,
    extract_question_from_messages,
    load_s24_reference,
    map_attempt_events_to_tasks,
    map_retrieval_observations_to_tasks,
    mechanical_keyword_coverage,
    merge_task_history,
    select_diagnostic_items,
    summarize_diagnostic,
    build_tasks,
)
from src.exceptions import (
    LLMEmptyResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTruncatedError,
)
from src.generation.llm_client import BaseLLM
from src.pipeline.batch_runner import load_tasks

ROOT = Path(__file__).resolve().parents[1]
GOLD_PATH = ROOT / "eval" / "gold.json"
S24_GOLD_PATH = ROOT / DEFAULT_S24_GOLD_PATH
SCRIPT = ROOT / "scripts" / "eval_answer_diagnostic.py"

EXPECTED_IDS = [
    "s24:Q1",
    "s24:Q2",
    "s24:Q3",
    "s24:Q4",
    "s24:Q5",
    "s29_heldout:H1",
    "s29_heldout:H2",
    "s29_heldout:H3",
    "s29_heldout:H4",
    "s29_heldout:H5",
    "s29_eval19:P002:datasets",
    "s29_eval19:P002:metrics",
]


def _gold_items() -> list[dict]:
    return json.loads(GOLD_PATH.read_text(encoding="utf-8"))["items"]


def _item(task_id: str, question: str, *, gold=None, origin="s24", source_id=None) -> dict:
    return {
        "id": task_id,
        "paper_id": "P002",
        "split": "dev",
        "question": question,
        "gold_chunk_ids": gold or [],
        "origin": origin,
        "source_id": source_id,
        "verified": False,
    }


def _record(
    *,
    status="answered",
    answer="",
    evidence_ids=None,
    citations=None,
    notice=None,
    llm_status="ok",
    llm_attempts=1,
    cache_hit=False,
    failure_category="none",
    failure_reason=None,
    elapsed_s=0.1,
):
    return {
        "status": status,
        "answer": answer,
        "evidence_ids": evidence_ids or [],
        "citations": citations or [],
        "notice": notice,
        "llm_status": llm_status,
        "llm_attempts": llm_attempts,
        "llm_latency_ms": 100,
        "cache_hit": cache_hit,
        "failure_category": failure_category,
        "failure_reason": failure_reason,
        "elapsed_s": elapsed_s,
        "finished_at": "2026-12-17T00:00:00+00:00",
    }


def _retrieval(*chunk_ids: str, section="1 Intro"):
    return {
        "retrieval_results": [
            {
                "result_id": f"vector:{chunk_id}",
                "chunk_id": chunk_id,
                "source_type": "vector",
                "score": 0.9 - index * 0.1,
                "metadata": {"section": section, "page": None},
            }
            for index, chunk_id in enumerate(chunk_ids)
        ],
        "timings": {"total": 0.25},
    }


# ---------------------------------------------------------------------------
# 固定样本
# ---------------------------------------------------------------------------


def test_selects_exactly_12_p002_dev_items_in_original_order_without_heldout():
    items = _gold_items()
    original_verified = {item["id"]: item["verified"] for item in items}
    selected = select_diagnostic_items(items)
    assert [item["id"] for item in selected] == EXPECTED_IDS
    assert len(selected) == 12
    assert all(item["paper_id"] == "P002" for item in selected)
    assert all(item["split"] == "dev" for item in selected)
    assert all(item["verified"] is original_verified[item["id"]] for item in selected)
    assert not any(item["split"] == "heldout" for item in selected)
    # 不能根据结果临时增删：P002 没有 heldout，隐藏集合必须报错
    with pytest.raises(ValueError, match="固定样本数量不符"):
        select_diagnostic_items(items, paper_id="P002", split="heldout")


def test_sample_count_mismatch_raises_instead_of_silently_shrinking():
    items = [
        _item("Q1", "问题1"),
        _item("Q2", "问题2"),
    ]
    with pytest.raises(ValueError, match="实际 2 题，预期 1 题"):
        select_diagnostic_items(items, expected_count=1)


def test_build_tasks_fields_mode_hybrid_and_top_k_5():
    selected = select_diagnostic_items(_gold_items())
    tasks = build_tasks(selected)
    assert len(tasks) == 12
    assert [task["task_id"] for task in tasks] == EXPECTED_IDS
    for task, item in zip(tasks, selected):
        assert task == {
            "task_id": item["id"],
            "question": item["question"],
            "paper_id": "P002",
            "mode": "hybrid",
            "top_k": 5,
        }
        assert task["mode"] == "hybrid"  # 不依赖 config 默认的 hybrid_kg
    with pytest.raises(ValueError, match="paper_id 不一致"):
        build_tasks([_item("Q1", "问题1")], paper_id="P001")


def test_load_s24_reference_reads_five_probes_and_facts():
    reference = load_s24_reference(S24_GOLD_PATH)
    assert set(reference) == {"Q1", "Q2", "Q3", "Q4", "Q5"}
    assert reference["Q1"]["gold_facts"] == ["DPR", "BART"]
    assert reference["Q1"]["not_in_index"] == ["P002:c0028"]
    assert len(reference["Q4"]["gold_facts"]) == 3


def test_cli_tasks_only_is_offline_and_round_trips_batch_loader(tmp_path):
    tasks_path = tmp_path / "tasks.json"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--tasks-only",
            "--tasks",
            str(tasks_path),
            "--timeout-seconds",
            "120",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PHASE_D_TASKS_READY" in result.stdout
    assert "count=12" in result.stdout
    assert "mode=hybrid" in result.stdout
    assert "top_k=5" in result.stdout
    assert [path.name for path in tmp_path.iterdir()] == ["tasks.json"]

    raw = json.loads(tasks_path.read_text(encoding="utf-8"))
    assert raw["paper_id"] == "P002"
    assert raw["split"] == "dev"
    assert raw["mode"] == "hybrid"
    assert raw["top_k"] == 5
    assert raw["expected_count"] == 12
    assert [task["task_id"] for task in raw["tasks"]] == EXPECTED_IDS
    loaded = load_tasks(tasks_path)
    assert len(loaded) == 12
    assert all(task.mode == "hybrid" and task.top_k == 5 for task in loaded)
    assert all(task.paper_id == "P002" for task in loaded)


# ---------------------------------------------------------------------------
# 汇总纯函数
# ---------------------------------------------------------------------------


def test_summarize_handles_answered_insufficient_error_pending_and_cache():
    gold_items = [
        _item("s24:Q1", "问题1", gold=["P002:c0045", "P002:c0050"], source_id="Q1"),
        _item("s24:Q2", "问题2", gold=["P002:c0045"], source_id="Q2"),
        _item(
            "s29_eval19:P002:metrics",
            "问题3",
            gold=["P002:c0045"],
            origin="s29_eval19",
            source_id="P002:metrics",
        ),
        _item(
            "s29_heldout:H1",
            "问题4",
            gold=["P002:c0046"],
            origin="s29_heldout",
            source_id="H1",
        ),
        _item(
            "s29_heldout:H2",
            "问题5",
            gold=["P002:c0051"],
            origin="s29_heldout",
            source_id="H2",
        ),
    ]
    tasks = build_tasks(gold_items)
    q1_answer = "RAG 使用 DPR 和 BART [vector:P002:c0045] [vector:P002:c9999] 完成检索增强生成。"
    batch_payload = {
        "last_run": {
            "processed": ["s24:Q1", "s24:Q2", "s29_eval19:P002:metrics", "s29_heldout:H2"],
            "skipped": [],
            "attempts_used": 7,
            "stop_reason": "completed",
        },
        "run_history": [
            {
                "processed": [
                    "s24:Q1",
                    "s24:Q2",
                    "s29_eval19:P002:metrics",
                    "s29_heldout:H2",
                ],
                "skipped": [],
                "attempts_used": 7,
                "stop_reason": "completed",
                "budget": 60,
                "interval_seconds": 60.0,
                "max_consecutive_rate_limited": 3,
            }
        ],
        "results": {
            "s24:Q1": _record(
                answer=q1_answer,
                evidence_ids=["vector:P002:c0045"],
                citations=[
                    {
                        "citation_index": 1,
                        "evidence_id": "vector:P002:c0045",
                        "chunk_id": "P002:c0045",
                    }
                ],
                notice="语料来源：19 篇已复核文献（PASS_WITH_REVIEW）。",
                llm_attempts=1,
            ),
            "s24:Q2": _record(
                status="insufficient_evidence",
                answer="根据当前检索证据，无法确定。",
                notice=(
                    "语料来源：19 篇已复核文献（PASS_WITH_REVIEW）。；"
                    "删除未在所引证据中出现的数字/指标: 11.8%"
                ),
                llm_attempts=2,
            ),
            "s29_eval19:P002:metrics": _record(
                status="error",
                answer="生成失败，本次没有可用的模型回答。",
                notice="大模型调用失败（rate_limited）：在线大模型触发限流（HTTP 429）。",
                llm_status="rate_limited",
                llm_attempts=4,
                failure_category="server_rate_limited",
                failure_reason="在线大模型触发限流（HTTP 429）。",
            ),
            "s29_heldout:H2": _record(
                answer="缓存答案 [vector:P002:c0051]。",
                evidence_ids=["vector:P002:c0051"],
                citations=[{"evidence_id": "vector:P002:c0051", "chunk_id": "P002:c0051"}],
                notice="语料来源：19 篇已复核文献（PASS_WITH_REVIEW）。",
                llm_attempts=0,
                cache_hit=True,
            ),
        },
    }
    attempts_by_task = {
        "s24:Q1": [{"status": "ok", "ok": True}],
        "s24:Q2": [
            {"status": "timeout", "ok": False, "exception_type": "LLMTimeoutError"},
            {"status": "ok", "ok": True},
        ],
        "s29_eval19:P002:metrics": [
            {"status": "rate_limited", "ok": False} for _ in range(4)
        ],
    }
    retrieval_by_task = {
        "s24:Q1": _retrieval("P002:c0045", "P002:c0001"),
        "s24:Q2": _retrieval("P002:c0001", "P002:c0002"),
        "s29_eval19:P002:metrics": _retrieval("P002:c0045"),
    }
    s24_reference = {
        "Q1": {"gold_facts": ["DPR", "BART"], "not_in_index": ["P002:c0028"]},
        "Q2": {"gold_facts": ["latent documents"], "not_in_index": []},
    }
    summary = summarize_diagnostic(
        gold_items,
        tasks,
        batch_payload,
        s24_reference=s24_reference,
        attempts_by_task=attempts_by_task,
        retrieval_by_task=retrieval_by_task,
        run_parameters={"mode": "hybrid", "top_k": 5, "interval_seconds": 60.0},
    )

    assert summary["schema"] == "phase_d_answer_diagnostic_v1"
    assert summary["sample_size"] == 5
    assert summary["gold_verified_count"] == 0
    assert summary["run_parameters"] == {
        "mode": "hybrid",
        "top_k": 5,
        "interval_seconds": 60.0,
    }
    completion = summary["completion"]
    assert completion["total"] == 5
    assert completion["answered"] == 2
    assert completion["insufficient_evidence"] == 1
    assert completion["error"] == 1
    assert completion["pending"] == 1
    assert completion["pending_task_ids"] == ["s29_heldout:H1"]
    assert completion["failure_category_counts"] == {"server_rate_limited": 1}
    assert completion["last_run"]["stop_reason"] == "completed"
    assert completion["stop_reasons"] == ["completed"]
    assert completion["consecutive_rate_limit_stop_observed"] is False

    ledger = summary["request_ledger"]
    assert ledger["ledger_source"] == "attempt_ledger"
    assert ledger["attempts_total"] == 7
    assert ledger["attempts_from_records"] == 7
    assert ledger["attempt_ledger_matches_records"] is True
    assert ledger["attempt_status_counts"] == {
        "ok": 2,
        "rate_limited": 4,
        "timeout": 1,
        "empty_response": 0,
        "truncated": 0,
        "response_invalid": 0,
        "auth_failed": 0,
        "not_configured": 0,
        "network_error": 0,
        "server_error": 0,
        "unknown_error": 0,
    }
    assert ledger["retries"] == 4  # Q2 1 次 + metrics 3 次
    assert ledger["model_successful_responses"] == 2
    assert ledger["model_failed_responses"] == 1
    assert ledger["cache_hits"] == 1
    assert ledger["task_attempts"] == {
        "s24:Q1": 1,
        "s24:Q2": 2,
        "s29_eval19:P002:metrics": 4,
        "s29_heldout:H1": 0,
        "s29_heldout:H2": 0,
    }

    by_id = {item["task_id"]: item for item in summary["per_question"]}
    assert by_id["s29_heldout:H1"]["status"] == "pending"
    assert by_id["s29_heldout:H1"]["answer"] is None
    assert by_id["s29_heldout:H1"]["citations"] == []
    assert by_id["s29_heldout:H1"]["requires_human_review"] is True
    assert by_id["s29_eval19:P002:metrics"]["status"] == "error"
    assert by_id["s29_eval19:P002:metrics"]["failure_category"] == "server_rate_limited"
    assert by_id["s24:Q1"]["failure_category"] is None
    assert by_id["s24:Q1"]["citation_count"] == 1
    assert by_id["s24:Q1"]["validation"]["has_warning"] is False
    assert by_id["s24:Q1"]["validation"]["retained_invalid_inline_ids"] == [
        "vector:P002:c9999"
    ]
    assert by_id["s24:Q2"]["validation"]["has_warning"] is True
    assert by_id["s24:Q2"]["validation"]["warning_counts"][
        "unsupported_numbers_or_metrics_removed"
    ] == 1
    assert by_id["s24:Q2"]["validation"]["downgraded_to_refusal"] is True
    assert by_id["s24:Q1"]["retrieval"]["gold_hit_at_5"] == {
        "hits": ["P002:c0045"],
        "missing": ["P002:c0050"],
        "hit_count": 1,
        "total": 2,
    }
    assert by_id["s24:Q1"]["retrieval"]["gold_ranks"] == {
        "P002:c0045": 1,
        "P002:c0050": None,
    }
    assert by_id["s24:Q1"]["retrieval"]["retrieved_chunk_ids"] == [
        "P002:c0045",
        "P002:c0001",
    ]
    assert by_id["s24:Q1"]["retrieval"]["timings"]["total"] == 0.25
    assert by_id["s24:Q2"]["retrieval"]["gold_hit_at_5"]["hit_count"] == 0
    assert by_id["s24:Q1"]["gold_not_in_index"] == ["P002:c0028"]
    assert by_id["s24:Q1"]["mechanical_keyword_coverage"]["present"] == ["DPR", "BART"]
    assert by_id["s24:Q1"]["mechanical_keyword_coverage"]["ratio"] == 1.0
    assert by_id["s24:Q2"]["mechanical_keyword_coverage"]["missing"] == [
        "latent documents"
    ]
    assert by_id["s29_eval19:P002:metrics"]["mechanical_keyword_coverage"] is None
    assert summary["retrieval_diagnostics"] == {
        "questions_with_retrieval": 3,
        "gold_chunk_hits_at_5_total": 2,
        "gold_chunks_total": 4,
        "questions_with_any_gold_hit": 2,
        "questions_with_all_gold_hit": 1,
    }
    assert summary["citation_validation"] == {
        "questions_with_warning": 1,
        "sentences_deleted_total": 0,
        "downgraded_to_refusal_questions": 1,
        "retained_invalid_inline_id_total": 1,
    }
    coverage = summary["mechanical_keyword_coverage"]
    assert coverage["s24_questions"] == 2
    assert coverage["fact_hits"] == 2
    assert coverage["fact_total"] == 3
    assert coverage["ratio"] == 0.6667
    assert "机械关键词覆盖" in coverage["label"]
    assert "不能称为正确率" in coverage["note"]
    assert summary["limitations"] == {
        "gold_verified": False,
        "single_paper": "P002",
        "diagnostic_only_not_official_accuracy": True,
        "graph_not_used": True,
        "neo4j_not_connected": True,
        "hybrid_kg_not_run": True,
    }
    dumped = json.dumps(summary, ensure_ascii=False)
    assert "sk-" not in dumped
    assert "Authorization" not in dumped
    assert "api_key" not in dumped


def test_summary_fallback_without_ledger_still_counts_attempts_honestly():
    gold_items = [_item("Q1", "问题1"), _item("Q2", "问题2")]
    tasks = build_tasks(gold_items)
    batch_payload = {
        "last_run": {"processed": ["Q1", "Q2"], "skipped": [], "attempts_used": 3, "stop_reason": "completed"},
        "run_history": [],
        "results": {
            "Q1": _record(
                status="error",
                answer="生成失败，本次没有可用的模型回答。",
                llm_status="timeout",
                llm_attempts=3,
                failure_category="server_timeout",
            ),
            "Q2": _record(
                answer="缓存 [vector:P002:c0045]",
                llm_attempts=0,
                cache_hit=True,
            ),
        },
    }
    summary = summarize_diagnostic(
        gold_items,
        tasks,
        batch_payload,
        attempts_by_task=None,
        run_parameters={"mode": "hybrid"},
    )
    ledger = summary["request_ledger"]
    assert ledger["ledger_source"] == "record_final_status"
    assert ledger["attempts_total"] == 3
    assert ledger["attempts_from_records"] == 3
    assert ledger["attempt_status_counts"]["timeout"] == 3
    assert sum(ledger["attempt_status_counts"].values()) == 3
    assert ledger["retries"] == 2
    assert ledger["model_failed_responses"] == 1
    assert ledger["model_successful_responses"] == 0
    assert ledger["cache_hits"] == 1
    assert summary["completion"]["error"] == 1
    assert summary["completion"]["answered"] == 1
    assert summary["request_ledger"]["attempt_ledger_matches_records"] is True


def test_mechanical_keyword_coverage_is_case_and_space_insensitive_only():
    coverage = mechanical_keyword_coverage(
        "Retrieved  latent   DOCUMENTS are marginalized.",
        ["latent documents", "marginalize", "BART"],
    )
    assert coverage["present"] == ["latent documents", "marginalize"]
    assert coverage["missing"] == ["BART"]
    assert coverage["present_count"] == 2
    assert coverage["total"] == 3
    assert coverage["ratio"] == 0.6667
    assert "机械关键词覆盖" in coverage["label"]
    assert coverage["label"] != "准确率"


def test_attempt_helpers_map_by_question_and_merge_history():
    tasks = build_tasks([_item("Q1", "问题一"), _item("Q2", "问题二")])
    events = [
        {"question": "问题一", "status": "rate_limited", "ok": False},
        {"question": "问题一", "status": "ok", "ok": True},
        {"question": "未知问题", "status": "ok", "ok": True},
    ]
    mapped = map_attempt_events_to_tasks(events, tasks)
    assert mapped == {
        "Q1": [
            {"status": "rate_limited", "ok": False},
            {"status": "ok", "ok": True},
        ]
    }
    observations = {
        "问题二": _retrieval("P002:c0046"),
        "未知问题": _retrieval("P002:c0001"),
    }
    assert map_retrieval_observations_to_tasks(observations, tasks) == {
        "Q2": observations["问题二"]
    }
    assert extract_question_from_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "EVIDENCE...\n问题：测试问题？"},
        ]
    ) == "测试问题？"
    assert extract_question_from_messages([{"role": "user", "content": "无标记"}]) is None

    existing = {"Q1": [{"status": "timeout"}]}
    merged = merge_task_history(existing, {"Q1": [{"status": "ok"}], "Q2": [{"status": "ok"}]})
    assert merged == {
        "Q1": [{"status": "timeout"}, {"status": "ok"}],
        "Q2": [{"status": "ok"}],
    }
    assert existing == {"Q1": [{"status": "timeout"}]}  # 不原地修改旧数据


def test_recording_runtime_emits_observation_callback_for_incremental_flush():
    class _Inner:
        settings = None
        last_retrieve_timings = {"total": 0.3}

        def answer_question(self, question, **kwargs):
            del question, kwargs
            return _FakeAnswer(
                retrieval_results=[
                    {
                        "result_id": "vector:P002:c0045",
                        "chunk_id": "P002:c0045",
                    }
                ]
            )

    seen: list[tuple[str, dict]] = []
    runtime = RecordingRuntime(
        _Inner(), on_observation=lambda question, observation: seen.append((question, observation))
    )
    result = runtime.answer_question("测试问题", mode="hybrid", top_k=5, paper_id="P002")
    assert result.retrieval_results[0]["chunk_id"] == "P002:c0045"
    assert len(seen) == 1
    question, observation = seen[0]
    assert question == "测试问题"
    assert observation["retrieval_results"][0]["result_id"] == "vector:P002:c0045"
    assert observation["timings"] == {"total": 0.3}
    assert runtime.retrieval_observations["测试问题"] == observation


class _FakeAnswer:
    def __init__(self, retrieval_results):
        self.retrieval_results = retrieval_results


def test_recording_llm_records_attempt_status_without_prompt_or_secret_leak():
    class _Inner(BaseLLM):
        name = "fake-inner"

        def __init__(self):
            self.calls = 0

        def generate(self, messages, **kwargs):
            del messages, kwargs
            self.calls += 1
            if self.calls == 1:
                raise LLMRateLimitError("HTTP 429")
            if self.calls == 2:
                raise LLMTimeoutError("timeout")
            if self.calls == 3:
                raise LLMEmptyResponseError("empty")
            if self.calls == 4:
                raise LLMTruncatedError("cut", empty=True)
            return "final-text"

    wrapper = RecordingLLM(_Inner())
    messages = [
        {"role": "system", "content": "Authorization: Bearer sk-secret-value"},
        {"role": "user", "content": "证据正文不应进事件\n问题：测试问题？"},
    ]
    for expected in ("rate_limited", "timeout", "empty_response", "truncated"):
        with pytest.raises(Exception):
            wrapper.generate(messages)
        assert wrapper.events[-1]["status"] == expected
        assert wrapper.events[-1]["ok"] is False
    assert wrapper.events[-1]["truncated_empty"] is True
    assert wrapper.generate(messages) == "final-text"
    assert wrapper.events[-1] == {"question": "测试问题？", "status": "ok", "ok": True}
    dumped = json.dumps(wrapper.events, ensure_ascii=False)
    assert "sk-secret-value" not in dumped
    assert "Authorization" not in dumped
    assert "证据正文" not in dumped
    assert classify_attempt_exception(LLMRateLimitError("x")) == "rate_limited"
    assert classify_attempt_exception(RuntimeError("x")) == "unknown_error"


# ---------------------------------------------------------------------------
# 路径与忽略约束
# ---------------------------------------------------------------------------


def test_default_raw_cache_and_log_paths_are_git_ignored():
    paths = [
        DEFAULT_TASKS_PATH,
        DEFAULT_OUTPUT_PATH,
        DEFAULT_CACHE_PATH,
        DEFAULT_SUMMARY_PATH,
        DEFAULT_ATTEMPTS_LOG_PATH,
        DEFAULT_RETRIEVAL_LOG_PATH,
    ]
    assert all(path.startswith("storage/") for path in paths)
    assert DEFAULT_CACHE_PATH != "storage/cache/llm_responses.json"
    assert "phase_d_p002" in DEFAULT_CACHE_PATH
    for path in paths:
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", path],
            cwd=str(ROOT),
            capture_output=True,
        )
        assert ignored.returncode == 0, f"未忽略路径: {path}"
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", path],
            cwd=str(ROOT),
            capture_output=True,
        )
        assert tracked.returncode != 0, f"路径不应已被跟踪: {path}"
    assert Path(DEFAULT_S24_GOLD_PATH).as_posix() == "data/evaluation/s24_gold.json"
