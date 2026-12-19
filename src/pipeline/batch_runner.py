"""可恢复批处理：逐题落盘、只重跑失败题、请求预算与串行限制。

三条边界：

1. **结果可恢复**：每答完一题就原子写回结果文件；已完成（answered /
   insufficient_evidence）的题下次跳过，只重跑失败或未完成的题，不重复打包。
2. **预算硬约束**：单次运行最多消耗 ``max_requests_per_run`` 次模型 HTTP 尝试；
   连续 ``max_consecutive_rate_limited`` 题 429 立即停止，不空转消耗额度。
3. **失败分类**：服务端限流（429）、超时、空正文、认证/配置、检索异常分别归类，
   与「模型答错/拒答」区分开；失败结果不写入 LLM 响应缓存。
"""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from pydantic import BaseModel, Field

from src.config.settings import BatchConfig
from src.generation.llm_channel import scrub
from src.generation.prompt_builder import PROMPT_VERSION
from src.logging_utils import get_logger
from src.paths import resolve_project_path
from src.schemas.answer import AnswerResult, AnswerStatus

logger = get_logger("pipeline.batch")

BATCH_SCHEMA_VERSION = 1
SUCCESS_STATUSES = {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT}

_FAILURE_BY_LLM_STATUS = {
    "rate_limited": "server_rate_limited",
    "timeout": "server_timeout",
    "empty_response": "model_empty_response",
    "truncated": "model_truncated",
    "response_invalid": "model_response_invalid",
    "auth_failed": "auth_failed",
    "not_configured": "not_configured",
    "network_error": "network_error",
    "server_error": "server_error",
    "unknown_error": "retrieval_or_unknown",
}


class BatchTask(BaseModel):
    task_id: str
    question: str
    paper_id: str | None = "P002"
    mode: str = "hybrid"
    top_k: int = Field(default=5, gt=0)


def classify_failure(status: str, runtime: Any) -> str:
    """把结果状态/通道状态归成可汇报的失败类别；成功返回 ``none``。"""

    if status in SUCCESS_STATUSES:
        return "none"
    llm_status = getattr(runtime, "llm_status", None) if runtime is not None else None
    if llm_status in _FAILURE_BY_LLM_STATUS:
        return _FAILURE_BY_LLM_STATUS[llm_status]
    return "retrieval_or_unknown"


def load_tasks(path: str | Path) -> list[BatchTask]:
    """读取任务文件：``{"tasks": [...]}`` 或直接数组。"""

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw.get("tasks") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("任务文件必须是 {tasks: [...]} 或数组")
    tasks: list[BatchTask] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        task = BatchTask.model_validate(item)
        if task.task_id in seen:
            raise ValueError(f"任务 id 重复: {task.task_id}")
        if not task.question.strip():
            raise ValueError(f"第 {index} 题 question 为空")
        seen.add(task.task_id)
        tasks.append(task)
    return tasks


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write(path: Path, data: dict) -> None:
    """Same-directory atomic JSON write with unique temp name and Windows retries.

    Retries only filesystem persistence (flush/fsync/replace). Callers must not
    re-run business work such as ``runtime.answer_question`` because of these waits.
    On replace failure the existing target file is left intact (no delete-then-rename).
    Only the temp file created by this call is cleaned up.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}")
    max_attempts = 8
    delay = 0.05
    max_total_wait = 2.0
    waited = 0.0
    last_err: BaseException | None = None
    try:
        with tmp.open("wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(max_attempts):
            try:
                os.replace(tmp, path)
                tmp = None  # ownership transferred
                return
            except PermissionError as exc:
                last_err = exc
            except OSError as exc:
                winerr = getattr(exc, "winerror", None)
                # 5 = access denied, 32 = sharing violation (Windows)
                if winerr in (5, 32) or getattr(exc, "errno", None) in (13, 11):
                    last_err = exc
                else:
                    raise
            if attempt + 1 >= max_attempts or (waited + delay) > max_total_wait:
                break
            time.sleep(delay)
            waited += delay
            delay = min(delay * 2.0, 0.4)
        assert last_err is not None
        raise last_err
    finally:
        if tmp is not None:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass


def _task_signature(task: BatchTask) -> dict:
    return {
        "question": task.question,
        "paper_id": task.paper_id,
        "mode": task.mode,
        "top_k": task.top_k,
    }


def _result_record(task: BatchTask, result: AnswerResult, elapsed_s: float) -> dict:
    runtime = result.runtime
    category = classify_failure(result.status, runtime)
    return {
        "task_id": task.task_id,
        **{key: value for key, value in _task_signature(task).items()},
        "status": result.status,
        "answer": result.answer,
        "evidence_ids": list(result.evidence_ids),
        "citations": list(result.citations),
        "notice": result.notice,
        "runtime": runtime.model_dump(mode="json") if runtime is not None else None,
        "llm_status": getattr(runtime, "llm_status", None),
        "llm_attempts": getattr(runtime, "llm_attempts", 0) or 0,
        "llm_latency_ms": getattr(runtime, "llm_latency_ms", 0) or 0,
        "cache_hit": bool(getattr(runtime, "cache_hit", False)),
        "failure_category": category,
        "failure_reason": getattr(runtime, "failure_reason", None) if category != "none" else None,
        "elapsed_s": round(elapsed_s, 2),
        "finished_at": _now_iso(),
    }


def _error_record(task: BatchTask, reason: str, elapsed_s: float) -> dict:
    return {
        "task_id": task.task_id,
        **{key: value for key, value in _task_signature(task).items()},
        "status": AnswerStatus.ERROR,
        "answer": "批处理执行异常，本题未完成。",
        "evidence_ids": [],
        "citations": [],
        "notice": reason,
        "runtime": None,
        "llm_status": None,
        "llm_attempts": 0,
        "llm_latency_ms": 0,
        "cache_hit": False,
        "failure_category": "runner_exception",
        "failure_reason": reason,
        "elapsed_s": round(elapsed_s, 2),
        "finished_at": _now_iso(),
    }


def run_batch(
    tasks: Iterable[BatchTask],
    runtime: Any,
    output_path: str | Path,
    *,
    config: BatchConfig | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """串行执行任务并落盘；返回最新结果快照。

    ``runtime`` 只需提供 ``answer_question(question, mode=..., top_k=..., paper_id=...)``。
    """

    cfg = config or BatchConfig()
    if cfg.max_concurrency != 1:
        raise ValueError("批处理只支持串行（max_concurrency=1），拒绝并发调用模型。")
    path = Path(output_path)
    task_list = list(tasks)
    data = _load_or_init(path, runtime)
    for task in task_list:
        signature = _task_signature(task)
        previous = data["tasks"].get(task.task_id)
        if previous is not None and previous != signature:
            raise ValueError(
                f"任务 {task.task_id} 与已有结果文件中的题干/参数不一致，拒绝混写；请换输出路径。"
            )
        data["tasks"][task.task_id] = signature

    pending = [
        task
        for task in task_list
        if not (
            isinstance(data["results"].get(task.task_id), dict)
            and data["results"][task.task_id].get("status") in SUCCESS_STATUSES
        )
    ]
    run_entry: dict[str, Any] = {
        "started_at": _now_iso(),
        "finished_at": None,
        "processed": [],
        "skipped": [task.task_id for task in task_list if task not in pending],
        "attempts_used": 0,
        "stop_reason": None,
        "budget": cfg.max_requests_per_run,
        "interval_seconds": cfg.interval_seconds,
        "max_consecutive_rate_limited": cfg.max_consecutive_rate_limited,
    }
    data["run_history"].append(run_entry)
    _atomic_write(path, data)

    attempts_used = 0
    consecutive_rate_limited = 0
    for index, task in enumerate(pending):
        if attempts_used >= cfg.max_requests_per_run:
            run_entry["stop_reason"] = "request_budget_exhausted"
            break
        started = time.monotonic()
        try:
            result = runtime.answer_question(
                task.question,
                mode=task.mode,
                top_k=task.top_k,
                paper_id=task.paper_id,
            )
            record = _result_record(task, result, time.monotonic() - started)
        except Exception as exc:  # noqa: BLE001 — 单题异常不拖垮整批，保留已成功结果
            record = _error_record(task, scrub(str(exc)) or type(exc).__name__, time.monotonic() - started)
            logger.warning("batch task %s raised %s", task.task_id, type(exc).__name__)
        attempts_used += int(record.get("llm_attempts") or 0)
        run_entry["attempts_used"] = attempts_used
        data["results"][task.task_id] = record
        run_entry["processed"].append(task.task_id)
        _atomic_write(path, data)
        if record["failure_category"] == "server_rate_limited":
            consecutive_rate_limited += 1
            if consecutive_rate_limited >= cfg.max_consecutive_rate_limited:
                run_entry["stop_reason"] = "rate_limited"
                run_entry["finished_at"] = _now_iso()
                _atomic_write(path, data)
                break
        else:
            consecutive_rate_limited = 0
        if cfg.interval_seconds > 0 and index < len(pending) - 1:
            sleep(cfg.interval_seconds)

    if run_entry["finished_at"] is None:
        run_entry["finished_at"] = _now_iso()
        if run_entry["stop_reason"] is None:
            run_entry["stop_reason"] = "completed"
    data["last_run"] = run_entry
    _atomic_write(path, data)
    return data


def _load_or_init(path: Path, runtime: Any) -> dict:
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema") != BATCH_SCHEMA_VERSION:
            raise ValueError(f"结果文件 schema 不兼容: {path}")
        data.setdefault("results", {})
        data.setdefault("tasks", {})
        data.setdefault("run_history", [])
        return data
    settings = getattr(runtime, "settings", None)
    return {
        "schema": BATCH_SCHEMA_VERSION,
        "prompt_version": PROMPT_VERSION,
        "model_name": getattr(getattr(settings, "llm", None), "model_name", None),
        "created_at": _now_iso(),
        "tasks": {},
        "results": {},
        "run_history": [],
    }


def resolve_output_path(value: str | None, config: BatchConfig | None = None) -> Path:
    cfg = config or BatchConfig()
    return resolve_project_path(value or cfg.output_path)
