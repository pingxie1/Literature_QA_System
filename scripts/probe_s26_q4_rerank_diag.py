"""S26 Q4 重排诊断：记录 c0045/c0055 在各阶段名次与重排输入。

用实现词表 expand_query_for_retrieval；candidate_k=30；打开 rerank；不调用在线 LLM。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.fusion.deduplicator import deduplicate_results
from src.fusion.rank_fusion import rrf_fusion
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.bm25_search import bm25_search
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.reranker import render_rerank_text, rerank_results
from src.retrieval.vector_search import vector_search

GOLD_PATH = ROOT / "data" / "evaluation" / "s24_gold.json"
OUT_PATH = ROOT / "data" / "evaluation" / "s26_q4_rerank_diag.json"
TARGET_IDS = {"c0045", "c0055"}


def _short_id(chunk_id: str | None) -> str:
    if not chunk_id:
        return ""
    return chunk_id.split(":")[-1]


def _rank_map(items: list[Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, item in enumerate(items, start=1):
        sid = _short_id(getattr(item, "chunk_id", None))
        if sid and sid not in out:
            out[sid] = i
    return out


def _find_item(items: list[Any], short_id: str) -> Any | None:
    for item in items:
        if _short_id(getattr(item, "chunk_id", None)) == short_id:
            return item
    return None


def _section_of(item: Any) -> str:
    metadata = item.metadata or {}
    path = metadata.get("section_path") or []
    if path:
        return " > ".join(str(x) for x in path)
    return str(metadata.get("section") or "")


def main() -> None:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    case = next(p for p in gold["probes"] if p["probe_id"] == "Q4")
    question = case["question"]
    paper_id = gold["paper_id"]
    gold_ids = [_short_id(x) for x in case["gold_chunk_ids"]]
    not_in = {_short_id(x) for x in case.get("not_in_index") or []}

    settings = load_config()
    settings.retrieval.rerank.enabled = True
    runtime = build_runtime(settings, llm=MockLLM())
    assert runtime.reranker is not None

    candidate_k = 30
    channel_k = candidate_k
    expanded = expand_query_for_retrieval(question)
    variants = [
        ("zh", question),
        ("zh_expand", expanded),
    ]

    rows: list[dict[str, Any]] = []
    for variant, search_query in variants:
        t0 = time.perf_counter()
        vector_hits = vector_search(
            search_query, channel_k, searcher=runtime.vector_searcher, paper_id=paper_id
        )
        bm25_hits = bm25_search(
            search_query, channel_k, searcher=runtime.bm25_searcher, paper_id=paper_id
        )
        vector_deep = vector_search(
            search_query, 200, searcher=runtime.vector_searcher, paper_id=paper_id
        )
        bm25_deep = bm25_search(
            search_query, 200, searcher=runtime.bm25_searcher, paper_id=paper_id
        )
        v_top = vector_hits[:candidate_k]
        b_top = bm25_hits[:candidate_k]
        fused = rrf_fusion([v_top, b_top], k=runtime.settings.retrieval.rrf_k)
        fused = [item for item in fused if item.paper_id == paper_id]
        pool = deduplicate_results(fused)
        reranked = rerank_results(search_query, pool, runtime.reranker)
        top5 = reranked[:5]
        elapsed = time.perf_counter() - t0

        v_ranks = _rank_map(vector_deep)
        b_ranks = _rank_map(bm25_deep)
        pool_ranks = _rank_map(pool)
        rr_ranks = _rank_map(reranked)
        v30 = _rank_map(v_top)
        b30 = _rank_map(b_top)

        target_detail: dict[str, Any] = {}
        for tid in sorted(TARGET_IDS):
            item_pool = _find_item(pool, tid)
            item_rr = _find_item(reranked, tid)
            item_any = (
                item_rr
                or item_pool
                or _find_item(vector_deep, tid)
                or _find_item(bm25_deep, tid)
            )
            rerank_text = render_rerank_text(item_any) if item_any else None
            content = (item_any.content if item_any else "") or ""
            rr_meta = (item_rr.metadata if item_rr else {}) or {}
            target_detail[tid] = {
                "in_index_expected": tid not in not_in,
                "vector_rank_deep200": v_ranks.get(tid),
                "bm25_rank_deep200": b_ranks.get(tid),
                "in_channel_top30_vector": tid in v30,
                "in_channel_top30_bm25": tid in b30,
                "pool_rank": pool_ranks.get(tid),
                "rerank_rank": rr_ranks.get(tid),
                "pool_score_rrf": (
                    float(item_pool.score)
                    if item_pool and item_pool.score is not None
                    else None
                ),
                "rerank_score": (
                    float(rr_meta["rerank_score"])
                    if rr_meta.get("rerank_score") is not None
                    else None
                ),
                "section": _section_of(item_any) if item_any else None,
                "content_preview": content[:500],
                "rerank_text": rerank_text,
                "rerank_text_len": len(rerank_text) if rerank_text else 0,
            }

        rows.append(
            {
                "variant": variant,
                "original_question": question,
                "search_query": search_query,
                "candidate_k": candidate_k,
                "channel_k": channel_k,
                "pool_size": len(pool),
                "elapsed_s": elapsed,
                "vector_top10": [
                    {
                        "rank": i,
                        "chunk_id": _short_id(x.chunk_id),
                        "score": float(x.score) if x.score is not None else None,
                    }
                    for i, x in enumerate(vector_hits[:10], start=1)
                ],
                "bm25_top10": [
                    {
                        "rank": i,
                        "chunk_id": _short_id(x.chunk_id),
                        "score": float(x.score) if x.score is not None else None,
                    }
                    for i, x in enumerate(bm25_hits[:10], start=1)
                ],
                "pool_top10": [
                    {
                        "rank": i,
                        "chunk_id": _short_id(x.chunk_id),
                        "score": float(x.score) if x.score is not None else None,
                    }
                    for i, x in enumerate(pool[:10], start=1)
                ],
                "rerank_top10": [
                    {
                        "rank": i,
                        "chunk_id": _short_id(x.chunk_id),
                        "rrf": float(x.score) if x.score is not None else None,
                        "rerank_score": (
                            float((x.metadata or {}).get("rerank_score"))
                            if (x.metadata or {}).get("rerank_score") is not None
                            else None
                        ),
                        "section": _section_of(x),
                    }
                    for i, x in enumerate(reranked[:10], start=1)
                ],
                "targets": target_detail,
                "top5_ids": [_short_id(x.chunk_id) for x in top5],
                "gold_hit_in_top5": sorted(
                    set(gold_ids).intersection(_short_id(x.chunk_id) for x in top5)
                ),
            }
        )
        t = target_detail
        print(
            f"{variant}: query={search_query!r} pool={len(pool)} "
            f"c0045_rr={t['c0045']['rerank_rank']} "
            f"c0055_rr={t['c0055']['rerank_rank']} "
            f"c0045_pool={t['c0045']['pool_rank']} "
            f"c0055_pool={t['c0055']['pool_rank']} "
            f"top5={rows[-1]['top5_ids']}"
        )

    active_version = None
    try:
        active_version = settings.chunking.active_version
    except Exception:
        active_version = None

    payload = {
        "probe_id": "Q4",
        "paper_id": paper_id,
        "gold_chunk_ids": gold_ids,
        "gold_facts": case["gold_facts"],
        "active_version": active_version,
        "rerank_enabled": True,
        "candidate_k": candidate_k,
        "rows": rows,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT_PATH)


if __name__ == "__main__":
    main()
