"""Retest zh_expand only after vocab neutralization."""
from __future__ import annotations

import json
import time
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.query_expand import expand_query_for_retrieval

# reuse functions from probe module
import probe_s25_expand_eval as probe

OUT_PATH = ROOT / "data" / "evaluation" / "s25_expand_eval_retest.json"
GOLD_PATH = ROOT / "data" / "evaluation" / "s24_gold.json"


def main() -> int:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    paper_id = gold["paper_id"]
    settings = load_config()
    settings.retrieval.rerank.enabled = True
    t_load = time.perf_counter()
    runtime = build_runtime(settings=settings, llm=MockLLM())
    load_s = time.perf_counter() - t_load
    active = (ROOT / "data" / "chunks" / "ACTIVE").read_text(encoding="utf-8").strip()

    rows = []
    probes = gold["probes"]
    for i, probe_row in enumerate(probes, start=1):
        pid = probe_row["probe_id"]
        question = probe_row["question"]
        expanded = expand_query_for_retrieval(question)
        print(f"[{i}/{len(probes)}] {pid}:zh_expand ...", flush=True)
        print(f"  query={expanded}", flush=True)
        row = probe.run_one(
            runtime,
            probe_id=pid,
            variant="zh_expand",
            original_question=question,
            search_query=expanded,
            paper_id=paper_id,
            gold_ids=list(probe_row["gold_chunk_ids"]),
            not_in_index=set(probe_row.get("not_in_index") or []),
            gold_facts=list(probe_row.get("gold_facts") or []),
            candidate_k=30,
            channel_k=200,
            top_k=5,
        )
        rows.append(row)
        rc = row["recall_at_5"]
        fc = row["fact_coverage_top5"]
        print(
            f"  R@5={rc['numer']}/{rc['denom']} facts={fc['numer']}/{fc['denom']} "
            f"top5={[t['chunk_id'] for t in row['top5']]} elapsed={row['elapsed_s']:.1f}s",
            flush=True,
        )

    summary = probe.aggregate(rows, "zh_expand")
    out = {
        "note": "S25 词表中性化后的 zh_expand 复测（实现词表，非手工补答案）",
        "baseline_on": f"{active}+bge-m3+rerank",
        "active_chunks": active,
        "rerank_enabled": True,
        "candidate_k": 30,
        "load_s": load_s,
        "summary_zh_expand": summary,
        "rows": rows,
        "compare_to_pre_neutral_expand": {"gold_recall_at_5": "9/13", "fact_coverage": "12/13"},
        "compare_to_zh_baseline": {"gold_recall_at_5": "7/13", "fact_coverage": "11/13"},
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    g = summary["gold_recall_at_5"]
    f = summary["fact_coverage"]
    print(f"\nsummary_zh_expand: gold_R@5={g['numer']}/{g['denom']} facts={f['numer']}/{f['denom']}", flush=True)
    for p in summary["per_probe"]:
        print(
            f"  {p['probe_id']}: R@5={p['recall_at_5']['numer']}/{p['recall_at_5']['denom']} "
            f"facts={p['fact_coverage_top5']['numer']}/{p['fact_coverage_top5']['denom']} q={p['search_query']}",
            flush=True,
        )
    print("wrote", OUT_PATH, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
