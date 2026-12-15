"""可恢复批处理入口：逐题落盘、只重跑失败题、受请求预算与限流熔断约束。

用法：
    python scripts/run_batch_qa.py --tasks tasks.json --output storage/batch/p002.json
    python scripts/run_batch_qa.py --tasks tasks.json           # 复用已有结果，只重跑失败题

任务文件格式：
    {"tasks": [{"task_id": "Q1", "question": "...", "paper_id": "P002",
                "mode": "hybrid", "top_k": 5}]}
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.pipeline.batch_runner import load_tasks, resolve_output_path, run_batch
from src.pipeline.qa_pipeline import build_runtime


def main() -> int:
    parser = argparse.ArgumentParser(description="可恢复批处理问答（串行 + 请求预算）")
    parser.add_argument("--tasks", required=True, help="任务 JSON 文件")
    parser.add_argument("--output", default=None, help="结果 JSON 路径（默认取配置 batch.output_path）")
    parser.add_argument("--cache-path", default=None, help="覆盖 LLM 响应缓存路径（验收用独立空缓存）")
    parser.add_argument("--max-requests", type=int, default=None, help="本次运行最多模型尝试次数")
    parser.add_argument("--interval", type=float, default=None, help="题间隔秒数")
    parser.add_argument(
        "--max-consecutive-rate-limited",
        type=int,
        default=None,
        help="连续多少题 429 后停止",
    )
    args = parser.parse_args()

    settings = load_config()
    if args.cache_path:
        settings.cache.llm_responses_path = args.cache_path
    if args.max_requests is not None:
        if args.max_requests <= 0:
            parser.error("--max-requests 必须大于 0")
        settings.batch.max_requests_per_run = args.max_requests
    if args.interval is not None:
        if args.interval < 0:
            parser.error("--interval 不能为负")
        settings.batch.interval_seconds = args.interval
    if args.max_consecutive_rate_limited is not None:
        if args.max_consecutive_rate_limited <= 0:
            parser.error("--max-consecutive-rate-limited 必须大于 0")
        settings.batch.max_consecutive_rate_limited = args.max_consecutive_rate_limited

    tasks = load_tasks(args.tasks)
    output_path = resolve_output_path(args.output, settings.batch)
    runtime = build_runtime(settings)
    data = run_batch(tasks, runtime, output_path, config=settings.batch)

    run = data.get("last_run", {})
    results = data.get("results", {})
    categories = Counter(
        record.get("failure_category", "unknown")
        for record in results.values()
        if record.get("failure_category") != "none"
    )
    ok = sum(1 for record in results.values() if record.get("status") in {"answered", "insufficient_evidence"})
    print(
        json.dumps(
            {
                "output": str(output_path),
                "total": len(tasks),
                "ok": ok,
                "failed": sum(categories.values()),
                "failure_categories": dict(categories),
                "processed": run.get("processed", []),
                "skipped": run.get("skipped", []),
                "attempts_used": run.get("attempts_used", 0),
                "stop_reason": run.get("stop_reason"),
                "pending": [t.task_id for t in tasks if t.task_id not in results],
            },
            ensure_ascii=False,
            indent=1,
        )
    )
    if run.get("stop_reason") == "rate_limited":
        return 2
    if any(categories.values()) or run.get("stop_reason") == "request_budget_exhausted":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
