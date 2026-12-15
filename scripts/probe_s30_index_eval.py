"""S30：切块/索引候选策略的离线检索 A/B（不调用 LLM）。

只读 ``data/chunks/ACTIVE`` 与 ``storage/vector_db/vector_index.json`` 的基线，
在内存里按候选策略翻转短段落的 ``indexable`` 标记（不写回任何 chunk / 索引产物），
复用本地 BGE-M3 + bge-reranker-v2-m3 与生产相同的 hybrid/candidate_k=30/top_k=5 口径。

输出写到 ``data/evaluation/s30_eval_<policy>.json``（已忽略，不进版本库）。

用法：
    python scripts/probe_s30_index_eval.py --policy baseline --sets dev,heldout
    python scripts/probe_s30_index_eval.py --policy substantive90 --sets dev
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401

from src.chunking.store import load_artifacts
from src.config.settings import load_config
from src.embedding.vector_store import InMemoryVectorStore
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.bm25_search import BM25Searcher
from src.retrieval.index_text import render_index_text
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.vector_search import VectorSearcher
from src.schemas.chunk import BlockType, Chunk

GOLD = json.loads((ROOT / "data/evaluation/s24_gold.json").read_text(encoding="utf-8"))
HELD = json.loads((ROOT / "data/evaluation/s29_heldout.json").read_text(encoding="utf-8"))
EVAL19 = ROOT / "data/evaluation/s29_eval19_v2.json"
INDEX_PATH = ROOT / "storage/vector_db/vector_index.json"


def _prose_ok(text: str, min_chars: int, require_anchor: bool) -> bool:
    t = text.strip()
    if len(t) < min_chars:
        return False
    if "@" in t or "http" in t.lower():
        return False
    if t[-1] not in ".!?:":
        return False
    if not (t[0].isupper() or t[0] in "$•-–—" or t[0].isdigit()):
        return False
    words = re.findall(r"[A-Za-z]{2,}", t)
    if len(words) < 6 or sum(1 for w in words if w.islower()) < 3:
        return False
    if require_anchor:
        # 实体/技术锚点：缩写、数字、公式，或句中大写专名（排除句首词）
        tokens = t.split()
        has_proper_mid = any(
            len(w) > 1 and w[0].isupper() and w[1:].islower() for w in tokens[1:]
        )
        if not (re.search(r"[A-Z]{2,}", t) or "$" in t or re.search(r"\d", t) or has_proper_mid):
            return False
    return True


def flip_indexable(chunks: list[Chunk], policy: str) -> tuple[list[Chunk], list[str]]:
    """按策略返回新的 chunks 列表（仅改 indexable 标记）与新增可索引的 chunk_id。"""

    if policy == "baseline":
        return chunks, []
    if policy.startswith("substantive"):
        # substantive90 / substantive90_plain / substantive80 / substantive100
        match = re.match(r"substantive(\d+)(_plain)?$", policy)
        if not match:
            raise ValueError(f"未知 policy: {policy}")
        min_chars = int(match.group(1))
        require_anchor = match.group(2) is None
        added: list[str] = []
        out: list[Chunk] = []
        for chunk in chunks:
            if (
                chunk.metadata.get("level") == "child"
                and chunk.block_type is BlockType.PARAGRAPH
                and chunk.metadata.get("indexable") is not True
                and chunk.metadata.get("zone") == "body"
                and _prose_ok(chunk.content, min_chars, require_anchor)
            ):
                updated = dict(chunk.metadata)
                updated["indexable"] = True
                chunk = chunk.model_copy(update={"metadata": updated})
                added.append(chunk.chunk_id)
            out.append(chunk)
        return out, added
    raise ValueError(f"未知 policy: {policy}")


def build_candidate_store(
    runtime: Any, baseline_chunks: list[Chunk], candidate_chunks: list[Chunk]
) -> tuple[InMemoryVectorStore, list[Chunk], dict[str, int]]:
    """复用基线向量，只为新增可索引块编码；返回候选库、候选索引块与统计。"""

    base_store = InMemoryVectorStore(INDEX_PATH)
    base_items = dict(base_store._items)
    candidate_indexable = [c for c in candidate_chunks if c.metadata.get("indexable") is True]
    ids = {c.chunk_id for c in candidate_indexable}
    cand = InMemoryVectorStore()
    reused = 0
    for cid, item in base_items.items():
        if cid in ids:
            # 用候选 chunk 对象（内容一致）但沿用基线向量
            chunk = next(c for c in candidate_indexable if c.chunk_id == cid)
            cand._items[cid] = (chunk, item[1])
            reused += 1
    new_chunks = [c for c in candidate_indexable if c.chunk_id not in base_items]
    if new_chunks:
        embedder = runtime.vector_searcher.embedder
        texts = [render_index_text(c) for c in new_chunks]
        vectors = embedder.encode(texts)
        cand.add_documents(new_chunks, vectors)
    stats = {
        "baseline_indexable": len(base_items),
        "candidate_indexable": len(candidate_indexable),
        "reused_vectors": reused,
        "new_encoded": len(new_chunks),
    }
    return cand, candidate_indexable, stats


def _tasks_for(sets: list[str]) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    if "dev" in sets:
        for p in GOLD["probes"]:
            tasks.append(
                {
                    "set": "dev",
                    "probe_id": p["probe_id"],
                    "question": p["question"],
                    "paper_id": GOLD["paper_id"],
                    "gold_chunk_ids": list(p["gold_chunk_ids"]),
                    "gold_facts": list(p.get("gold_facts") or []),
                }
            )
    if "heldout" in sets:
        for p in HELD["probes"]:
            tasks.append(
                {
                    "set": "heldout",
                    "probe_id": p["probe_id"],
                    "question": p["question"],
                    "paper_id": HELD["paper_id"],
                    "gold_chunk_ids": list(p["gold_chunk_ids"]),
                    "gold_facts": list(p.get("gold_facts") or []),
                }
            )
    if "19" in sets:
        data = json.loads(EVAL19.read_text(encoding="utf-8"))
        for t in data["tasks"]:
            tasks.append(
                {
                    "set": "19",
                    "probe_id": f"{t['paper_id']}:{t['field']}",
                    "question": t["question"],
                    "paper_id": t["paper_id"],
                    "gold_chunk_ids": list(t["gold_chunk_ids"]),
                    "gold_facts": [],
                }
            )
    return tasks


def _save(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="S30 切块/索引候选策略离线检索 A/B")
    parser.add_argument("--policy", required=True, help="baseline | substantive90 等")
    parser.add_argument("--sets", default="dev", help="dev,heldout,19（逗号分隔）")
    args = parser.parse_args()
    sets = [s.strip() for s in args.sets.split(",") if s.strip()]

    settings = load_config()
    t0 = time.monotonic()
    runtime = build_runtime(settings, llm=MockLLM())
    load_s = time.monotonic() - t0
    children, _parents, report = load_artifacts()
    baseline_chunks = list(children)
    candidate_chunks, added = flip_indexable(baseline_chunks, args.policy)
    cand_store, candidate_indexable, stats = build_candidate_store(
        runtime, baseline_chunks, candidate_chunks
    )
    runtime.vector_searcher = VectorSearcher(runtime.vector_searcher.embedder, cand_store)
    index_texts = [render_index_text(c) for c in candidate_indexable]
    bm25 = BM25Searcher(candidate_indexable, texts=index_texts)
    runtime.bm25_searcher = bm25

    out_path = ROOT / f"data/evaluation/s30_eval_{args.policy}.json"
    tasks = _tasks_for(sets)
    data: dict[str, Any] = {
        "schema": 1,
        "policy": args.policy,
        "sets": sets,
        "chunk_version": (ROOT / "data/chunks/ACTIVE").read_text(encoding="utf-8").strip(),
        "load_s": round(load_s, 2),
        "variant_stats": stats,
        "added_chunk_ids": added,
        "source_report_generated_at": report.get("generated_at"),
        "rows": [],
    }
    if out_path.exists():
        old = json.loads(out_path.read_text(encoding="utf-8"))
        if old.get("policy") == args.policy and old.get("variant_stats") == stats:
            data = old
            data["sets"] = sorted(set(data.get("sets", [])) | set(sets))
    done = {r["key"] for r in data.get("rows", [])}
    _save(out_path, data)
    print(
        f"BUILD {load_s:.1f}s policy={args.policy} stats={stats} added={len(added)} tasks={len(tasks)}",
        flush=True,
    )

    for task in tasks:
        key = f"{task['set']}:{task['probe_id']}"
        if key in done:
            continue
        ts = time.monotonic()
        matched = runtime._retrieve(task["question"], "hybrid", 30, paper_id=task["paper_id"])
        elapsed = time.monotonic() - ts
        ranked_ids = [m.child.chunk_id for m in matched]
        top5 = [
            {
                "rank": idx + 1,
                "chunk_id": m.child.chunk_id,
                "rerank_score": round(float(m.child.metadata.get("rerank_score", 0.0)), 4),
                "content": m.child.content,
                "section_path": m.child.metadata.get("section_path"),
            }
            for idx, m in enumerate(matched[:5])
        ]
        gold = task["gold_chunk_ids"]
        ranks = {g: (ranked_ids.index(g) + 1 if g in ranked_ids else None) for g in gold}
        first_rank = min((r for r in ranks.values() if r is not None), default=None)
        hit = set(gold) & set(ranked_ids[:5])
        joined = "\n".join(m["content"] for m in top5).casefold()
        fact_hits = [f for f in task["gold_facts"] if f.casefold() in joined]
        row = {
            "key": key,
            "set": task["set"],
            "probe_id": task["probe_id"],
            "question": task["question"],
            "search_query": expand_query_for_retrieval(task["question"]),
            "gold_chunk_ids": gold,
            "gold_ranks_top30": ranks,
            "gold_hit5": sorted(hit),
            "recall_at_5": [len(hit), len(gold)],
            "fact_hits": fact_hits,
            "fact_coverage": [len(fact_hits), len(task["gold_facts"])],
            "first_gold_rank": first_rank,
            "mrr": round(1.0 / first_rank, 4) if first_rank else 0.0,
            "top5": top5,
            "elapsed_s": round(elapsed, 2),
        }
        data["rows"].append(row)
        _save(out_path, data)
        print(
            f"{task['set']}:{task['probe_id']} gold5={len(hit)}/{len(gold)} "
            f"facts={len(fact_hits)}/{len(task['gold_facts'])} rank={first_rank} "
            f"top5={[m['chunk_id'] for m in top5]} {elapsed:.1f}s",
            flush=True,
        )

    # 汇总指定 sets
    for s in sets:
        subset = [r for r in data["rows"] if r["set"] == s]
        if not subset:
            continue
        rec_n = sum(r["recall_at_5"][0] for r in subset)
        rec_d = sum(r["recall_at_5"][1] for r in subset)
        fact_n = sum(r["fact_coverage"][0] for r in subset)
        fact_d = sum(r["fact_coverage"][1] for r in subset)
        mrr = sum(r["mrr"] for r in subset) / len(subset)
        print(
            f"SUMMARY {s}: n={len(subset)} recall@5={rec_n}/{rec_d} "
            f"facts={fact_n}/{fact_d} MRR={mrr:.4f}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
