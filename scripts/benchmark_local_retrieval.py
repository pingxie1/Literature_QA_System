"""阶段 F：P002 dev 固定 12 题本地检索离线基准（不调用真实 LLM）。

每次只用一组候选参数运行固定 12 题（mode=hybrid、top_k=5、paper_id=P002），
记录每题分项耗时、top5 chunk 与 gold 命中情况，供受控延迟实验对照。

用法示例：
    python scripts/benchmark_local_retrieval.py \
        --label baseline \
        --output storage/logs/phase_f_local_retrieval_baseline.json
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.evaluation.answer_diagnostic import (
    DEFAULT_GOLD_PATH,
    DEFAULT_PAPER_ID,
    DEFAULT_SPLIT,
    EXPECTED_SAMPLE_SIZE,
    select_diagnostic_items,
)
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.reranker import BaseReranker

MODE = "hybrid"
TOP_K = 5
SCHEMA = "phase_f_local_retrieval_v1"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _resolve(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def _display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT).as_posix())
    except ValueError:
        return str(path)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def select_fixed_questions(gold_path: Path) -> list[dict]:
    """复用阶段 D/E 的固定 12 题选择逻辑，保证样本顺序与范围完全一致。"""

    raw = json.loads(gold_path.read_text(encoding="utf-8"))
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise SystemExit(f"gold 文件格式无法识别: {gold_path}")
    return select_diagnostic_items(
        items,
        paper_id=DEFAULT_PAPER_ID,
        split=DEFAULT_SPLIT,
        expected_count=EXPECTED_SAMPLE_SIZE,
    )


def summarize_questions(rows: list[dict], timings_keys: tuple[str, ...]) -> dict:
    """纯函数汇总：平均分项/总耗时、gold top5 命中与逐题命中。"""

    total_questions = len(rows)
    mean_timings: dict[str, float] = {}
    for key in timings_keys:
        values = [float((row.get("timings") or {}).get(key, 0.0)) for row in rows]
        mean_timings[key] = round(sum(values) / total_questions, 4) if total_questions else 0.0
    mean_total = round(
        sum(float((row.get("timings") or {}).get("total", 0.0)) for row in rows)
        / total_questions,
        4,
    ) if total_questions else 0.0
    gold_hits = sum(int(row["gold_hit_at_5"]["hit_count"]) for row in rows)
    gold_total = sum(int(row["gold_hit_at_5"]["total"]) for row in rows)
    any_hit = sum(1 for row in rows if row["gold_hit_at_5"]["hit_count"] > 0)
    all_hit = sum(
        1
        for row in rows
        if row["gold_hit_at_5"]["total"] > 0
        and row["gold_hit_at_5"]["hit_count"] == row["gold_hit_at_5"]["total"]
    )
    return {
        "total_questions": total_questions,
        "mean_timings": mean_timings,
        "mean_total_s": mean_total,
        "gold_hit_at_5": {
            "hits": gold_hits,
            "total": gold_total,
            "questions_any_hit": any_hit,
            "questions_all_hit": all_hit,
        },
    }


class _ObservedReranker(BaseReranker):
    """透明包装现有 reranker，只记录每次送入重排的文本统计，不改变评分。"""

    def __init__(self, inner: BaseReranker) -> None:
        self.inner = inner
        self.last_call: dict[str, Any] | None = None

    def score(self, query: str, texts: list[str]) -> list[float]:
        lengths = [len(text) for text in texts]
        self.last_call = {
            "text_count": len(texts),
            "max_chars": max(lengths) if lengths else 0,
            "min_chars": min(lengths) if lengths else 0,
            "mean_chars": round(sum(lengths) / len(lengths), 2) if lengths else 0.0,
            "over_512_chars": sum(1 for value in lengths if value > 512),
        }
        return self.inner.score(query, texts)


def _gold_blocks(row: dict) -> dict[str, Any]:
    rank_by_chunk = {
        item["chunk_id"]: item["rank"] for item in row.get("top5") or []
    }
    gold_ids = list(row.get("gold_chunk_ids") or [])
    hits = [gold_id for gold_id in gold_ids if gold_id in rank_by_chunk]
    return {
        "hits": hits,
        "missing": [gold_id for gold_id in gold_ids if gold_id not in rank_by_chunk],
        "hit_count": len(hits),
        "total": len(gold_ids),
        "gold_ranks": {
            gold_id: rank_by_chunk.get(gold_id) for gold_id in gold_ids
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", default=DEFAULT_GOLD_PATH)
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--output", default="storage/logs/phase_f_local_retrieval.json")
    parser.add_argument("--candidate-k", type=int, default=None)
    parser.add_argument("--rerank-max-length", type=int, default=None)
    parser.add_argument("--rerank-batch-size", type=int, default=None)
    parser.add_argument(
        "--torch-threads",
        type=int,
        default=0,
        help="大于 0 时在进程内设置 torch.set_num_threads；0 表示沿用默认线程数",
    )
    args = parser.parse_args()

    for name in ("candidate_k", "rerank_max_length", "rerank_batch_size"):
        value = getattr(args, name)
        if value is not None and value <= 0:
            parser.error(f"{name} 必须大于 0")
    if args.torch_threads < 0:
        parser.error("--torch-threads 不能为负")

    gold_path = _resolve(args.gold)
    output_path = _resolve(args.output)
    selected = select_fixed_questions(gold_path)

    settings = load_config()
    rerank_cfg = settings.retrieval.rerank
    if args.candidate_k is not None:
        rerank_cfg.candidate_k = args.candidate_k
    if args.rerank_max_length is not None:
        rerank_cfg.max_length = args.rerank_max_length
    if args.rerank_batch_size is not None:
        rerank_cfg.batch_size = args.rerank_batch_size

    torch_threads_actual = None
    if args.torch_threads > 0:
        import torch

        torch.set_num_threads(args.torch_threads)
    try:
        import torch

        torch_threads_actual = int(torch.get_num_threads())
    except Exception:  # noqa: BLE001 — 仅用于记录运行环境
        torch_threads_actual = None

    loaded_at = time.perf_counter()
    runtime = build_runtime(settings=settings, llm=MockLLM())
    runtime_load_s = round(time.perf_counter() - loaded_at, 3)
    if runtime.reranker is None:
        print("RERANK_NOT_ENABLED: 本基准要求 retrieval.rerank.enabled=true", flush=True)
        return 3
    observed = _ObservedReranker(runtime.reranker)
    runtime.reranker = observed

    rows: list[dict] = []
    for item in selected:
        observed.last_call = None
        started = time.perf_counter()
        matched = runtime.retrieve(
            item["question"], MODE, TOP_K, paper_id=DEFAULT_PAPER_ID
        )
        wall_s = round(time.perf_counter() - started, 4)
        timings = {
            key: round(float(value), 4)
            for key, value in (runtime.last_retrieve_timings or {}).items()
            if isinstance(value, (int, float))
        }
        children = [entry.child for entry in matched]
        top5 = [
            {"rank": index, "chunk_id": child.chunk_id}
            for index, child in enumerate(children, start=1)
        ]
        row = {
            "task_id": item["id"],
            "question": item["question"],
            "gold_chunk_ids": list(item.get("gold_chunk_ids") or []),
            "top5": top5,
            "timings": timings,
            "wall_s": wall_s,
            "rerank_input": observed.last_call or {},
        }
        row["gold_hit_at_5"] = _gold_blocks(row)
        rows.append(row)
        print(
            f"BENCH_Q label={args.label} task={item['id']} "
            f"total={timings.get('total', 0.0):.2f}s "
            f"rerank={timings.get('rerank', 0.0):.2f}s "
            f"hits={row['gold_hit_at_5']['hit_count']}/{row['gold_hit_at_5']['total']} "
            f"top5={[entry['chunk_id'] for entry in top5]}",
            flush=True,
        )

    timings_keys = (
        "embed",
        "vector_search",
        "bm25",
        "graph",
        "fuse",
        "rerank",
        "parent_expand",
        "total",
    )
    summary = summarize_questions(rows, timings_keys)
    payload = {
        "schema": SCHEMA,
        "generated_at": _now_iso(),
        "label": args.label,
        "fixed_sample": {
            "gold_path": _display(gold_path),
            "paper_id": DEFAULT_PAPER_ID,
            "split": DEFAULT_SPLIT,
            "expected_count": EXPECTED_SAMPLE_SIZE,
            "mode": MODE,
            "top_k": TOP_K,
            "task_ids": [item["id"] for item in selected],
        },
        "variant": {
            "candidate_k": rerank_cfg.candidate_k,
            "rerank_max_length": rerank_cfg.max_length,
            "rerank_batch_size": rerank_cfg.batch_size,
            "torch_threads": torch_threads_actual,
            "rerank_enabled": rerank_cfg.enabled,
        },
        "runtime_load_s": runtime_load_s,
        "questions": rows,
        "summary": summary,
    }
    _write_json(output_path, payload)
    print(
        "PHASE_F_BENCH "
        f"label={args.label} "
        f"candidate_k={rerank_cfg.candidate_k} "
        f"max_length={rerank_cfg.max_length} "
        f"batch_size={rerank_cfg.batch_size} "
        f"threads={torch_threads_actual} "
        f"mean_total={summary['mean_total_s']:.2f}s "
        f"mean_rerank={summary['mean_timings']['rerank']:.2f}s "
        f"gold_hits={summary['gold_hit_at_5']['hits']}/{summary['gold_hit_at_5']['total']} "
        f"any={summary['gold_hit_at_5']['questions_any_hit']}/12 "
        f"all={summary['gold_hit_at_5']['questions_all_hit']}/12 "
        f"output={_display(output_path)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
