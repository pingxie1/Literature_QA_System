"""离线构建 V2 图谱。支持隔离输入输出路径，默认禁止覆盖正式 full/shadow/curated 目录。"""
import argparse
import csv
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from _bootstrap import ROOT
from src.chunking.store import load_artifacts, load_artifacts_from_dir
from src.corpus.isolation import assert_isolated_target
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


def spot_check(docs, path=None):
    rng = random.Random(20261223)
    path = Path(path) if path else (ROOT / "storage/logs/kg_v2_spot_check.csv")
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
    parser.add_argument("--version", choices=["v2", "v3"], default="v2")
    parser.add_argument("--chunks-version", default=VERSION)
    parser.add_argument("--chunks-dir", default="", help="隔离切块目录（包含 chunks.jsonl / parents.jsonl）")
    parser.add_argument("--output-dir", default="", help="隔离输出目录（未指定时默认指向正式目录，会被保护拦截）")
    parser.add_argument("--extraction-dir", default="", help="可选结构化抽取 JSON 目录")
    parser.add_argument("--review-dir", default="", help="可选 V2 核验表目录")
    parser.add_argument("--metadata-dir", default="", help="可选复核元数据目录（<pid>/manifest.json）")
    parser.add_argument("--spot-check-out", default="", help="可选抽查 CSV 输出路径")
    parser.add_argument("--allow-formal", action="store_true", help="显式允许写入正式 data/graph/v2/full")
    args = parser.parse_args()

    v3 = args.version == "v3"
    default_dir = GRAPH_DIR / "v3/full" if v3 else OUTPUT
    out_dir = Path(args.output_dir) if args.output_dir else default_dir
    assert_isolated_target(out_dir, allow_formal=args.allow_formal and not v3)
    spot_path = Path(args.spot_check_out) if args.spot_check_out else (
        out_dir / f"kg_{args.version}_spot_check.csv" if args.output_dir or v3 else (ROOT / "storage/logs/kg_v2_spot_check.csv")
    )
    if args.all:
        assert_isolated_target(spot_path, allow_formal=args.allow_formal and not v3)

    if args.chunks_dir:
        chunks, _, _ = load_artifacts_from_dir(Path(args.chunks_dir))
    else:
        chunks, _, _ = load_artifacts(args.chunks_version)
    if v3:
        from src.config.settings import load_config
        from src.extraction.definition_channel import load_entries
        from src.extraction.definition_graph import append_definitions
        directory = ROOT / load_config().retrieval.definition_channel.definitions_dir / args.chunks_version
        definitions = load_entries(directory, args.chunks_version, chunks)
    extraction_dir = Path(args.extraction_dir) if args.extraction_dir else (ROOT / "data/extraction")
    inputs = {p.name[:4]: read(p) for p in sorted(extraction_dir.glob("P???_*.json"))}
    titles = {normalized_key(v["paper"]["title"]["value"]): k for k, v in inputs.items()}
    ids = [args.paper] if args.paper else [f"P{i:03}" for i in range(1, 21)]
    docs, rows, mapping = [], [], []
    for pid in ids:
        extraction = inputs[pid]
        if args.review_dir:
            table = load_review_table(pid, extraction["paper"], path=Path(args.review_dir) / f"{pid}.json")
        else:
            table = load_review_table(pid, extraction["paper"])
        own = [c for c in chunks if c.paper_id == pid]
        if not own:
            raise ValueError(f"{args.chunks_dir or args.chunks_version} 缺少 {pid}")
        context = build_context(pid, PROFILE_AUTO, chunks=own)
        seed = build_reviewed_seed(extraction, table, context.blocks)
        cites = build_cites(pid, own, corrections=table["citations"], corpus_titles=titles,
                            superscript=table.get("superscript_citations", False))
        merged = merge_channels(pid, seed, cites)
        if v3:
            append_definitions(merged, definitions)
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
    if v3:
        result["definitions_sha256"] = read(directory / "manifest.json")["sha256"]
    if totals["errors"] or (v3 and totals["warnings"]) or not all(r["ok"] for r in mapping):
        return 1
    registry = read(GRAPH_DIR / "aliases/global_registry.json")
    if not args.all:
        # 部分重建时沿用其余论文以保持全局索引与逐篇产物一致。
        other = [read(p) for p in sorted(out_dir.glob("P???_graph.json")) if p.name[:4] not in ids]
    else:
        other = []
    corpus = sorted(docs + other, key=lambda d: d["paper_id"])
    index = build_global_index(corpus, registry)
    validate_global_index(index, corpus, registry)
    result["global_counts"] = count_shared(index)
    print("R15", result["global_counts"])
    out_dir.mkdir(exist_ok=True, parents=True)
    write(out_dir / "global_index.json", index)
    for doc in docs:
        write(out_dir / (doc["paper_id"] + "_graph.json"), doc)
    if args.all:
        write(out_dir / "extraction_report.json", result)
        write(out_dir / "global_candidates.json", list(candidates(docs)))
        write(out_dir / "k1_crosswalk.json", mapping)
        spot_check(docs, path=spot_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
