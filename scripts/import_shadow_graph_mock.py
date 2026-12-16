"""Validate and dry-run import all shadow graph artifacts through the mock client."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.knowledge_graph.graph_artifact_adapter import graph_artifact_to_models
from src.knowledge_graph.graph_builder import build_graph
from src.knowledge_graph.neo4j_client import Neo4jClient

SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=str(SHADOW_DIR))
    parser.add_argument("--output", default="storage/logs/shadow_mock_import.json")
    args = parser.parse_args()
    files = sorted(Path(args.directory).glob("P*_auto.json"))
    if not files:
        print("未找到 shadow 图谱文件")
        return 2

    entities, relations = [], []
    review_items = 0
    for path in files:
        document = json.loads(path.read_text(encoding="utf-8"))
        paper_id = str(document.get("paper_id") or path.name.split("_")[0])
        validation = validate_doc(document, build_context(paper_id, PROFILE_AUTO), profile=PROFILE_AUTO)
        if validation.errors:
            print(f"{paper_id}: validation errors={len(validation.errors)}; import stopped")
            return 1
        converted_entities, converted_relations = graph_artifact_to_models(document)
        entities.extend(converted_entities)
        relations.extend(converted_relations)
        review_items += len(document.get("review_items") or [])

    client = Neo4jClient(uri="mock://shadow-import-dry-run")
    client.connect()
    first = build_graph(entities, relations, client)
    second = build_graph(entities, relations, client)
    report = {
        "mode": "mock_dry_run",
        "papers": len(files),
        "entities_input": len(entities),
        "relations_input": len(relations),
        "review_items_unresolved": review_items,
        "first_import": first.model_dump(),
        "second_import": second.model_dump(),
        "relation_count_after_import": client.relation_count(),
        "production_import_performed": False,
    }
    client.close()
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        "DRY RUN: "
        f"papers={report['papers']} entities={report['entities_input']} "
        f"relations={report['relations_input']} unresolved_reviews={review_items}"
    )
    print(
        "first import: "
        f"entities_created={first.entities_created}, relations_created={first.relations_created}, "
        f"relations_rejected={first.relations_rejected}"
    )
    print(
        "repeat import: "
        f"entities_unchanged={second.entities_unchanged}, "
        f"relations_unchanged={second.relations_unchanged}, "
        f"relations_rejected={second.relations_rejected}"
    )
    print(f"report={output}")
    return 1 if first.relations_rejected or second.relations_created or second.relations_rejected else 0


if __name__ == "__main__":
    sys.exit(main())
