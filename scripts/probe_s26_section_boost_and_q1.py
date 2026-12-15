"""S26: 试 FEVER 章节加权，并诊断 Q1 的 c0032。无安全增益则不改生产代码。"""

from __future__ import annotations

import json
import re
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
from src.schemas.retrieval import RetrievalResult

GOLD_PATH = ROOT / "data" / "evaluation" / "s24_gold.json"
OUT_PATH = ROOT / "data" / "evaluation" / "s26_section_boost_and_q1.json"


def _short_id(chunk_id: str | None) -> str:
    return (chunk_id or "").split(":")[-1]


def _rank_map(items: list[Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, item in enumerate(items, start=1):
        sid = _short_id(getattr(item, "chunk_id", None))
        if sid and sid not in out:
            out[sid] = i
    return out


def _section_of(item: Any) -> str:
    path = (item.metadata or {}).get("section_path") or []
    return " > ".join(str(x) for x in path)


def _recall(top_ids: list[str], gold_ids: list[str]) -> dict[str, Any]:
    gold = set(gold_ids)
    hit = len(gold.intersection(top_ids))
    return {"numer": hit, "denom": len(gold_ids), "hit_ids": sorted(gold.intersection(top_ids))}


def _facts(texts: list[str], facts: list[str]) -> dict[str, Any]:
    joined = "\n".join(texts).casefold()
    hits = [f for f in facts if f.casefold() in joined]
    return {"numer": len(hits), "denom": len(facts), "hits": hits, "misses": [f for f in facts if f not in hits]}


def apply_section_boost(
    query: str,
    ranked: list[RetrievalResult],
    *,
    boost: float,
) -> list[RetrievalResult]:
    """若查询含 FEVER/事实核，给 Fact Verification 章节的 rerank_score 乘 boost 后重排。"""
    q = query.casefold()
    if "fever" not in q and "事实核" not in query:
        return ranked
    scored: list[tuple[float, int, RetrievalResult]] = []
    for i, item in enumerate(ranked):
        meta = dict(item.metadata or {})
        base = float(meta.get("rerank_score") or 0.0)
        section = _section_of(item).casefold()
        factor = boost if "fact verification" in section else 1.0
        new_score = base * factor
        meta["rerank_score"] = new_score
        meta["section_boost"] = factor
        scored.append((new_score, i, item.model_copy(update={"metadata": meta})))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [item for _s, _i, item in scored]


def run_one(
    runtime: Any,
    *,
    probe_id: str,
    paper_id: str,
    question: str,
    mode: str,
    gold_ids: list[str],
    gold_facts: list[str],
    candidate_k: int,
    channel_k: int,
    boost: float | None,
) -> dict[str, Any]:
    search_query = expand_query_for_retrieval(question) if mode.startswith("exp") else question
    vector_hits = vector_search(search_query, channel_k, searcher=runtime.vector_searcher, paper_id=paper_id)
    bm25_hits = bm25_search(search_query, channel_k, searcher=runtime.bm25_searcher, paper_id=paper_id)
    fused = rrf_fusion([vector_hits[:candidate_k], bm25_hits[:candidate_k]], k=runtime.settings.retrieval.rrf_k)
    fused = [x for x in fused if x.paper_id == paper_id]
    pool = deduplicate_results(fused)
    assert runtime.reranker is not None
    reranked = rerank_results(search_query, pool, runtime.reranker)
    if boost is not None:
        reranked = apply_section_boost(search_query, reranked, boost=boost)
    top = reranked[:5]
    top_ids = [_short_id(x.chunk_id) for x in top]
    ranks = _rank_map(reranked)
    pool_ranks = _rank_map(pool)
    return {
        "probe_id": probe_id,
        "mode": mode,
        "boost": boost,
        "search_query": search_query,
        "top5": top_ids,
        "gold_recall": _recall(top_ids, gold_ids),
        "fact_coverage": _facts([x.content or "" for x in top], gold_facts),
        "ranks": {tid: {"pool": pool_ranks.get(tid), "rerank": ranks.get(tid)} for tid in gold_ids},
        "c0032": {"pool": pool_ranks.get("c0032"), "rerank": ranks.get("c0032")} if probe_id == "Q1" else None,
        "c0055": {"pool": pool_ranks.get("c0055"), "rerank": ranks.get("c0055")} if probe_id == "Q4" else None,
    }


def q1_detail(runtime: Any, question: str, paper_id: str) -> dict[str, Any]:
    expanded = expand_query_for_retrieval(question)
    out = {"question": question, "expanded": expanded}
    for name, q in [("zh", question), ("exp", expanded)]:
        v = vector_search(q, 200, searcher=runtime.vector_searcher, paper_id=paper_id)
        b = bm25_search(q, 200, searcher=runtime.bm25_searcher, paper_id=paper_id)
        fused = rrf_fusion([v[:30], b[:30]], k=runtime.settings.retrieval.rrf_k)
        fused = [x for x in fused if x.paper_id == paper_id]
        pool = deduplicate_results(fused)
        assert runtime.reranker is not None
        rr = rerank_results(q, pool, runtime.reranker)
        targets = ["c0015", "c0021", "c0032", "c0028"]
        detail = {}
        for tid in targets:
            item = next((x for x in list(v) + list(b) + list(pool) if _short_id(x.chunk_id) == tid), None)
            detail[tid] = {
                "vector": _rank_map(v).get(tid),
                "bm25": _rank_map(b).get(tid),
                "pool": _rank_map(pool).get(tid),
                "rerank": _rank_map(rr).get(tid),
                "in_index_via_pool_or_channels": item is not None or _rank_map(v).get(tid) or _rank_map(b).get(tid),
                "content_preview": ((item.content if item else "") or "")[:240],
                "section": _section_of(item) if item else None,
                "rerank_text_head": (render_rerank_text(item)[:240] if item else None),
            }
        out[name] = {
            "top5": [_short_id(x.chunk_id) for x in rr[:5]],
            "targets": detail,
        }
    return out


def main() -> None:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    paper_id = gold["paper_id"]
    settings = load_config()
    settings.retrieval.rerank.enabled = True
    runtime = build_runtime(settings, llm=MockLLM())
    candidate_k = 30
    channel_k = 200

    modes = [
        ("exp_noboost", None),
        ("exp_boost1.5", 1.5),
        ("exp_boost2.0", 2.0),
        ("exp_boost3.0", 3.0),
        ("exp_boost5.0", 5.0),
    ]
    rows = []
    for mode, boost in modes:
        for probe in gold["probes"]:
            gids = [x.split(":")[-1] for x in probe["gold_chunk_ids"]]
            row = run_one(
                runtime,
                probe_id=probe["probe_id"],
                paper_id=paper_id,
                question=probe["question"],
                mode=mode,
                gold_ids=gids,
                gold_facts=probe["gold_facts"],
                candidate_k=candidate_k,
                channel_k=channel_k,
                boost=boost,
            )
            rows.append(row)
            extra = ""
            if probe["probe_id"] == "Q4":
                extra = f" c0055={row['c0055']}"
            if probe["probe_id"] == "Q1":
                extra = f" c0032={row['c0032']}"
            print(
                mode,
                probe["probe_id"],
                f"gold {row['gold_recall']['numer']}/{row['gold_recall']['denom']}",
                f"facts {row['fact_coverage']['numer']}/{row['fact_coverage']['denom']}",
                "top5", row["top5"],
                extra,
            )

    aggs = {}
    for mode, _boost in modes:
        subset = [r for r in rows if r["mode"] == mode]
        aggs[mode] = {
            "gold": f"{sum(r['gold_recall']['numer'] for r in subset)}/{sum(r['gold_recall']['denom'] for r in subset)}",
            "facts": f"{sum(r['fact_coverage']['numer'] for r in subset)}/{sum(r['fact_coverage']['denom'] for r in subset)}",
            "q4_c0055": next(r["c0055"] for r in subset if r["probe_id"] == "Q4"),
            "q4_top5": next(r["top5"] for r in subset if r["probe_id"] == "Q4"),
            "q1_c0032": next(r["c0032"] for r in subset if r["probe_id"] == "Q1"),
        }
        print("AGG", mode, aggs[mode])

    q1 = next(p for p in gold["probes"] if p["probe_id"] == "Q1")
    q1_info = q1_detail(runtime, q1["question"], paper_id)
    print("Q1 DETAIL")
    print(json.dumps(q1_info, ensure_ascii=False, indent=2)[:2500])

    OUT_PATH.write_text(
        json.dumps({"aggregates": aggs, "rows": rows, "q1_detail": q1_info}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("wrote", OUT_PATH)


if __name__ == "__main__":
    main()
