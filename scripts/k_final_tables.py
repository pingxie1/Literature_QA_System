"""Offline K1 paper tables from immutable rankings and PDF judgments."""
import argparse
import csv
import json
import shutil
from collections import Counter
from pathlib import Path
from statistics import mean

from _bootstrap import ROOT
from src.evaluation.kg_metrics import recall_at_k, mrr_at_k, ndcg_at_k

H = ROOT / "storage/logs/k1_h_offline"
I = ROOT / "storage/logs/k1_i_retrieval/I_FINAL_20261220_010332"
J = ROOT / "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line]


def table(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        for row in rows:
            w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                        for k, v in row.items()})


def historical(out):
    for path in (J/"analysis/tables").glob("*.csv"):
        if path.name.startswith(("table03", "table04", "table05", "table06a", "table07", "table08", "table09")):
            shutil.copyfile(path, out/path.name)
    stats = read(ROOT/"data/graph/curated/v1/manifest.json")["stats"]
    counts = read(ROOT/"data/chunks/v3_s30/build_report.json")["counts"]
    table(out/"scale.csv", [dict(papers=read(ROOT/"data/metadata/ingest_manifest.json")["paper_count"],
          **{k: v for k, v in stats.items() if type(v) is int},
          **{k: v for k, v in counts.items() if type(v) is int},
          review_count=stats["relation_reviewed"]+stats["b2_reviewed"])])
    table(out/"cites_by_source.csv", [dict(paper_id=f"P{i:03}", cites=stats["source_paper_counts"].get(f"P{i:03}", 0))
                                      for i in range(1, 20)])
    timings, negatives, raw, natural = [], [], [], []
    for stage, folder, size in (("I", I/"run", 41), ("I+", I/"run_supplement", 12), ("J", J/"run", 80)):
        rows = lines(folder/"results.jsonl")
        assert len(rows) == size == len({r["task_key"] for r in rows})
        runtime = read(folder/"summary.json")["runtime"]
        timings.append(dict(stage=stage, n=size, load_s=runtime["load_seconds"],
                            mean_retrieval_s=mean(r["elapsed_seconds"] for r in rows),
                            mean_rerank_s=mean(r["timings"]["rerank"] for r in rows),
                            degraded=sum(bool(r["graph_degradation"]) for r in rows),
                            kg=runtime["kg_capability"]))
        for r in rows:
            raw.append(dict(stage=stage, plan=r["plan"], question_id=r["question_id"],
                            group=r["task_case"], seconds=r["elapsed_seconds"], **r["timings"],
                            route=r["resolve_reason"], ids=r["final_result_ids"]))
            if r["task_case"] == "natural":
                natural.append((stage, r))
        for plan in sorted({r["plan"] for r in rows if r["task_case"] == "citation_negative"}):
            group = [r for r in rows if r["plan"] == plan and r["task_case"] == "citation_negative"]
            hits = sum(bool(r["final_graph_ranks"]) for r in group)
            negatives.append(dict(stage=stage, plan=plan, n=len(group), false_hits=hits, rate=hits/len(group)))
    table(out/"timings.csv", timings)
    table(out/"retrieval_133.csv", raw)
    table(out/"negatives.csv", negatives)
    for suffix in ("AC", "D"):
        rows = lines(H/f"H2_ALL48_paper_topk5_{suffix}/per_question.jsonl")
        natural.extend(("H", r) for r in rows)
    return natural


def sensitivity(out, natural, reviews):
    by_id = {x["question_id"]: x for x in reviews}
    assert len(by_id) == 48
    detail = []
    for stage, row in natural:
        review = by_id[row["question_id"]]
        original = row["gold_chunk_ids"]
        assert set(original) == set(review["gold_chunk_ids"])
        ranked = row["final_chunk_ids"]
        for version, gold in (("original", original),
                              ("union", sorted(set(original+review["suggested_chunk_ids"])))):
            detail.append(dict(stage=stage, plan=row["plan"], split=review["split"],
                               question_id=row["question_id"], gold_version=version,
                               decision=review["agent_review_decision"], ranked=ranked, gold=gold,
                               recall=recall_at_k(ranked, gold, 5), mrr=mrr_at_k(ranked, gold, 5),
                               ndcg=ndcg_at_k(ranked, gold, 5)))
    table(out/"sensitivity_detail.csv", detail)
    summary = []
    for stage, plan, version in sorted(set((r["stage"], r["plan"], r["gold_version"]) for r in detail)):
        rows = [r for r in detail if (r["stage"], r["plan"], r["gold_version"]) == (stage, plan, version)]
        for split in (["all","dev","heldout"] if stage == "H" else [rows[0]["split"]]):
            group = [r for r in rows if split == "all" or r["split"] == split]
            for decision in ["all"] + sorted(set(r["decision"] for r in group)):
                sub = [r for r in group if decision == "all" or r["decision"] == decision]
                summary.append(dict(stage=stage, plan=plan, split=split, gold_version=version,
                                    decision=decision, n=len(sub),
                                    **{k: mean(r[k] for r in sub) for k in ("recall", "mrr", "ndcg")}))
    table(out/"sensitivity.csv", summary)
    table(out/"review_counts.csv", [dict(split=s, decision=d, n=n) for (s, d), n in sorted(
        Counter((r["split"],r["agent_review_decision"]) for r in reviews).items())])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    run = parser.parse_args().run
    dest = run/"thesis"
    dest.mkdir(exist_ok=True)
    natural = historical(dest)
    if (dest/"pdf_review_48.json").exists():
        sensitivity(dest, natural, read(dest/"pdf_review_48.json"))
