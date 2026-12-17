"""阶段 D：P002 12 道 dev 题端到端诊断评测入口（复用现有批处理与问答链）。

用法：
    # 只生成固定任务文件（离线，不构造运行时、不调用模型）
    python scripts/eval_answer_diagnostic.py --tasks-only \
        --tasks storage/logs/phase_d_p002_tasks.json

    # 真实运行/断点续跑（只补跑缺失或失败题；默认参数见下）
    python scripts/eval_answer_diagnostic.py \
        --tasks storage/logs/phase_d_p002_tasks.json \
        --output storage/logs/phase_d_p002_diag.json \
        --cache-path storage/cache/llm_responses_phase_d_p002.json \
        --summary-path storage/logs/phase_d_p002_summary.json \
        --attempts-log storage/logs/phase_d_p002_attempts.json \
        --retrieval-log storage/logs/phase_d_p002_retrieval.json

本脚本不修改 config.yaml；所有一次性运行参数只在当前进程内覆盖。
原始结果、缓存、任务与观测日志都位于 Git 忽略的 storage/ 下，不入库。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.evaluation.answer_diagnostic import (
    DEFAULT_ATTEMPTS_LOG_PATH,
    DEFAULT_CACHE_PATH,
    DEFAULT_GOLD_PATH,
    DEFAULT_INTERVAL_SECONDS,
    DEFAULT_MAX_CONSECUTIVE_RATE_LIMITED,
    DEFAULT_MAX_REQUESTS,
    DEFAULT_MODE,
    DEFAULT_OUTPUT_PATH,
    DEFAULT_PAPER_ID,
    DEFAULT_RETRIEVAL_LOG_PATH,
    DEFAULT_S24_GOLD_PATH,
    DEFAULT_SPLIT,
    DEFAULT_SUMMARY_PATH,
    DEFAULT_TASKS_PATH,
    DEFAULT_TOP_K,
    EXPECTED_SAMPLE_SIZE,
    OfflineReplayCacheMiss,
    OfflineReplayLLM,
    RecordingLLM,
    RecordingRuntime,
    build_tasks,
    load_s24_reference,
    map_attempt_events_to_tasks,
    map_retrieval_observations_to_tasks,
    select_diagnostic_items,
    summarize_diagnostic,
)
from src.generation.llm_client import OpenAICompatibleLLM
from src.generation.prompt_builder import PROMPT_VERSION
from src.pipeline.batch_runner import load_tasks, run_batch
from src.pipeline.qa_pipeline import build_runtime

GOLD_PATH = DEFAULT_GOLD_PATH
S24_GOLD_PATH = DEFAULT_S24_GOLD_PATH
TASKS_PATH = DEFAULT_TASKS_PATH
OUTPUT_PATH = DEFAULT_OUTPUT_PATH
CACHE_PATH = DEFAULT_CACHE_PATH
SUMMARY_PATH = DEFAULT_SUMMARY_PATH
ATTEMPTS_LOG_PATH = DEFAULT_ATTEMPTS_LOG_PATH
RETRIEVAL_LOG_PATH = DEFAULT_RETRIEVAL_LOG_PATH


def _resolve(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def _display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT).as_posix())
    except ValueError:
        return str(path)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _load_gold_items(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise SystemExit(f"gold 文件格式无法识别: {path}")
    return items


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", default=GOLD_PATH)
    parser.add_argument("--s24-gold", default=S24_GOLD_PATH)
    parser.add_argument("--paper-id", default=DEFAULT_PAPER_ID)
    parser.add_argument("--split", default=DEFAULT_SPLIT)
    parser.add_argument("--tasks", default=TASKS_PATH)
    parser.add_argument("--output", default=OUTPUT_PATH)
    parser.add_argument("--cache-path", default=CACHE_PATH)
    parser.add_argument("--summary-path", default=SUMMARY_PATH)
    parser.add_argument("--attempts-log", default=ATTEMPTS_LOG_PATH)
    parser.add_argument("--retrieval-log", default=RETRIEVAL_LOG_PATH)
    parser.add_argument("--mode", default=DEFAULT_MODE, choices=[DEFAULT_MODE])
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--max-requests", type=int, default=DEFAULT_MAX_REQUESTS)
    parser.add_argument(
        "--max-consecutive-rate-limited",
        type=int,
        default=DEFAULT_MAX_CONSECUTIVE_RATE_LIMITED,
    )
    parser.add_argument(
        "--interval", type=float, default=DEFAULT_INTERVAL_SECONDS
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=None,
        help="仅本次运行临时覆盖单次模型请求超时（如 120）；不修改 config.yaml",
    )
    parser.add_argument(
        "--tasks-only",
        action="store_true",
        help="只生成固定任务文件并退出（不加载模型/不调用在线 API）",
    )
    parser.add_argument(
        "--offline-replay",
        action="store_true",
        help=(
            "只允许命中缓存文件：使用不联网的占位模型，任一缓存未命中立即中止；"
            "缓存文件不存在时直接退出"
        ),
    )
    args = parser.parse_args()

    if args.top_k <= 0:
        parser.error("--top-k 必须大于 0")
    if args.max_requests <= 0:
        parser.error("--max-requests 必须大于 0")
    if args.max_consecutive_rate_limited <= 0:
        parser.error("--max-consecutive-rate-limited 必须大于 0")
    if args.interval < 0:
        parser.error("--interval 不能为负")
    if args.timeout_seconds is not None and args.timeout_seconds <= 0:
        parser.error("--timeout-seconds 必须大于 0")

    gold_path = _resolve(args.gold)
    s24_path = _resolve(args.s24_gold)
    tasks_path = _resolve(args.tasks)
    output_path = _resolve(args.output)
    cache_path = _resolve(args.cache_path)
    summary_path = _resolve(args.summary_path)
    attempts_path = _resolve(args.attempts_log)
    retrieval_path = _resolve(args.retrieval_log)

    items = _load_gold_items(gold_path)
    try:
        selected = select_diagnostic_items(
            items,
            paper_id=args.paper_id,
            split=args.split,
            expected_count=EXPECTED_SAMPLE_SIZE,
        )
    except ValueError as exc:
        print(f"FIXED_SAMPLE_ERROR: {exc}", file=sys.stderr)
        return 3
    tasks = build_tasks(
        selected,
        paper_id=args.paper_id,
        mode=args.mode,
        top_k=args.top_k,
    )
    tasks_payload = {
        "paper_id": args.paper_id,
        "split": args.split,
        "mode": args.mode,
        "top_k": args.top_k,
        "selection": (
            f"{_display(gold_path)} paper_id={args.paper_id} split={args.split} "
            "原文件顺序，固定数量不可临时增删"
        ),
        "expected_count": EXPECTED_SAMPLE_SIZE,
        "generated_at": _now_iso(),
        "tasks": tasks,
    }
    _write_json(tasks_path, tasks_payload)

    if args.tasks_only:
        print(
            "PHASE_D_TASKS_READY "
            f"paper={args.paper_id} split={args.split} count={len(tasks)} "
            f"mode={args.mode} top_k={args.top_k} tasks={_display(tasks_path)}"
        )
        return 0

    loaded_tasks = load_tasks(tasks_path)
    if len(loaded_tasks) != EXPECTED_SAMPLE_SIZE:
        print("FIXED_SAMPLE_ERROR: 任务文件题数与预期不一致", file=sys.stderr)
        return 3

    if args.offline_replay and not cache_path.is_file():
        print(
            f"OFFLINE_REPLAY_CACHE_MISSING: 离线回放缓存文件不存在: {_display(cache_path)}",
            file=sys.stderr,
        )
        return 4

    settings = load_config()
    settings.cache.llm_responses_path = str(cache_path)
    settings.batch.max_requests_per_run = args.max_requests
    settings.batch.max_consecutive_rate_limited = args.max_consecutive_rate_limited
    settings.batch.interval_seconds = 0.0 if args.offline_replay else args.interval
    settings.batch.max_concurrency = 1
    if args.timeout_seconds is not None:
        settings.llm.timeout_seconds = args.timeout_seconds

    if args.offline_replay:
        base_llm = OfflineReplayLLM()
    else:
        base_llm = OpenAICompatibleLLM(
            api_key=settings.llm.api_key,
            base_url=settings.llm.base_url,
            model_name=settings.llm.model_name,
            temperature=settings.llm.temperature,
            max_tokens=settings.llm.max_tokens,
            timeout_seconds=settings.llm.timeout_seconds,
        )
    recording_llm = RecordingLLM(base_llm)
    runtime = build_runtime(settings=settings, llm=recording_llm)

    existing_attempts = _read_json(attempts_path, {})
    if not isinstance(existing_attempts, dict):
        existing_attempts = {}
    existing_retrieval = _read_json(retrieval_path, {})
    if not isinstance(existing_retrieval, dict):
        existing_retrieval = {}
    merged_attempts: dict[str, Any] = {key: list(value) if isinstance(value, list) else value for key, value in existing_attempts.items()}
    merged_retrieval: dict[str, Any] = dict(existing_retrieval)
    flushed_event_count = 0

    def _flush_task_observation(question: str, observation: dict) -> None:
        nonlocal flushed_event_count
        new_events = recording_llm.events[flushed_event_count:]
        if new_events:
            mapped_events = map_attempt_events_to_tasks(new_events, tasks)
            for task_id, events in mapped_events.items():
                merged_attempts[task_id] = [
                    *list(merged_attempts.get(task_id) or []),
                    *events,
                ]
            flushed_event_count = len(recording_llm.events)
            _write_json(attempts_path, merged_attempts)
        mapped_observation = map_retrieval_observations_to_tasks(
            {question: observation}, tasks
        )
        if mapped_observation:
            merged_retrieval.update(mapped_observation)
            _write_json(retrieval_path, merged_retrieval)

    recording_runtime = RecordingRuntime(
        runtime, on_observation=_flush_task_observation
    )

    run_parameters = {
        "execution_mode": "offline_cache_replay" if args.offline_replay else "live_api",
        "live_api_calls_allowed": not args.offline_replay,
        "mode": args.mode,
        "top_k": args.top_k,
        "config_default_mode": settings.retrieval.default_mode,
        "max_concurrency": settings.batch.max_concurrency,
        "max_requests_per_run": settings.batch.max_requests_per_run,
        "max_consecutive_rate_limited": settings.batch.max_consecutive_rate_limited,
        "interval_seconds": settings.batch.interval_seconds,
        "llm_model_name": settings.llm.model_name,
        "llm_timeout_seconds": settings.llm.timeout_seconds,
        "llm_max_retries": settings.llm.max_retries,
        "llm_retry_base_delay": settings.llm.retry_base_delay,
        "llm_retry_max_delay": settings.llm.retry_max_delay,
        "llm_truncation_retry_max_tokens": settings.llm.truncation_retry_max_tokens,
        "prompt_version": PROMPT_VERSION,
        "embedding_provider": settings.embedding.provider,
        "embedding_model_name": settings.embedding.model_name,
        "rerank_enabled": settings.retrieval.rerank.enabled,
        "rerank_model_path": settings.retrieval.rerank.model_path,
        "cache_path": _display(cache_path),
        "tasks_path": _display(tasks_path),
        "output_path": _display(output_path),
        "summary_path": _display(summary_path),
        "attempts_log": _display(attempts_path),
        "retrieval_log": _display(retrieval_path),
    }

    try:
        batch_payload = run_batch(
            loaded_tasks,
            recording_runtime,
            output_path,
            config=settings.batch,
        )
    except OfflineReplayCacheMiss as exc:
        print(f"OFFLINE_REPLAY_CACHE_MISS: {exc}", file=sys.stderr)
        return 4

    # 正常情况下每题结束后已即时落盘；这里兜底写入尚未刷新的尾事件。
    _flush_task_observation("", {"retrieval_results": [], "timings": {}})

    s24_reference = load_s24_reference(s24_path) if s24_path.is_file() else {}
    summary = summarize_diagnostic(
        selected,
        tasks,
        batch_payload,
        s24_reference=s24_reference,
        attempts_by_task=merged_attempts,
        retrieval_by_task=merged_retrieval,
        run_parameters=run_parameters,
    )
    summary["generated_at"] = _now_iso()
    _write_json(summary_path, summary)

    completion = summary["completion"]
    ledger = summary["request_ledger"]
    print(
        "PHASE_D_DIAG_COMPLETE "
        f"total={completion['total']} answered={completion['answered']} "
        f"insufficient={completion['insufficient_evidence']} "
        f"error={completion['error']} pending={completion['pending']} "
        f"attempts={ledger['attempts_total']} "
        f"status_counts={ledger['attempt_status_counts']} "
        f"retries={ledger['retries']} cache_hits={ledger['cache_hits']} "
        f"stop_reason={completion['last_run']['stop_reason']} "
        f"output={_display(output_path)} summary={_display(summary_path)}"
    )
    if completion["pending_task_ids"]:
        print(f"pending_task_ids={completion['pending_task_ids']}")
    last_stop = completion["last_run"]["stop_reason"]
    if last_stop == "rate_limited":
        return 2
    if completion["pending"] or completion["error"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
