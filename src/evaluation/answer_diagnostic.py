"""阶段 D：P002 固定 dev 题端到端问答诊断的纯函数与离线观测包装。

本模块不调用网络、不调用真实大模型；只负责：
- 从冻结 gold 中稳定选出固定样本并生成批处理任务；
- 汇总批处理结果、请求账本、检索命中、引用校验与机械关键词覆盖；
- 提供可注入 ``build_runtime`` 的观测包装（只在内存中记事件/检索快照）。

在线调用由 ``scripts/eval_answer_diagnostic.py`` 使用现有 batch_runner 执行。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from src.exceptions import (
    LLMAuthError,
    LLMEmptyResponseError,
    LLMNetworkError,
    LLMNotConfiguredError,
    LLMRateLimitError,
    LLMResponseError,
    LLMServerError,
    LLMTimeoutError,
    LLMTruncatedError,
)
from src.generation.llm_client import BaseLLM

DIAGNOSTIC_SCHEMA = "phase_d_answer_diagnostic_v1"
DEFAULT_PAPER_ID = "P002"
DEFAULT_SPLIT = "dev"
EXPECTED_SAMPLE_SIZE = 12
DEFAULT_MODE = "hybrid"
DEFAULT_TOP_K = 5
DEFAULT_MAX_REQUESTS = 60
DEFAULT_MAX_CONSECUTIVE_RATE_LIMITED = 3
DEFAULT_INTERVAL_SECONDS = 60.0

DEFAULT_GOLD_PATH = "eval/gold.json"
DEFAULT_S24_GOLD_PATH = "data/evaluation/s24_gold.json"
DEFAULT_TASKS_PATH = "storage/logs/phase_d_p002_tasks.json"
DEFAULT_OUTPUT_PATH = "storage/logs/phase_d_p002_diag.json"
DEFAULT_CACHE_PATH = "storage/cache/llm_responses_phase_d_p002.json"
DEFAULT_SUMMARY_PATH = "storage/logs/phase_d_p002_summary.json"
DEFAULT_ATTEMPTS_LOG_PATH = "storage/logs/phase_d_p002_attempts.json"
DEFAULT_RETRIEVAL_LOG_PATH = "storage/logs/phase_d_p002_retrieval.json"

_ATTEMPT_STATUSES = (
    "ok",
    "rate_limited",
    "timeout",
    "empty_response",
    "truncated",
    "response_invalid",
    "auth_failed",
    "not_configured",
    "network_error",
    "server_error",
    "unknown_error",
)
_EXCEPTION_STATUS = (
    (LLMRateLimitError, "rate_limited"),
    (LLMTimeoutError, "timeout"),
    (LLMEmptyResponseError, "empty_response"),
    (LLMTruncatedError, "truncated"),
    (LLMResponseError, "response_invalid"),
    (LLMAuthError, "auth_failed"),
    (LLMNotConfiguredError, "not_configured"),
    (LLMNetworkError, "network_error"),
    (LLMServerError, "server_error"),
)
_REFUSAL = "根据当前检索证据，无法确定。"
_WARNING_MARKERS = (
    "丢弃无法对应检索证据的引用:",
    "删除未在所引证据中出现的数字/指标:",
    "移除仅主题相关、未直接支撑该句的引用:",
    "已删除无证据支撑的句子:",
    "模型输出不是 JSON",
    "问题要求给出评价指标的定义，但所引证据未给出该指标的定义或计算方式",
)
_INLINE_ID = re.compile(
    r"(?:vector|bm25|graph):[^\s\[\],，;；。]+|[A-Za-z0-9_]+:(?:c|r)\d+"
)
_COMPACT_SPACE = re.compile(r"\s+")


def select_diagnostic_items(
    items: list[dict],
    *,
    paper_id: str = DEFAULT_PAPER_ID,
    split: str = DEFAULT_SPLIT,
    expected_count: int = EXPECTED_SAMPLE_SIZE,
) -> list[dict]:
    """按 paper_id/split 过滤并保持原文件顺序；数量不符立即报错，不能临时增删。"""

    selected = [
        item
        for item in items
        if item.get("paper_id") == paper_id and item.get("split") == split
    ]
    if len(selected) != expected_count:
        raise ValueError(
            f"固定样本数量不符：paper_id={paper_id} split={split} "
            f"实际 {len(selected)} 题，预期 {expected_count} 题"
        )
    return selected


def build_tasks(
    items: list[dict],
    *,
    paper_id: str = DEFAULT_PAPER_ID,
    mode: str = DEFAULT_MODE,
    top_k: int = DEFAULT_TOP_K,
) -> list[dict]:
    """由固定样本生成批处理任务；题序稳定，不根据运行结果增删。"""

    tasks: list[dict] = []
    for item in items:
        if item.get("paper_id") != paper_id:
            raise ValueError(f"样本 paper_id 不一致: {item.get('paper_id')} != {paper_id}")
        tasks.append(
            {
                "task_id": item["id"],
                "question": item["question"],
                "paper_id": paper_id,
                "mode": mode,
                "top_k": top_k,
            }
        )
    return tasks


def load_s24_reference(path: str | Path) -> dict[str, dict]:
    """读取 s24_gold.json 的 probe_id -> gold_facts/not_in_index（只读参考）。"""

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    probes = raw.get("probes") if isinstance(raw, dict) else None
    result: dict[str, dict] = {}
    for probe in probes or []:
        probe_id = str(probe.get("probe_id") or "")
        if not probe_id:
            continue
        result[probe_id] = {
            "gold_facts": [str(item) for item in probe.get("gold_facts") or []],
            "not_in_index": [str(item) for item in probe.get("not_in_index") or []],
        }
    return result


def _compact(text: str) -> str:
    return _COMPACT_SPACE.sub(" ", str(text or "")).strip().casefold()


def mechanical_keyword_coverage(answer: str, facts: list[str]) -> dict:
    """仅做大小写/空白归一后的术语机械包含检查，不是正确率或人工确认。"""

    haystack = _compact(answer)
    present: list[str] = []
    missing: list[str] = []
    for fact in facts:
        needle = _compact(fact)
        if needle and needle in haystack:
            present.append(fact)
        else:
            missing.append(fact)
    total = len(facts)
    return {
        "label": "机械关键词覆盖（非正确答案/准确率）",
        "gold_facts": list(facts),
        "present": present,
        "missing": missing,
        "present_count": len(present),
        "total": total,
        "ratio": round(len(present) / total, 4) if total else None,
    }


def classify_attempt_exception(exc: BaseException) -> str:
    """把模型客户端异常归到通道状态值（用于观测账本，不改变原异常）。"""

    for kind, status in _EXCEPTION_STATUS:
        if isinstance(exc, kind):
            return status
    return "unknown_error"


def extract_question_from_messages(messages: list[dict]) -> str | None:
    """从 prompt 最后一道“问题：”行取出题目，用于关联任务；不保存完整提示词。"""

    for item in reversed(messages or []):
        if item.get("role") != "user":
            continue
        content = str(item.get("content") or "")
        marker = "问题："
        if marker in content:
            return content.rsplit(marker, 1)[-1].strip()
    return None


class OfflineReplayCacheMiss(BaseException):
    """离线回放缓存未命中。

    继承 ``BaseException`` 是有意的：LLMChannel / QAPipeline / batch_runner 都只
    捕获 ``Exception``，这样缓存一旦未命中就立即中止，不重试、不落错误记录、
    更不会回退到真实 API。
    """


class OfflineReplayLLM(BaseLLM):
    """离线回放专用占位模型：不允许任何真实调用，缓存未命中即抛出并中止。"""

    name = "offline-replay-no-api"

    def generate(self, messages: list[dict], **kwargs) -> str:
        del messages, kwargs
        raise OfflineReplayCacheMiss(
            "离线回放缓存未命中：已终止，未调用真实模型 API。"
        )


class RecordingLLM(BaseLLM):
    """只观测每次模型尝试的状态，不记录请求头、密钥或提示词正文。"""

    def __init__(self, inner: BaseLLM) -> None:
        self.inner = inner
        self.name = getattr(inner, "name", None)
        self.events: list[dict] = []

    def generate(self, messages: list[dict], **kwargs) -> str:
        question = extract_question_from_messages(messages)
        try:
            text = self.inner.generate(messages, **kwargs)
        except Exception as exc:  # noqa: BLE001 — 记录后必须原样抛出给 LLMChannel
            status = classify_attempt_exception(exc)
            event: dict[str, Any] = {
                "question": question,
                "status": status,
                "ok": False,
                "exception_type": type(exc).__name__,
            }
            if status == "truncated":
                event["truncated_empty"] = bool(getattr(exc, "empty", False))
            self.events.append(event)
            raise
        self.events.append({"question": question, "status": "ok", "ok": True})
        return text


class RecordingRuntime:
    """包装现有 QAPipeline：透传调用，仅缓存本题检索快照与分项耗时。

    ``on_observation``（可选）在每题返回后立即拿到该题的观测快照，供调用方
    逐题落盘，避免运行被中断时丢掉已完成题目的检索诊断信息。
    """

    def __init__(self, inner: Any, *, on_observation: Any | None = None) -> None:
        self.inner = inner
        self.on_observation = on_observation
        self.retrieval_observations: dict[str, dict] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def answer_question(self, question: str, **kwargs) -> Any:
        result = self.inner.answer_question(question, **kwargs)
        timings = getattr(self.inner, "last_retrieve_timings", None) or {}
        observation = {
            "retrieval_results": list(getattr(result, "retrieval_results", []) or []),
            "timings": dict(timings) if result.retrieval_results else {},
        }
        self.retrieval_observations[question] = observation
        if self.on_observation is not None:
            self.on_observation(question, observation)
        return result


def map_attempt_events_to_tasks(
    events: list[dict], tasks: list[dict]
) -> dict[str, list[dict]]:
    """按问题文本把本次尝试事件归到 task_id；丢弃不认识的题目事件前需显式保留。"""

    by_question = {task["question"]: task["task_id"] for task in tasks}
    mapped: dict[str, list[dict]] = {}
    for event in events:
        question = event.get("question")
        task_id = by_question.get(question)
        if task_id is None:
            continue
        item = {key: value for key, value in event.items() if key != "question"}
        mapped.setdefault(task_id, []).append(item)
    return mapped


def map_retrieval_observations_to_tasks(
    observations: dict[str, dict], tasks: list[dict]
) -> dict[str, dict]:
    by_question = {task["question"]: task["task_id"] for task in tasks}
    return {
        by_question[question]: observation
        for question, observation in observations.items()
        if question in by_question
    }


def merge_task_history(
    existing: dict[str, Any], new_items: dict[str, Any]
) -> dict[str, Any]:
    """续跑合并：保留既有任务记录，追加本次新产生的任务记录。"""

    merged = {key: value for key, value in (existing or {}).items()}
    for task_id, value in new_items.items():
        if isinstance(value, list) and isinstance(merged.get(task_id), list):
            merged[task_id] = [*merged[task_id], *value]
        else:
            merged[task_id] = value
    return merged


def _attempt_ledger_summary(
    tasks: list[dict],
    results: dict[str, dict],
    attempts_by_task: dict[str, list[dict]] | None,
) -> dict:
    counts = {status: 0 for status in _ATTEMPT_STATUSES}
    task_attempts: dict[str, int] = {}
    retries = 0
    ledger_used = attempts_by_task is not None
    if ledger_used:
        for task in tasks:
            events = (attempts_by_task or {}).get(task["task_id"], [])
            task_attempts[task["task_id"]] = len(events)
            for event in events:
                status = str(event.get("status") or "unknown_error")
                counts[status] = counts.get(status, 0) + 1
            retries += max(0, len(events) - 1)
        total_attempts = sum(counts.values())
    else:
        for task in tasks:
            record = results.get(task["task_id"])
            if not isinstance(record, dict):
                task_attempts[task["task_id"]] = 0
                continue
            attempts = int(record.get("llm_attempts") or 0)
            task_attempts[task["task_id"]] = attempts
            if attempts > 0:
                status = str(record.get("llm_status") or "unknown_error")
                # 回退口径无法还原每次尝试的中间状态，只把最终状态按尝试次数计入。
                counts[status] = counts.get(status, 0) + attempts
            retries += max(0, attempts - 1)
        total_attempts = sum(task_attempts.values())

    attempts_from_records = sum(
        int(record.get("llm_attempts") or 0)
        for record in results.values()
        if isinstance(record, dict)
    )
    model_successes = 0
    model_failures = 0
    cache_hits = 0
    for record in results.values():
        if not isinstance(record, dict):
            continue
        if record.get("cache_hit"):
            cache_hits += 1
            continue
        llm_status = record.get("llm_status")
        if llm_status == "ok":
            model_successes += 1
        elif llm_status:
            model_failures += 1
    return {
        "ledger_source": "attempt_ledger" if ledger_used else "record_final_status",
        "attempts_total": total_attempts,
        "attempts_from_records": attempts_from_records,
        "attempt_ledger_matches_records": total_attempts == attempts_from_records,
        "attempt_status_counts": counts,
        "retries": retries,
        "model_successful_responses": model_successes,
        "model_failed_responses": model_failures,
        "cache_hits": cache_hits,
        "task_attempts": task_attempts,
    }


def _validation_summary(
    record: dict | None,
    *,
    status: str,
    answer_text: str,
    valid_result_ids: set[str],
) -> dict:
    notice = str((record or {}).get("notice") or "")
    warning_counts = {
        "invalid_citation_dropped": notice.count("丢弃无法对应检索证据的引用:"),
        "unsupported_numbers_or_metrics_removed": notice.count(
            "删除未在所引证据中出现的数字/指标:"
        ),
        "indirect_citation_pruned": notice.count(
            "移除仅主题相关、未直接支撑该句的引用:"
        ),
        "sentences_deleted": notice.count("已删除无证据支撑的句子:"),
        "non_json_model_output": notice.count("模型输出不是 JSON"),
        "metric_definition_missing": notice.count(
            "问题要求给出评价指标的定义，但所引证据未给出该指标的定义或计算方式"
        ),
    }
    retained_invalid = sorted(
        {match.group(0) for match in _INLINE_ID.finditer(answer_text)} - valid_result_ids
    )
    has_warning = any(marker in notice for marker in _WARNING_MARKERS)
    return {
        "notice": notice or None,
        "has_warning": has_warning,
        "warning_counts": warning_counts,
        "downgraded_to_refusal": status == "insufficient_evidence"
        and answer_text.strip() == _REFUSAL,
        "retained_invalid_inline_ids": retained_invalid,
    }


def _retrieval_summary(
    observation: dict | None, gold_chunk_ids: list[str]
) -> dict:
    raw_results = list((observation or {}).get("retrieval_results") or [])
    compact: list[dict] = []
    for rank, item in enumerate(raw_results, start=1):
        metadata = item.get("metadata") or {}
        compact.append(
            {
                "rank": rank,
                "result_id": item.get("result_id"),
                "chunk_id": item.get("chunk_id"),
                "source_type": item.get("source_type"),
                "score": item.get("score"),
                "section": metadata.get("section"),
                "page": metadata.get("page"),
            }
        )
    chunk_ids = [
        str(item.get("chunk_id"))
        for item in raw_results
        if item.get("chunk_id") is not None
    ]
    gold_ranks = {
        gold_id: (chunk_ids.index(gold_id) + 1 if gold_id in chunk_ids else None)
        for gold_id in gold_chunk_ids
    }
    hits = [gold_id for gold_id in gold_chunk_ids if gold_id in chunk_ids]
    missing = [gold_id for gold_id in gold_chunk_ids if gold_id not in chunk_ids]
    timings = (observation or {}).get("timings") or {}
    return {
        "retrieved": compact,
        "retrieved_chunk_ids": chunk_ids,
        "retrieved_result_ids": [
            str(item.get("result_id"))
            for item in raw_results
            if item.get("result_id") is not None
        ],
        "gold_chunk_ids": list(gold_chunk_ids),
        "gold_hit_at_5": {
            "hits": hits,
            "missing": missing,
            "hit_count": len(hits),
            "total": len(gold_chunk_ids),
        },
        "gold_ranks": gold_ranks,
        "timings": {
            key: round(float(value), 4)
            for key, value in timings.items()
            if isinstance(value, (int, float))
        },
    }


def summarize_diagnostic(
    gold_items: list[dict],
    tasks: list[dict],
    batch_payload: dict,
    *,
    s24_reference: dict[str, dict] | None = None,
    attempts_by_task: dict[str, list[dict]] | None = None,
    retrieval_by_task: dict[str, dict] | None = None,
    run_parameters: dict | None = None,
) -> dict:
    """纯函数汇总：完成情况、请求账本、检索命中、引用校验与机械关键词覆盖。"""

    results = batch_payload.get("results") or {}
    item_by_id = {item["id"]: item for item in gold_items}
    s24_reference = s24_reference or {}
    retrieval_by_task = retrieval_by_task or {}

    status_counts = {"answered": 0, "insufficient_evidence": 0, "error": 0, "pending": 0}
    failure_category_counts: Counter[str] = Counter()
    per_question: list[dict] = []
    pending: list[str] = []
    retrieval_hits_total = 0
    retrieval_gold_total = 0
    questions_with_retrieval = 0
    questions_any_gold_hit = 0
    questions_all_gold_hit = 0
    s24_fact_hits = 0
    s24_fact_total = 0
    s24_questions = 0

    for task in tasks:
        task_id = task["task_id"]
        item = item_by_id.get(task_id, {})
        record = results.get(task_id)
        gold_chunk_ids = [str(value) for value in item.get("gold_chunk_ids") or []]
        if not isinstance(record, dict):
            status = "pending"
            pending.append(task_id)
            record = None
        else:
            status = str(record.get("status") or "error")
            if status not in {"answered", "insufficient_evidence", "error"}:
                status = "error"
            category = record.get("failure_category")
            if category and category != "none":
                failure_category_counts[str(category)] += 1
        status_counts[status] += 1

        answer_text = str((record or {}).get("answer") or "")
        citations = list((record or {}).get("citations") or [])
        evidence_ids = list((record or {}).get("evidence_ids") or [])
        observation = retrieval_by_task.get(task_id)
        retrieval = _retrieval_summary(observation, gold_chunk_ids)
        if observation is not None:
            questions_with_retrieval += 1
            hits = retrieval["gold_hit_at_5"]["hit_count"]
            retrieval_hits_total += hits
            retrieval_gold_total += len(gold_chunk_ids)
            if hits > 0:
                questions_any_gold_hit += 1
            if gold_chunk_ids and hits == len(gold_chunk_ids):
                questions_all_gold_hit += 1
        valid_result_ids = set(retrieval["retrieved_result_ids"]) or set(evidence_ids)

        attempt_events = list((attempts_by_task or {}).get(task_id, []))
        probe_id = None
        if task_id.startswith("s24:"):
            probe_id = str(item.get("source_id") or task_id.split(":", 1)[1])
        coverage = None
        gold_not_in_index: list[str] = []
        if probe_id and probe_id in s24_reference:
            facts = list(s24_reference[probe_id].get("gold_facts") or [])
            coverage = mechanical_keyword_coverage(answer_text, facts)
            coverage["probe_id"] = probe_id
            s24_fact_hits += coverage["present_count"]
            s24_fact_total += coverage["total"]
            s24_questions += 1
            gold_not_in_index = list(s24_reference[probe_id].get("not_in_index") or [])

        validation = _validation_summary(
            record,
            status=status,
            answer_text=answer_text,
            valid_result_ids=valid_result_ids,
        )
        per_question.append(
            {
                "task_id": task_id,
                "question": task["question"],
                "paper_id": task.get("paper_id"),
                "mode": task.get("mode"),
                "top_k": task.get("top_k"),
                "origin": item.get("origin"),
                "status": status,
                "failure_category": (record or {}).get("failure_category")
                if record and (record or {}).get("failure_category") != "none"
                else None,
                "failure_reason": (record or {}).get("failure_reason"),
                "llm_status": (record or {}).get("llm_status"),
                "llm_attempts": int((record or {}).get("llm_attempts") or 0),
                "llm_latency_ms": int((record or {}).get("llm_latency_ms") or 0),
                "cache_hit": bool((record or {}).get("cache_hit")),
                "elapsed_s": (record or {}).get("elapsed_s"),
                "finished_at": (record or {}).get("finished_at"),
                "answer": (record or {}).get("answer"),
                "evidence_ids": evidence_ids,
                "citations": citations,
                "citation_count": len(citations),
                "attempt_statuses": [event.get("status") for event in attempt_events]
                if attempt_events
                else ([(record or {}).get("llm_status")] if (record or {}).get("llm_attempts") else []),
                "validation": validation,
                "retrieval": retrieval,
                "gold_not_in_index": gold_not_in_index,
                "mechanical_keyword_coverage": coverage,
                "requires_human_review": True,
                "human_review_note": (
                    "s24 题有 gold_facts，仅可作机械关键词覆盖辅助，不能替代人工确认；"
                    "请核对答案原文、引用与证据。"
                    if probe_id
                    else "本题无参考答案，需人工核对答案原文、引用与证据。"
                ),
            }
        )

    run_history = []
    for run in batch_payload.get("run_history") or []:
        if not isinstance(run, dict):
            continue
        run_history.append(
            {
                "started_at": run.get("started_at"),
                "finished_at": run.get("finished_at"),
                "processed": list(run.get("processed") or []),
                "skipped": list(run.get("skipped") or []),
                "attempts_used": run.get("attempts_used", 0),
                "stop_reason": run.get("stop_reason"),
                "budget": run.get("budget"),
                "interval_seconds": run.get("interval_seconds"),
                "max_consecutive_rate_limited": run.get(
                    "max_consecutive_rate_limited"
                ),
            }
        )
    last_run = batch_payload.get("last_run") or {}
    ledger = _attempt_ledger_summary(tasks, results, attempts_by_task)
    warnings_count = sum(
        1 for item in per_question if item["validation"]["has_warning"]
    )
    downgraded_count = sum(
        1 for item in per_question if item["validation"]["downgraded_to_refusal"]
    )
    sentences_deleted_total = sum(
        item["validation"]["warning_counts"]["sentences_deleted"]
        for item in per_question
    )
    invalid_retained_total = sum(
        len(item["validation"]["retained_invalid_inline_ids"])
        for item in per_question
    )

    return {
        "schema": DIAGNOSTIC_SCHEMA,
        "paper_id": DEFAULT_PAPER_ID if tasks and tasks[0].get("paper_id") == DEFAULT_PAPER_ID else (tasks[0].get("paper_id") if tasks else None),
        "split": DEFAULT_SPLIT,
        "sample_size": len(tasks),
        "gold_verified_count": sum(1 for item in gold_items if item.get("verified")),
        "run_parameters": dict(run_parameters or {}),
        "completion": {
            "total": len(tasks),
            "answered": status_counts["answered"],
            "insufficient_evidence": status_counts["insufficient_evidence"],
            "error": status_counts["error"],
            "pending": status_counts["pending"],
            "processed_count": len(results),
            "pending_task_ids": pending,
            "failure_category_counts": dict(failure_category_counts),
            "last_run": {
                "processed": list(last_run.get("processed") or []),
                "skipped": list(last_run.get("skipped") or []),
                "attempts_used": last_run.get("attempts_used", 0),
                "stop_reason": last_run.get("stop_reason"),
            },
            "stop_reasons": [run["stop_reason"] for run in run_history],
            "consecutive_rate_limit_stop_observed": any(
                run["stop_reason"] == "rate_limited" for run in run_history
            ),
            "run_history": run_history,
        },
        "request_ledger": ledger,
        "retrieval_diagnostics": {
            "questions_with_retrieval": questions_with_retrieval,
            "gold_chunk_hits_at_5_total": retrieval_hits_total,
            "gold_chunks_total": retrieval_gold_total,
            "questions_with_any_gold_hit": questions_any_gold_hit,
            "questions_with_all_gold_hit": questions_all_gold_hit,
        },
        "citation_validation": {
            "questions_with_warning": warnings_count,
            "sentences_deleted_total": sentences_deleted_total,
            "downgraded_to_refusal_questions": downgraded_count,
            "retained_invalid_inline_id_total": invalid_retained_total,
        },
        "mechanical_keyword_coverage": {
            "label": "机械关键词覆盖（非正确答案/准确率）",
            "s24_questions": s24_questions,
            "fact_hits": s24_fact_hits,
            "fact_total": s24_fact_total,
            "ratio": round(s24_fact_hits / s24_fact_total, 4)
            if s24_fact_total
            else None,
            "note": "只检查 s24_gold 的 gold_facts 是否机械出现在答案中，不能称为正确率或人工确认。",
        },
        "limitations": {
            "gold_verified": False,
            "single_paper": "P002",
            "diagnostic_only_not_official_accuracy": True,
            "graph_not_used": True,
            "neo4j_not_connected": True,
            "hybrid_kg_not_run": True,
        },
        "per_question": per_question,
    }
