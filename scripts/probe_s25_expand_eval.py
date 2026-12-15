"""S25 完整测试：用实现词表 expand_query_for_retrieval 重跑 P002 Q1-Q5。

对照中文原问（不扩展）与实现扩展；candidate_k 仅 30；打开 rerank；不调用在线 LLM。
禁止往查询里手工补答案词。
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
from src.retrieval.reranker import rerank_results
from src.retrieval.vector_search import vector_search

GOLD_PATH = ROOT / "data" / "evaluation" / "s24_gold.json"
OUT_PATH = ROOT / "data" / "evaluation" / "s25_expand_eval.json"


def _section_of(item: Any) -> str:
    metadata = item.metadata or {}
    path = metadata.get("section_path") or []
    if path:
        return " > ".join(str(x) for x in path)
    return str(metadata.get("section") or "")


def _recall(top_ids: list[str], gold_ids: list[str]) -> dict[str, Any]:
    gold = set(gold_ids)
    hit = len(gold.intersection(top_ids))
    return {
        "numer": hit,
        "denom": len(gold_ids),
        "value": (hit / len(gold_ids)) if gold_ids else 0.0,
        "hit_ids": sorted(gold.intersection(top_ids)),
    }


def _fact_coverage(texts: list[str], facts: list[str]) -> dict[str, Any]:
    joined = "\n".join(texts).casefold()
    hits = []
    misses = []
    for fact in facts:
        ok = fact.casefold() in joined
        (hits if ok else misses).append(fact)
    return {
        "numer": len(hits),
        "denom": len(facts),
        "value": (len(hits) / len(facts)) if facts else 0.0,
        "hits": hits,
        "misses": misses,
    }


def run_one(
    runtime: Any,
    *,
    probe_id: str,
    variant: str,
    original_question: str,
    search_query: str,
    paper_id: str,
    gold_ids: list[str],
    not_in_index: set[str],
    gold_facts: list[str],
    candidate_k: int,
    channel_k: int,
    top_k: int,
) -> dict[str, Any]:
    t1 = time.perf_counter()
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
    t2 = time.perf_counter()
    reranked = rerank_results(search_query, pool, runtime.reranker)
    rerank_s = time.perf_counter() - t2
    top = reranked[:top_k]
    top_ids = [item.chunk_id for item in top if item.chunk_id]
    top_texts = [item.content or "" for item in top]
    elapsed = time.perf_counter() - t1
    return {
        "probe_id": probe_id,
        "variant": variant,
        "original_question": original_question,
        "search_query": search_query,
        "candidate_k": candidate_k,
        "pool_size": len(pool),
        "top5": [
            {
                "rank": i,
                "chunk_id": item.chunk_id,
                "section": _section_of(item),
                "score": float(item.score) if item.score is not None else None,
            }
            for i, item in enumerate(top, start=1)
        ],
        "gold_in_pool": sorted(
            set(gold_ids) - not_in_index
        ),
        "gold_pool_hit_ids": sorted(set(x.chunk_id for x in pool if x.chunk_id) & set(gold_ids)),
        "recall_at_5": _recall(top_ids, gold_ids),
        "fact_coverage_top5": _fact_coverage(top_texts, gold_facts),
        "elapsed_s": elapsed,
        "rerank_s": rerank_s,
        "not_in_index": sorted(not_in_index),
    }


def aggregate(rows: list[dict[str, Any]], variant: str) -> dict[str, Any]:
    subset = [r for r in rows if r["variant"] == variant]
    numer = denom = fact_n = fact_d = 0
    per = []
    for r in subset:
        rc = r["recall_at_5"]
        fc = r["fact_coverage_top5"]
        numer += rc["numer"]
        denom += rc["denom"]
        fact_n += fc["numer"]
        fact_d += fc["denom"]
        per.append(
            {
                "probe_id": r["probe_id"],
                "search_query": r["search_query"],
                "recall_at_5": rc,
                "fact_coverage_top5": fc,
                "top5_ids": [t["chunk_id"] for t in r["top5"]],
                "elapsed_s": r["elapsed_s"],
            }
        )
    return {
        "variant": variant,
        "gold_recall_at_5": {
            "numer": numer,
            "denom": denom,
            "value": (numer / denom) if denom else 0.0,
        },
        "fact_coverage": {
            "numer": fact_n,
            "denom": fact_d,
            "value": (fact_n / fact_d) if fact_d else 0.0,
        },
        "per_probe": per,
    }


def main() -> int:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    paper_id = gold["paper_id"]
    settings = load_config()
    settings.retrieval.rerank.enabled = True
    t_load = time.perf_counter()
    runtime = build_runtime(settings=settings, llm=MockLLM())
    load_s = time.perf_counter() - t_load
    active = (ROOT / "data" / "chunks" / "ACTIVE").read_text(encoding="utf-8").strip()

    rows: list[dict[str, Any]] = []
    candidate_k = 30
    channel_k = 200
    top_k = 5
    probes = gold["probes"]
    total = len(probes) * 2
    step = 0
    for probe in probes:
        pid = probe["probe_id"]
        question = probe["question"]
        gold_ids = list(probe["gold_chunk_ids"])
        facts = list(probe.get("gold_facts") or [])
        not_in = set(probe.get("not_in_index") or [])
        expanded = expand_query_for_retrieval(question)

        for variant, query in (("zh", question), ("zh_expand", expanded)):
            step += 1
            print(f"[{step}/{total}] {pid}:{variant} ...", flush=True)
            print(f"  query={query}", flush=True)
            row = run_one(
                runtime,
                probe_id=pid,
                variant=variant,
                original_question=question,
                search_query=query,
                paper_id=paper_id,
                gold_ids=gold_ids,
                not_in_index=not_in,
                gold_facts=facts,
                candidate_k=candidate_k,
                channel_k=channel_k,
                top_k=top_k,
            )
            rows.append(row)
            rc = row["recall_at_5"]
            fc = row["fact_coverage_top5"]
            print(
                f"  R@5={rc['numer']}/{rc['denom']} facts={fc['numer']}/{fc['denom']} "
                f"top5={ [t['chunk_id'] for t in row['top5']] } elapsed={row['elapsed_s']:.1f}s",
                flush=True,
            )

    out = {
        "note": "zh=中文原问不扩展；zh_expand=代码 expand_query_for_retrieval（非手工补答案词）",
        "baseline_on": f"{active}+bge-m3+rerank",
        "active_chunks": active,
        "rerank_enabled": True,
        "candidate_k": candidate_k,
        "channel_k": channel_k,
        "load_s": load_s,
        "summary_zh": aggregate(rows, "zh"),
        "summary_zh_expand": aggregate(rows, "zh_expand"),
        "rows": rows,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== summaries ===", flush=True)
    for key in ("summary_zh", "summary_zh_expand"):
        s = out[key]
        g = s["gold_recall_at_5"]
        f = s["fact_coverage"]
        print(
            f"{key}: gold_R@5={g['numer']}/{g['denom']} facts={f['numer']}/{f['denom']}",
            flush=True,
        )
        for p in s["per_probe"]:
            print(
                f"  {p['probe_id']}: R@5={p['recall_at_5']['numer']}/{p['recall_at_5']['denom']} "
                f"facts={p['fact_coverage_top5']['numer']}/{p['fact_coverage_top5']['denom']} "
                f"q={p['search_query']}",
                flush=True,
            )
    print(f"wrote {OUT_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
