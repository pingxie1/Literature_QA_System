"""S26: 试检索扩展 + 重排原问，看 c0055 名次。不改生产代码。"""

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
OUT_PATH = ROOT / "data" / "evaluation" / "s26_q4_rerank_query_ab.json"


def _short_id(chunk_id: str | None) -> str:
    return (chunk_id or "").split(":")[-1]


def _rank_map(items: list[Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, item in enumerate(items, start=1):
        sid = _short_id(getattr(item, "chunk_id", None))
        if sid and sid not in out:
            out[sid] = i
    return out


def _recall(top_ids: list[str], gold_ids: list[str]) -> dict[str, Any]:
    gold = set(gold_ids)
    hit = len(gold.intersection(top_ids))
    return {"numer": hit, "denom": len(gold_ids), "hit_ids": sorted(gold.intersection(top_ids))}


def _facts(texts: list[str], facts: list[str]) -> dict[str, Any]:
    joined = "\n".join(texts).casefold()
    hits = [f for f in facts if f.casefold() in joined]
    return {"numer": len(hits), "denom": len(facts), "hits": hits, "misses": [f for f in facts if f not in hits]}


def run_case(
    runtime: Any,
    *,
    probe_id: str,
    paper_id: str,
    question: str,
    search_query: str,
    rerank_query: str,
    gold_ids: list[str],
    gold_facts: list[str],
    candidate_k: int,
    channel_k: int,
) -> dict[str, Any]:
    vector_hits = vector_search(
        search_query, channel_k, searcher=runtime.vector_searcher, paper_id=paper_id
    )
    bm25_hits = bm25_search(
        search_query, channel_k, searcher=runtime.bm25_searcher, paper_id=paper_id
    )
    v_top = vector_hits[:candidate_k]
    b_top = bm25_hits[:candidate_k]
    fused = rrf_fusion([v_top, b_top], k=runtime.settings.retrieval.rrf_k)
    fused = [item for item in fused if item.paper_id == paper_id]
    pool = deduplicate_results(fused)
    assert runtime.reranker is not None
    t0 = time.perf_counter()
    reranked = rerank_results(rerank_query, pool, runtime.reranker)
    rerank_s = time.perf_counter() - t0
    top = reranked[:5]
    top_ids = [_short_id(x.chunk_id) for x in top]
    ranks = _rank_map(reranked)
    pool_ranks = _rank_map(pool)
    return {
        "probe_id": probe_id,
        "search_query": search_query,
        "rerank_query": rerank_query,
        "pool_size": len(pool),
        "rerank_s": rerank_s,
        "top5": top_ids,
        "gold_recall": _recall(top_ids, gold_ids),
        "fact_coverage": _facts([x.content or "" for x in top], gold_facts),
        "c0045": {"pool": pool_ranks.get("c0045"), "rerank": ranks.get("c0045")},
        "c0055": {"pool": pool_ranks.get("c0055"), "rerank": ranks.get("c0055")},
        "target_scores": {
            tid: next(
                (
                    float((x.metadata or {}).get("rerank_score"))
                    for x in reranked
                    if _short_id(x.chunk_id) == tid
                    and (x.metadata or {}).get("rerank_score") is not None
                ),
                None,
            )
            for tid in ("c0045", "c0055", "c0093")
        },
    }


def main() -> None:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    paper_id = gold["paper_id"]
    settings = load_config()
    settings.retrieval.rerank.enabled = True
    runtime = build_runtime(settings, llm=MockLLM())
    candidate_k = 30
    channel_k = 200

    modes = []
    # Only Q4 deep modes first, then all probes for best mode
    q4 = next(p for p in gold["probes"] if p["probe_id"] == "Q4")
    q = q4["question"]
    expanded = expand_query_for_retrieval(q)
    gold_ids = [x.split(":")[-1] for x in q4["gold_chunk_ids"]]
    facts = q4["gold_facts"]

    q4_modes = [
        ("retrieve_zh_rerank_zh", q, q),
        ("retrieve_exp_rerank_exp", expanded, expanded),
        ("retrieve_exp_rerank_zh", expanded, q),
        ("retrieve_exp_rerank_fever", expanded, q + " FEVER"),
        ("retrieve_exp_rerank_metric", expanded, "开放域问答 FEVER 评价指标 Exact Match label accuracy"),
    ]
    q4_rows = []
    for name, sq, rq in q4_modes:
        row = run_case(
            runtime,
            probe_id="Q4",
            paper_id=paper_id,
            question=q,
            search_query=sq,
            rerank_query=rq,
            gold_ids=gold_ids,
            gold_facts=facts,
            candidate_k=candidate_k,
            channel_k=channel_k,
        )
        row["mode"] = name
        q4_rows.append(row)
        print(
            name,
            "top5=", row["top5"],
            "gold=", row["gold_recall"],
            "facts=", row["fact_coverage"]["numer"], "/", row["fact_coverage"]["denom"],
            "c0045", row["c0045"],
            "c0055", row["c0055"],
            "scores", row["target_scores"],
        )

    # Full Q1-Q5 for baseline expand+expand and best candidate modes
    full_modes = [
        ("zh_zh", False, "same"),
        ("exp_exp", True, "same"),
        ("exp_zh", True, "zh"),
    ]
    full_rows = []
    for mode_name, do_expand, rr in full_modes:
        for probe in gold["probes"]:
            question = probe["question"]
            search_query = expand_query_for_retrieval(question) if do_expand else question
            if rr == "same":
                rerank_query = search_query
            elif rr == "zh":
                rerank_query = question
            else:
                rerank_query = question
            gids = [x.split(":")[-1] for x in probe["gold_chunk_ids"]]
            row = run_case(
                runtime,
                probe_id=probe["probe_id"],
                paper_id=paper_id,
                question=question,
                search_query=search_query,
                rerank_query=rerank_query,
                gold_ids=gids,
                gold_facts=probe["gold_facts"],
                candidate_k=candidate_k,
                channel_k=channel_k,
            )
            row["mode"] = mode_name
            full_rows.append(row)
            print(
                mode_name,
                probe["probe_id"],
                "gold", row["gold_recall"]["numer"], "/", row["gold_recall"]["denom"],
                "facts", row["fact_coverage"]["numer"], "/", row["fact_coverage"]["denom"],
                "top5", row["top5"],
            )

    # aggregates
    aggs = {}
    for mode_name in {r["mode"] for r in full_rows}:
        subset = [r for r in full_rows if r["mode"] == mode_name]
        g_n = sum(r["gold_recall"]["numer"] for r in subset)
        g_d = sum(r["gold_recall"]["denom"] for r in subset)
        f_n = sum(r["fact_coverage"]["numer"] for r in subset)
        f_d = sum(r["fact_coverage"]["denom"] for r in subset)
        aggs[mode_name] = {"gold": f"{g_n}/{g_d}", "facts": f"{f_n}/{f_d}"}
        print("AGG", mode_name, aggs[mode_name])

    payload = {
        "channel_k": channel_k,
        "candidate_k": candidate_k,
        "q4_modes": q4_rows,
        "full_rows": full_rows,
        "aggregates": aggs,
    }
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT_PATH)


if __name__ == "__main__":
    main()
