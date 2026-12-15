"""S29 阶段5：19 篇全量离线 gold 检索评估（按抽取实体名提问，不调用 LLM）。

每题取该论文 datasets/metrics 中一个带 evidence.quote 且能定位到索引块的条目，
用实体名构造问题（如「该论文中 Exact Match (EM) 评价指标的定义是什么？」），
gold = 包含该 quote 的索引块。检索按 paper_id 过滤、hybrid + rerank、返回 top30
（与生产 candidate_k=30 同序），记录 gold 在 top30 的真实排名、Hit@5 / MRR@5。
"""
from __future__ import annotations

import glob
import json
import sys
import time
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401

from src.chunking.store import load_artifacts
from src.config.settings import load_config
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.text_utils import normalize_for_match

OUT = ROOT / "data/evaluation/s29_eval19_v2.json"


def find_gold_chunk(paper_chunks, quote: str):
    nq = normalize_for_match(str(quote))
    if len(nq) < 15:
        return None
    texts = [(c.chunk_id, normalize_for_match(c.content)) for c in paper_chunks]
    for needle in (nq, nq[:120], nq[:80], nq[:60]):
        if len(needle) < 15:
            continue
        hit = next((cid for cid, text in texts if needle in text), None)
        if hit:
            return hit
    return None


def main() -> int:
    children, _, _ = load_artifacts()
    by_paper: dict[str, list] = {}
    for chunk in children:
        if chunk.metadata.get("indexable"):
            by_paper.setdefault(chunk.paper_id, []).append(chunk)

    tasks = []
    for path in sorted(glob.glob(str(ROOT / "data/extraction/*.json"))):
        paper = json.loads(Path(path).read_text(encoding="utf-8"))["paper"]
        pid = paper["paper_id"]
        chunks = by_paper.get(pid, [])
        for field, template in (
            ("datasets", "该论文中 {name} 在数据或语料方面起什么作用？"),
            ("metrics", "该论文中 {name} 评价指标的定义是什么？"),
        ):
            for item in paper.get(field) or []:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                quote = ((item.get("evidence") or {}).get("quote")) or ""
                if not name:
                    continue
                gold = find_gold_chunk(chunks, quote)
                if not gold:
                    continue
                tasks.append(
                    {
                        "paper_id": pid,
                        "field": field,
                        "name": name,
                        "question": template.format(name=name),
                        "gold_chunk_ids": [gold],
                    }
                )
                break  # 每篇每字段 1 题

    settings = load_config()
    t0 = time.monotonic()
    runtime = build_runtime(settings, llm=MockLLM())
    build_s = time.monotonic() - t0
    print(f"BUILD {build_s:.1f}s tasks={len(tasks)}", flush=True)

    data = {"schema": 1, "build_runtime_s": round(build_s, 2), "note": "离线检索评估，不调用 LLM", "tasks": tasks, "rows": []}
    if OUT.exists():
        old = json.loads(OUT.read_text(encoding="utf-8"))
        if old.get("tasks") == tasks:
            data["rows"] = old.get("rows", [])
    done = {(r["paper_id"], r["field"]) for r in data["rows"]}
    for task in tasks:
        if (task["paper_id"], task["field"]) in done:
            continue
        ts = time.monotonic()
        matched = runtime._retrieve(task["question"], "hybrid", 30, paper_id=task["paper_id"])
        elapsed = time.monotonic() - ts
        ranked = [m.child.chunk_id for m in matched]
        gold = task["gold_chunk_ids"]
        ranks = {g: (ranked.index(g) + 1 if g in ranked else None) for g in gold}
        first = min((r for r in ranks.values() if r is not None), default=None)
        top5 = ranked[:5]
        row = {
            "paper_id": task["paper_id"],
            "field": task["field"],
            "name": task["name"],
            "question": task["question"],
            "gold_chunk_ids": gold,
            "gold_ranks_top30": ranks,
            "top5": top5,
            "hit_at_5": bool(first and first <= 5),
            "in_top30": first is not None,
            "first_gold_rank": first,
            "mrr": round(1.0 / first, 4) if first else 0.0,
            "elapsed_s": round(elapsed, 2),
        }
        data["rows"].append(row)
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(
            f"{task['paper_id']} {task['field']:8s} rank={first} hit5={row['hit_at_5']} elapsed={elapsed:.1f}s",
            flush=True,
        )

    rows = data["rows"]
    for field in ("datasets", "metrics", "all"):
        subset = [r for r in rows if field == "all" or r["field"] == field]
        if not subset:
            continue
        hit = sum(1 for r in subset if r["hit_at_5"])
        in30 = sum(1 for r in subset if r["in_top30"])
        print(
            f"SUMMARY {field}: hit@5={hit}/{len(subset)} ({hit/len(subset):.1%}) "
            f"in_top30={in30}/{len(subset)} MRR={sum(r['mrr'] for r in subset)/len(subset):.4f} "
            f"avg_s={sum(r['elapsed_s'] for r in subset)/len(subset):.1f}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
