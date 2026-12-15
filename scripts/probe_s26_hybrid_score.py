"""S26: 试 RRF 与 rerank 分数混合，看能否不伤 9/13 的同时抬 c0032/c0055。"""

from __future__ import annotations

import json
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
from src.retrieval.reranker import rerank_results
from src.retrieval.vector_search import vector_search

GOLD_PATH = ROOT / "data" / "evaluation" / "s24_gold.json"
OUT_PATH = ROOT / "data" / "evaluation" / "s26_hybrid_score.json"


def _short_id(chunk_id: str | None) -> str:
    return (chunk_id or "").split(":")[-1]


def _rank_map(items: list[Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, item in enumerate(items, start=1):
        sid = _short_id(getattr(item, "chunk_id", None))
        if sid and sid not in out:
            out[sid] = i
    return out


def _minmax(vals: list[float]) -> list[float]:
    if not vals:
        return []
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-12:
        return [0.0 for _ in vals]
    return [(v - lo) / (hi - lo) for v in vals]


def hybrid_order(items: list[Any], *, alpha_rrf: float) -> list[Any]:
    """alpha_rrf * norm(rrf) + (1-alpha_rrf) * norm(rerank)."""
    rrf_raw = [float(x.score or 0.0) for x in items]
    rr_raw = [float((x.metadata or {}).get("rerank_score") or 0.0) for x in items]
    rrf_n = _minmax(rrf_raw)
    rr_n = _minmax(rr_raw)
    scored = []
    for i, item in enumerate(items):
        s = alpha_rrf * rrf_n[i] + (1.0 - alpha_rrf) * rr_n[i]
        meta = dict(item.metadata or {})
        meta["hybrid_score"] = s
        scored.append((s, i, item.model_copy(update={"metadata": meta})))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [item for _s, _i, item in scored]


def _recall(top_ids, gold_ids):
    g = set(gold_ids)
    hit = g.intersection(top_ids)
    return {"numer": len(hit), "denom": len(gold_ids), "hit_ids": sorted(hit)}


def _facts(texts, facts):
    joined = "\n".join(texts).casefold()
    hits = [f for f in facts if f.casefold() in joined]
    return {"numer": len(hits), "denom": len(facts), "hits": hits, "misses": [f for f in facts if f not in hits]}


def main() -> None:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    paper_id = gold["paper_id"]
    settings = load_config()
    settings.retrieval.rerank.enabled = True
    runtime = build_runtime(settings, llm=MockLLM())
    assert runtime.reranker is not None
    candidate_k = 30
    channel_k = 200

    # Precompute pools+rerank once per probe with expand
    caches = {}
    for probe in gold["probes"]:
        q = expand_query_for_retrieval(probe["question"])
        v = vector_search(q, channel_k, searcher=runtime.vector_searcher, paper_id=paper_id)
        b = bm25_search(q, channel_k, searcher=runtime.bm25_searcher, paper_id=paper_id)
        fused = rrf_fusion([v[:candidate_k], b[:candidate_k]], k=runtime.settings.retrieval.rrf_k)
        fused = [x for x in fused if x.paper_id == paper_id]
        pool = deduplicate_results(fused)
        reranked = rerank_results(q, pool, runtime.reranker)
        caches[probe["probe_id"]] = {
            "probe": probe,
            "query": q,
            "reranked": reranked,  # order by pure rerank; scores in metadata; RRF in .score
        }
        print("cached", probe["probe_id"], "pool", len(pool))

    alphas = [0.0, 0.15, 0.25, 0.35, 0.5]
    rows = []
    aggs = {}
    for alpha in alphas:
        mode = f"alpha_rrf_{alpha}"
        subset = []
        for probe_id, cache in caches.items():
            probe = cache["probe"]
            ordered = hybrid_order(cache["reranked"], alpha_rrf=alpha)
            # Note: cache['reranked'] is already rerank-ordered; hybrid uses scores not order
            # Better: pass pool-with-rerank-scores in original pool order? rerank_results returns rerank order
            # with both .score (RRF) and metadata.rerank_score. hybrid_order re-sorts by blend. OK.
            top = ordered[:5]
            top_ids = [_short_id(x.chunk_id) for x in top]
            gids = [x.split(":")[-1] for x in probe["gold_chunk_ids"]]
            ranks = _rank_map(ordered)
            row = {
                "mode": mode,
                "alpha_rrf": alpha,
                "probe_id": probe_id,
                "top5": top_ids,
                "gold_recall": _recall(top_ids, gids),
                "fact_coverage": _facts([x.content or "" for x in top], probe["gold_facts"]),
                "c0032_rank": ranks.get("c0032"),
                "c0055_rank": ranks.get("c0055"),
                "c0045_rank": ranks.get("c0045"),
                "c0028_rank": ranks.get("c0028"),
            }
            rows.append(row)
            subset.append(row)
            print(
                mode,
                probe_id,
                f"{row['gold_recall']['numer']}/{row['gold_recall']['denom']}",
                f"facts {row['fact_coverage']['numer']}/{row['fact_coverage']['denom']}",
                "top5", top_ids,
                "c0032", row["c0032_rank"],
                "c0055", row["c0055_rank"],
            )
        aggs[mode] = {
            "gold": f"{sum(r['gold_recall']['numer'] for r in subset)}/{sum(r['gold_recall']['denom'] for r in subset)}",
            "facts": f"{sum(r['fact_coverage']['numer'] for r in subset)}/{sum(r['fact_coverage']['denom'] for r in subset)}",
        }
        print("AGG", mode, aggs[mode])

    OUT_PATH.write_text(json.dumps({"aggregates": aggs, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT_PATH)


if __name__ == "__main__":
    main()
