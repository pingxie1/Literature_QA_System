"""构建可重复抽样的 V3 工作表。再次运行保留证据未变的复核结论。"""
import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

if __package__:
    from ._bootstrap import ROOT
else:
    from _bootstrap import ROOT

from src.chunking.store import load_artifacts
from src.paths import GRAPH_DIR

FULL = GRAPH_DIR / "v2/full"
SHEET = ROOT / "storage/logs/kg_v3_review.csv"
STATS = SHEET.with_name("kg_v3_precision.json")
FIELDS = ("row_id kind paper relation_type source target pdf_pages quotes basis "
          "agent_verdict agent_reason agent_fix disputed human_verdict human_note").split()
OPS = {"exclude_entry", "set_relation", "reject_applied_to", "reject_citation", "cite_surface", "not_cited"}


def read_sheet(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len({r["row_id"] for r in rows}) != len(rows):
        raise ValueError("重复行键")
    return rows


def row(kind, pid, relation, source, target, quotes, pages, basis):
    key = json.dumps([pid, relation, source, target], ensure_ascii=False)
    uid = pid + "-" + hashlib.sha256(key.encode()).hexdigest()[:14]
    return dict.fromkeys(FIELDS, "") | dict(
        row_id=uid, kind=kind, paper=pid, relation_type=relation, source=source, target=target,
        pdf_pages=",".join(map(str, sorted(set(pages)))), quotes="\n".join(quotes), basis=basis)


def issue_quotes(issue, chunks):
    meta = issue.get("metadata", {})
    marks = meta.get("surfaces") or [meta.get("surface")]
    quotes, pages = [], []
    for mark in filter(None, marks):
        chunk = next((c for c in chunks if mark in c.content
                      and c.metadata.get("zone") != "references"), None)
        if chunk:
            start = chunk.content.index(mark)
            quotes.append(chunk.content[max(0, start-65):start+len(mark)+65])
            pages.extend([chunk.page] if chunk.page else [])
        else:
            quotes.append(mark)
    return quotes or [issue["description"]], pages


def sample(docs, chunks):
    buckets, issues = defaultdict(list), []
    for doc in docs:
        pid = doc["paper_id"]
        names = {e["entity_id"]: e["canonical_name"] for e in doc["entities"]}
        for r in doc["relations"]:
            kind, evidence = r["relation_type"], r["evidence"]
            buckets[kind].append(row(
                "spot_check", pid, kind, names[r["source_entity_id"]], names[r["target_entity_id"]],
                [e["evidence_text"] for e in evidence],
                [p for e in evidence for p in e.get("pdf_pages", [])], r.get("basis", "")))
        for issue in doc["review_items"]:
            quotes, pages = issue_quotes(issue, chunks.get(pid, []))
            labels = [names[i] for i in issue.get("related_entity_ids", []) if i in names]
            issues.append(row("review_item", pid, issue["issue_type"], labels[0] if len(labels) > 1
                              else doc["paper_title"], labels[-1] if labels else issue["description"],
                              quotes, pages, issue["description"]))
    result = []
    for kind, rows in sorted(buckets.items()):
        rows.sort(key=lambda r: r["row_id"])
        if kind not in {"PROPOSES", "APPLIED_TO"} and len(rows) > 40:
            rows = random.Random("20261223-" + kind).sample(rows, 40)
        result.extend(sorted(rows, key=lambda r: (r["paper"], r["target"], r["source"])))
    return result + issues


def disputed(r):
    return r["agent_verdict"] != "correct" or bool(r["agent_fix"])


def validate(row):
    verdict, human = row["agent_verdict"], row["human_verdict"]
    if verdict not in {"correct", "incorrect", "uncertain"} or not row["agent_reason"].strip():
        raise ValueError("缺少预审结论或理由 " + row["row_id"])
    if human not in {"", "agree", "disagree"}:
        raise ValueError("人工结论须为 agree 或 disagree")
    if human == "disagree" and verdict == "correct" and not row["human_note"].strip():
        raise ValueError("反对 correct 时请在 human_note 说明修正方式")
    fix = json.loads(row["agent_fix"] or "{}")
    if row["agent_fix"] and (not isinstance(fix, dict) or fix.get("op") not in OPS):
        raise ValueError("未知修改操作")
    return fix


def final_verdict(row):
    validate(row)
    verdict = row["agent_verdict"]
    if row["human_verdict"] == "disagree":
        return {"incorrect": "correct", "correct": "incorrect", "uncertain": "uncertain"}[verdict]
    return verdict


def statistics(rows):
    from math import sqrt
    groups = defaultdict(list)
    pending = human = 0
    for r in rows:
        result = final_verdict(r)
        pending += int(disputed(r) and not r["human_verdict"])
        human += bool(r["human_verdict"])
        if r["kind"] == "spot_check":
            groups[r["relation_type"]].append((r, result))
    metrics = {}
    for k, group in groups.items():
        n = len(group)
        hits = sum(v == "correct" for _, v in group)
        checked = sum(bool(r["human_verdict"]) for r, _ in group)
        p, z = hits / n, 1.959963984540054
        low = (p + z*z/(2*n) - z*sqrt(p*(1-p)/n + z*z/(4*n*n))) / (1 + z*z/n)
        metrics[k] = dict(total=n, correct=hits, precision=p, wilson_lower=max(0, low),
                          passed=low >= .85, human=checked, agent_only=n-checked)
    return dict(rows=len(rows), human=human, agent_only=len(rows)-human,
                pending=pending, relations=metrics)


def write_sheet(path, rows):
    previous = {r["row_id"]: r for r in read_sheet(path)} if path.exists() else {}
    seen = set()
    for r in rows:
        uid = r["row_id"]
        if uid in seen:
            raise ValueError(f"重复复核键 {uid}")
        seen.add(uid)
        old = previous.pop(uid, None)
        if old and all(r[k] == old[k] for k in ("quotes", "basis", "pdf_pages")):
            r.update({k: old[k] for k in FIELDS[9:]})
        elif old and old["human_verdict"]:
            raise ValueError(f"证据已变更，请另存工作表 {uid}")
        r["disputed"] = "yes" if disputed(r) else "no"
    if any(r["human_verdict"] for r in previous.values()):
        raise ValueError("新样本移除了人工复核行，请另存工作表")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--sheet", type=Path, default=SHEET)
    args = parser.parse_args()
    if args.stats:
        stats = statistics(read_sheet(args.sheet))
        STATS.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf8")
        print(stats)
        return
    chunks = defaultdict(list)
    version = json.loads((FULL / "extraction_report.json").read_text(encoding="utf8"))["chunks_version"]
    for c in load_artifacts(version)[0]:
        chunks[c.paper_id].append(c)
    docs = [json.loads(p.read_text(encoding="utf8")) for p in sorted(FULL.glob("P???_graph.json"))]
    rows = sample(docs, chunks)
    write_sheet(args.sheet, rows)
    print(args.sheet, len(rows))


if __name__ == "__main__":
    main()
