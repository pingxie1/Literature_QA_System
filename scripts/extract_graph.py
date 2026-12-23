"""离线构建 V2 图谱。只写 full，历史 shadow、Curated、ACTIVE 均只读。"""
import argparse
import csv
import hashlib
import json
import random
from collections import Counter

from _bootstrap import ROOT
from src.chunking.store import load_artifacts
from src.extraction.alias import load_review_table, normalized_key
from src.extraction.cites_channel import build_cites
from src.extraction.global_registry import build_global_index, candidates, count_shared, validate_global_index
from src.extraction.merge import cites_iou, merge_channels
from src.extraction.seed_channel import build_reviewed_seed
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.paths import GRAPH_DIR

OUTPUT = GRAPH_DIR / "v2" / "full"
BASELINE = ROOT.parent / "语料清理与复核系统/02_语料库/正式语料/知识图谱/P001_graph.json"
VERSION = "v3_s30_pages_p020"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")


def names(doc):
    return {e["entity_id"]: e["canonical_name"] for e in doc["entities"]}


def edges(doc, kind):
    labels = names(doc)
    return {(labels[r["source_entity_id"]].casefold(), labels[r["target_entity_id"]].casefold())
            for r in doc["relations"] if r["relation_type"] == kind}


def compare(doc, baseline):
    scores = {"cites": cites_iou(doc, baseline)}
    for kind in ("Method", "AUTHORED_BY", "PROPOSES", "USES", "USES_DATASET", "EVALUATES_WITH", "APPLIED_TO"):
        def targets(graph):
            if kind == "Method":
                return {e["canonical_name"].casefold() for e in graph["entities"] if e["entity_type"] == kind}
            return {(src if kind == "APPLIED_TO" else "", dst) for src, dst in edges(graph, kind)}
        expected, actual = targets(baseline), targets(doc)
        scores[kind] = dict(matches=len(expected & actual), total=len(expected),
                            recall=len(expected & actual) / len(expected) if expected else None,
                            missing=sorted(expected - actual), extra=sorted(actual - expected))
    return scores


def crosswalk(doc, table):
    labels = names(doc)
    links = {r["target_entity_id"]: r["relation_id"] for r in doc["relations"] if r["relation_type"] == "CITES"}
    for key, item in table["citations"].items():
        if not item.get("k1_id"):
            continue
        target = f"{doc['paper_id']}_CITED{int(key):03d}"
        fixed = item.get("resolved_target")
        ok = (target in links) == (item["decision"] == "CONFIRMED")
        yield dict(**item, reference_position=int(key), relation_id=links.get(target),
                   ok=ok and (not fixed or labels.get(target) == fixed))


def spot_check(docs):
    rng = random.Random(20261223)
    path = ROOT / "storage/logs/kg_v2_spot_check.csv"
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["paper", "id", "type", "source", "target", "pdf_pages", "quote", "basis"])
        for doc in docs:
            labels = names(doc)
            for kind in ("PROPOSES", "USES", "USES_DATASET", "EVALUATES_WITH", "APPLIED_TO"):
                rows = [r for r in doc["relations"] if r["relation_type"] == kind]
                if kind != "PROPOSES" and rows:
                    rows = rng.sample(rows, 1)
                for r in rows:
                    ev = r["evidence"][0]
                    writer.writerow([doc["paper_id"], r["relation_id"], kind, labels[r["source_entity_id"]],
                                     labels[r["target_entity_id"]], ev.get("pdf_pages"), ev["evidence_text"],
                                     r.get("basis", "")])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true")
    selection.add_argument("--paper", choices=[f"P{i:03}" for i in range(1, 21)])
    parser.add_argument("--chunks-version", default=VERSION)
    args = parser.parse_args()
    chunks, _, _ = load_artifacts(args.chunks_version)
    inputs = {p.name[:4]: read(p) for p in sorted((ROOT / "data/extraction").glob("P???_*.json"))}
    titles = {normalized_key(v["paper"]["title"]["value"]): k for k, v in inputs.items()}
    ids = [args.paper] if args.paper else [f"P{i:03}" for i in range(1, 21)]
    docs, rows, mapping = [], [], []
    for pid in ids:
        extraction = inputs[pid]
        table = load_review_table(pid, extraction["paper"])
        own = [c for c in chunks if c.paper_id == pid]
        if not own:
            raise ValueError(f"{args.chunks_version} 缺少 {pid}")
        context = build_context(pid, PROFILE_AUTO, chunks=own)
        seed = build_reviewed_seed(extraction, table, context.blocks)
        cites = build_cites(pid, own, corrections=table["citations"], corpus_titles=titles,
                            superscript=table.get("superscript_citations", False))
        merged = merge_channels(pid, seed, cites)
        validation = validate_doc(merged, context, profile=PROFILE_AUTO)
        doc = validation.patched_doc
        docs.append(doc)
        mapping.extend(crosswalk(doc, table))
        row = dict(paper_id=pid, entities=len(doc["entities"]), relations=len(doc["relations"]),
                   types=dict(Counter(r["relation_type"] for r in doc["relations"])),
                   citations=cites.coverage, reviews=len(doc["review_items"]),
                   errors=[x.as_dict() for x in validation.errors], warnings=len(validation.warnings))
        rows.append(row)
        print(pid, row["types"], "errors", len(row["errors"]), flush=True)
        for issue in validation.errors[:6]:
            print(issue.target_id, issue.message[:120])

    totals = {key: sum(row[key] for row in rows) for key in ("entities", "relations", "reviews", "warnings")}
    totals["errors"] = sum(len(row["errors"]) for row in rows)
    totals["papers"] = len(rows)
    totals["cites_19"] = sum(row["types"].get("CITES", 0) for row in rows if row["paper_id"] != "P020")
    result = dict(chunks_version=args.chunks_version, totals=totals, papers=rows)
    for field in ("confidence", "verified_by", "origin"):
        result[field + "_counts"] = dict(Counter(r[field] for doc in docs for r in doc["relations"]))
    if "P001" in ids:
        result["p001"] = compare(docs[0], read(BASELINE))
        result["baseline_sha256"] = hashlib.sha256(BASELINE.read_bytes()).hexdigest()
        print(result["p001"])
    print(totals, "K1 errors", [r["k1_id"] for r in mapping if not r["ok"]])
    if totals["errors"] or not all(r["ok"] for r in mapping):
        return 1
    registry = read(GRAPH_DIR / "aliases/global_registry.json")
    if not args.all:
        # 部分重建时沿用其余论文以保持全局索引与逐篇产物一致。
        other = [read(p) for p in sorted(OUTPUT.glob("P???_graph.json")) if p.name[:4] not in ids]
    else:
        other = []
    corpus = sorted(docs + other, key=lambda d: d["paper_id"])
    index = build_global_index(corpus, registry)
    validate_global_index(index, corpus, registry)
    result["global_counts"] = count_shared(index)
    print("R15", result["global_counts"])
    OUTPUT.mkdir(exist_ok=True, parents=True)
    write(OUTPUT / "global_index.json", index)
    for doc in docs:
        write(OUTPUT / (doc["paper_id"] + "_graph.json"), doc)
    if args.all:
        write(OUTPUT / "extraction_report.json", result)
        write(OUTPUT / "global_candidates.json", list(candidates(docs)))
        write(OUTPUT / "k1_crosswalk.json", mapping)
        spot_check(docs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
