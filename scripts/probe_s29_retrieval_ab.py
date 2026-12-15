"""S29 阶段1：离线重排输入 A/B（不调用 LLM）。开发集 5 题 + held-out 5 题。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401

from src.config.settings import load_config
from src.fusion.deduplicator import deduplicate_results
from src.fusion.rank_fusion import rrf_fusion
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.bm25_search import bm25_search
from src.retrieval.index_text import render_context_text
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.reranker import render_rerank_text
from src.retrieval.vector_search import vector_search
from src.text_utils import normalize_for_match

OUT = ROOT / "data/evaluation/s29_rerank_variants.json"
GOLD = json.loads((ROOT / "data/evaluation/s24_gold.json").read_text(encoding="utf-8"))
HELD = json.loads((ROOT / "data/evaluation/s29_heldout.json").read_text(encoding="utf-8"))
PROBES = [p for p in GOLD["probes"]] + [p for p in HELD["probes"]]


def last_heading_text(item) -> str:
    meta = item.metadata or {}
    title = normalize_for_match(str(meta.get("paper_title") or "")).casefold()
    path = meta.get("section_path") or []
    parts: list[str] = []
    seen: set[str] = set()
    for raw in path:
        s = str(raw).strip()
        if not s:
            continue
        key = normalize_for_match(s).casefold()
        if key in seen or (title and key == title):
            continue
        seen.add(key)
        parts.append(s)
    head = parts[-1] if parts else ""
    cap = meta.get("caption_text")
    if str(meta.get("block_type")) in {"table", "table_caption", "figure_caption"} and cap:
        head = f"{head}\nCaption: {cap}".strip()
    return f"{head}\n{item.content}" if head else item.content


def variant_text(item, variant: str) -> str:
    if variant == "V0_current":
        return render_rerank_text(item)
    if variant == "V1_content_only":
        return item.content
    if variant == "V2_last_heading":
        return last_heading_text(item)
    raise ValueError(variant)


VARIANTS = ["V0_current", "V1_content_only", "V2_last_heading"]


def save(data) -> None:
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT)


def main() -> int:
    data = {"schema": 1, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "rows": []}
    if OUT.exists():
        data = json.loads(OUT.read_text(encoding="utf-8"))
    done = {(r["probe_id"], r["probe_set"]) for r in data.get("rows", [])}
    settings = load_config()
    t0 = time.monotonic()
    runtime = build_runtime(settings, llm=MockLLM())
    data["load_s"] = round(time.monotonic() - t0, 2)
    data["config_note"] = {
        "rerank_enabled": settings.retrieval.rerank.enabled,
        "candidate_k": settings.retrieval.rerank.candidate_k,
        "rrf_k": settings.retrieval.rrf_k,
    }
    save(data)
    print(f"BUILD {data['load_s']}s", flush=True)
    reranker = runtime.reranker
    assert reranker is not None
    for probe in PROBES:
        pset = "dev" if probe["probe_id"].startswith("Q") else "heldout"
        if (probe["probe_id"], pset) in done:
            print(f"skip {probe['probe_id']}", flush=True)
            continue
        q = probe["question"]
        search_query = expand_query_for_retrieval(q)
        ts = time.monotonic()
        vlist = vector_search(search_query, 30, searcher=runtime.vector_searcher, paper_id="P002")
        blist = bm25_search(search_query, 30, searcher=runtime.bm25_searcher, paper_id="P002")
        fused = rrf_fusion([vlist, blist], k=settings.retrieval.rrf_k)
        fused = [x for x in fused if x.paper_id == "P002"]
        pool = deduplicate_results(fused)
        vmap = {x.chunk_id: (i + 1, x.score) for i, x in enumerate(vlist)}
        bmap = {x.chunk_id: (i + 1, x.score) for i, x in enumerate(blist)}
        pool_ids = [x.chunk_id for x in pool]
        row = {
            "probe_id": probe["probe_id"],
            "probe_set": pset,
            "question": q,
            "search_query": search_query,
            "gold_chunk_ids": probe.get("gold_chunk_ids", []),
            "gold_facts": probe.get("gold_facts", []),
            "pool_size": len(pool),
            "pool_build_s": round(time.monotonic() - ts, 2),
            "pool": [],
            "variants": {},
        }
        for rank, item in enumerate(pool, start=1):
            row["pool"].append(
                {
                    "chunk_id": item.chunk_id,
                    "rrf_rank": rank,
                    "rrf_score": item.score,
                    "vector_rank": vmap.get(item.chunk_id, (None, None))[0],
                    "vector_score": vmap.get(item.chunk_id, (None, None))[1],
                    "bm25_rank": bmap.get(item.chunk_id, (None, None))[0],
                    "bm25_score": bmap.get(item.chunk_id, (None, None))[1],
                    "block_type": item.metadata.get("block_type"),
                    "content_len": len(item.content.strip()),
                    "content": item.content,
                    "section_path": item.metadata.get("section_path"),
                }
            )
        for variant in VARIANTS:
            ts = time.monotonic()
            texts = [variant_text(item, variant) for item in pool]
            scores = reranker.score(search_query, texts)
            order = sorted(range(len(pool)), key=lambda i: (-scores[i], i))
            rank_of = {pool[i].chunk_id: r + 1 for r, i in enumerate(order)}
            row["variants"][variant] = {
                "scores": {pool[i].chunk_id: float(scores[i]) for i in range(len(pool))},
                "ranks": rank_of,
                "top5": [pool[i].chunk_id for i in order[:5]],
                "elapsed_s": round(time.monotonic() - ts, 2),
            }
            print(f"{probe['probe_id']} {variant} top5={row['variants'][variant]['top5']} {row['variants'][variant]['elapsed_s']}s", flush=True)
        data["rows"].append(row)
        save(data)
    print("DONE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
