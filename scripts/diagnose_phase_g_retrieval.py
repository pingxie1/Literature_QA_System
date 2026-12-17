"""阶段 G：本地检索分层诊断（不调用真实 LLM）。

对指定样本逐题记录 vector / BM25 / RRF 融合池 / reranker 的排名与分数，
用于定位每个 gold chunk 在哪一层丢失，并可在固定候选池与重排分数上
离线筛选排序/选择策略（不重复调用重排模型）。

用法示例：
    python scripts/diagnose_phase_g_retrieval.py \
        --scope p002_dev \
        --label baseline \
        --output storage/logs/phase_g_diag_p002_dev_baseline.json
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
from src.fusion.deduplicator import deduplicate_results
from src.fusion.rank_fusion import rrf_fusion
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.bm25_search import bm25_search
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.reranker import render_rerank_text
from src.retrieval.vector_search import vector_search

MODE = "hybrid"
TOP_K = 5
SCHEMA = "phase_g_retrieval_diagnostics_v1"
SCOPES = ("p002_dev", "dev", "heldout", "all")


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


def select_items(gold_path: Path, scope: str) -> list[dict]:
    raw = json.loads(gold_path.read_text(encoding="utf-8"))
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise SystemExit(f"gold 文件格式无法识别: {gold_path}")
    if scope == "p002_dev":
        return select_diagnostic_items(
            items,
            paper_id=DEFAULT_PAPER_ID,
            split=DEFAULT_SPLIT,
            expected_count=EXPECTED_SAMPLE_SIZE,
        )
    if scope == "all":
        selected = list(items)
    else:
        selected = [item for item in items if item.get("split") == scope]
    if not selected:
        raise SystemExit(f"样本为空: scope={scope}")
    return selected


def _gold_hit_block(task_id: str, gold_ids: list[str], top5_ids: list[str]) -> dict:
    hits = [gid for gid in gold_ids if gid in top5_ids]
    return {
        "task_id": task_id,
        "hits": hits,
        "missing": [gid for gid in gold_ids if gid not in top5_ids],
        "hit_count": len(hits),
        "total": len(gold_ids),
        "gold_ranks": {gid: (top5_ids.index(gid) + 1 if gid in top5_ids else None) for gid in gold_ids},
    }


def diagnose_question(runtime, item: dict, fetch_k: int) -> dict:
    paper_id = item["paper_id"]
    question = item["question"]
    search_query = expand_query_for_retrieval(question)
    timings: dict[str, float] = {"total": 0.0}
    started = time.perf_counter()

    t0 = time.perf_counter()
    vector_results = vector_search(
        search_query, fetch_k, searcher=runtime.vector_searcher, paper_id=paper_id
    )
    timings["vector_total"] = time.perf_counter() - t0
    vector_timings = getattr(runtime.vector_searcher, "last_timings", {}) or {}
    timings["embed"] = float(vector_timings.get("embed", 0.0))
    timings["vector_search"] = max(0.0, timings["vector_total"] - timings["embed"])

    t0 = time.perf_counter()
    bm25_results = bm25_search(
        search_query, fetch_k, searcher=runtime.bm25_searcher, paper_id=paper_id
    )
    timings["bm25"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    fused = rrf_fusion([vector_results, bm25_results], k=runtime.settings.retrieval.rrf_k)
    fused = [entry for entry in fused if entry.paper_id == paper_id]
    deduped = deduplicate_results(fused)
    timings["fuse"] = time.perf_counter() - t0

    vector_rank = {entry.chunk_id: rank for rank, entry in enumerate(vector_results, start=1)}
    vector_score = {entry.chunk_id: float(entry.score) for entry in vector_results}
    bm25_rank = {entry.chunk_id: rank for rank, entry in enumerate(bm25_results, start=1)}
    bm25_score = {entry.chunk_id: float(entry.score) for entry in bm25_results}

    texts = [render_rerank_text(item_) for item_ in deduped]
    t0 = time.perf_counter()
    if runtime.reranker is None:
        raise SystemExit("RERANK_NOT_ENABLED: 需要 retrieval.rerank.enabled=true")
    scores = runtime.reranker.score(search_query, texts)
    timings["rerank"] = time.perf_counter() - t0
    timings["total"] = time.perf_counter() - started

    order = sorted(range(len(deduped)), key=lambda idx: (-scores[idx], idx))
    rerank_rank = {deduped[idx].chunk_id: rank for rank, idx in enumerate(order, start=1)}
    rerank_score = {deduped[idx].chunk_id: float(scores[idx]) for idx in range(len(deduped))}

    pool: list[dict] = []
    for rrf_pos, entry in enumerate(deduped, start=1):
        chunk_id = entry.chunk_id
        pool.append(
            {
                "chunk_id": chunk_id,
                "result_id": entry.result_id,
                "section": entry.metadata.get("section"),
                "block_type": entry.metadata.get("block_type"),
                "content_chars": len(entry.content),
                "render_chars": len(render_rerank_text(entry)),
                "vector_rank": vector_rank.get(chunk_id),
                "bm25_rank": bm25_rank.get(chunk_id),
                "vector_score": vector_score.get(chunk_id),
                "bm25_score": bm25_score.get(chunk_id),
                "rrf_rank": rrf_pos,
                "rrf_score": float(entry.score),
                "rerank_rank": rerank_rank[chunk_id],
                "rerank_score": rerank_score[chunk_id],
                "content": entry.content,
            }
        )
    top5 = [pool[index]["chunk_id"] for index in order[:TOP_K]]
    gold_ids = list(item.get("gold_chunk_ids") or [])
    by_chunk = {entry["chunk_id"]: entry for entry in pool}
    gold_diag = {}
    for gid in gold_ids:
        entry = by_chunk.get(gid)
        gold_diag[gid] = (
            {
                "in_pool": True,
                "vector_rank": entry["vector_rank"],
                "bm25_rank": entry["bm25_rank"],
                "rrf_rank": entry["rrf_rank"],
                "rerank_rank": entry["rerank_rank"],
                "rerank_score": entry["rerank_score"],
                "in_top5": gid in top5,
                "top5_rank": top5.index(gid) + 1 if gid in top5 else None,
                "lost_at": (
                    None
                    if gid in top5
                    else ("vector+bm25" if entry["rrf_rank"] is None else "rerank")
                ),
            }
            if entry is not None
            else {
                "in_pool": False,
                "vector_rank": None,
                "bm25_rank": None,
                "rrf_rank": None,
                "rerank_rank": None,
                "rerank_score": None,
                "in_top5": False,
                "top5_rank": None,
                "lost_at": "recall",
            }
        )
    return {
        "task_id": item["id"],
        "question": question,
        "paper_id": paper_id,
        "expanded_query": search_query,
        "gold_chunk_ids": gold_ids,
        "top5": top5,
        "gold_hit_at_5": _gold_hit_block(item["id"], gold_ids, top5),
        "gold_diagnostics": gold_diag,
        "timings": timings,
        "pool": pool,
    }


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    hits = sum(row["gold_hit_at_5"]["hit_count"] for row in rows)
    total = sum(row["gold_hit_at_5"]["total"] for row in rows)
    any_hit = sum(1 for row in rows if row["gold_hit_at_5"]["hit_count"] > 0)
    all_hit = sum(
        1
        for row in rows
        if row["gold_hit_at_5"]["total"] > 0
        and row["gold_hit_at_5"]["hit_count"] == row["gold_hit_at_5"]["total"]
    )
    mean = {}
    for key in ("embed", "vector_search", "bm25", "fuse", "rerank", "total"):
        values = [float(row["timings"].get(key, 0.0)) for row in rows]
        mean[key] = round(sum(values) / n, 4) if n else 0.0
    return {
        "total_questions": n,
        "gold_hit_at_5": {
            "hits": hits,
            "total": total,
            "questions_any_hit": any_hit,
            "questions_all_hit": all_hit,
        },
        "mean_timings": mean,
        "mean_total_s": mean["total"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", default=DEFAULT_GOLD_PATH)
    parser.add_argument("--scope", default="p002_dev", choices=SCOPES)
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--output", default="storage/logs/phase_g_diag.json")
    args = parser.parse_args()

    gold_path = _resolve(args.gold)
    output_path = _resolve(args.output)
    selected = select_items(gold_path, args.scope)
    settings = load_config()
    fetch_k = max(TOP_K, settings.retrieval.rerank.candidate_k)

    loaded_at = time.perf_counter()
    runtime = build_runtime(settings=settings, llm=MockLLM())
    runtime_load_s = round(time.perf_counter() - loaded_at, 3)

    rows: list[dict] = []
    for item in selected:
        row = diagnose_question(runtime, item, fetch_k)
        rows.append(row)
        missing = row["gold_hit_at_5"]["missing"]
        print(
            f"PHASE_G_Q scope={args.scope} task={item['id']} "
            f"hits={row['gold_hit_at_5']['hit_count']}/{row['gold_hit_at_5']['total']} "
            f"total={row['timings']['total']:.2f}s rerank={row['timings']['rerank']:.2f}s "
            f"missing={missing} top5={row['top5']}",
            flush=True,
        )

    summary = summarize(rows)
    payload = {
        "schema": SCHEMA,
        "generated_at": _now_iso(),
        "label": args.label,
        "scope": args.scope,
        "fixed_sample": {
            "gold_path": _display(gold_path),
            "mode": MODE,
            "top_k": TOP_K,
            "task_ids": [item["id"] for item in selected],
        },
        "retrieval_config": {
            "candidate_k": settings.retrieval.rerank.candidate_k,
            "max_length": settings.retrieval.rerank.max_length,
            "batch_size": settings.retrieval.rerank.batch_size,
            "rrf_k": settings.retrieval.rrf_k,
            "rerank_enabled": settings.retrieval.rerank.enabled,
        },
        "runtime_load_s": runtime_load_s,
        "questions": rows,
        "summary": summary,
    }
    _write_json(output_path, payload)
    s = summary["gold_hit_at_5"]
    print(
        "PHASE_G_DIAG_DONE "
        f"label={args.label} scope={args.scope} "
        f"mean_total={summary['mean_total_s']:.2f}s "
        f"mean_rerank={summary['mean_timings']['rerank']:.2f}s "
        f"gold_hits={s['hits']}/{s['total']} "
        f"any={s['questions_any_hit']}/{summary['total_questions']} "
        f"all={s['questions_all_hit']}/{summary['total_questions']} "
        f"output={_display(output_path)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
