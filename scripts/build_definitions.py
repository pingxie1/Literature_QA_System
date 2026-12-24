"""从切块和已落盘的抽取、图谱构建版本化定义索引。"""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from _bootstrap import ROOT

from src.chunking.store import active_version, load_artifacts
from src.config.settings import load_config
from src.corpus.isolation import assert_isolated_target
from src.extraction.definition_channel import SCHEMA, corpus_digest, extract_entries
from src.paths import EXTRACTION_DIR, GRAPH_DIR, LOG_DIR


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunks-version", default=active_version())
    parser.add_argument("--apply-review", type=Path)
    parser.add_argument("--export-review", type=Path, nargs="?", const=LOG_DIR / "definition_review.csv")
    args = parser.parse_args()
    version = args.chunks_version
    if not version or Path(version).name != version or version == "..":
        parser.error("请指定有效切块版本")
    chunks, _, _ = load_artifacts(version)
    grouped = defaultdict(list)
    for c in chunks:
        grouped[c.paper_id].append(c)
    reviews = {}
    if args.apply_review:
        with args.apply_review.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                reviews[row["entry_id"]] = row["verified_by"]
    entries, rejected = [], []
    for pid, own in sorted(grouped.items()):
        graph_file = GRAPH_DIR / "v2/full" / f"{pid}_graph.json"
        graph = json.loads(graph_file.read_bytes()) if graph_file.exists() else {}
        source = next(EXTRACTION_DIR.glob(f"{pid}_*.json"), None)
        paper = json.loads(source.read_bytes())["paper"] if source else {}
        found, errors = extract_entries(own, graph, paper, reviews)
        entries.extend(found)
        rejected.extend(errors)
    entries.sort(key=lambda e: (e.paper_id, e.chunk_id, e.entry_id))
    if not entries:
        raise ValueError("没有有效定义")
    if args.export_review:
        assert_isolated_target(args.export_review)
        args.export_review.parent.mkdir(parents=True, exist_ok=True)
        with args.export_review.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=["entry_id", "chunk_id", "role", "definition_summary",
                                                   "evidence_text", "pdf_pages", "verified_by"], extrasaction="ignore")
            writer.writeheader()
            writer.writerows(e.model_dump(mode="json") for e in entries)
    directory = ROOT / load_config().retrieval.definition_channel.definitions_dir / version
    assert_isolated_target(directory)
    directory.mkdir(parents=True, exist_ok=True)
    data = "".join(e.model_dump_json() + "\n" for e in entries).encode()
    manifest = dict(schema_version=SCHEMA, chunk_version=version, corpus_fingerprint=corpus_digest(chunks),
                    entry_count=len(entries), by_role=Counter(e.role.value for e in entries),
                    sha256=hashlib.sha256(data).hexdigest())
    report = dict(papers=len(grouped), by_paper=Counter(e.paper_id for e in entries),
                  by_origin=Counter(e.origin for e in entries), rejected=rejected)
    (directory / "term_definitions.jsonl").write_bytes(data)
    for name, obj in [("build_report", report), ("manifest", manifest)]:
        (directory / f"{name}.json").write_bytes(json.dumps(obj, indent=2, ensure_ascii=False).encode())
    print(manifest, "papers", len(report["by_paper"]), "rejected", len(rejected))


if __name__ == "__main__":
    main()