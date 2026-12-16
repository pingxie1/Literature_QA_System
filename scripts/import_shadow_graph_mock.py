"""Validate and dry-run import shadow graph artifacts through the mock client."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.knowledge_graph.graph_artifact_adapter import graph_artifact_to_models
from src.knowledge_graph.graph_builder import build_graph
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.shadow_import_audit import (
    audit_document,
    build_rejections_report,
    collect_review_items,
    parse_paper_selection,
    relation_with_legacy_first_evidence,
    render_review_checklist_markdown,
    select_shadow_files,
    summarize_rejections,
)

SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"


def _resolve_output(value: str | Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=str(SHADOW_DIR))
    parser.add_argument("--output", default="storage/logs/shadow_mock_import.json")
    parser.add_argument("--paper", help="仅处理单篇论文，如 P001")
    parser.add_argument("--papers", help="逗号分隔的论文列表，如 P001,P002,P003")
    parser.add_argument(
        "--rejections-output",
        help="逐条拒绝记录 JSON 输出路径（默认与 --output 同目录的 <stem>_rejections.json）",
    )
    parser.add_argument(
        "--review-checklist",
        help="需要人工裁决关系的复核清单 JSON（同时写同名 .md）；仅列出 NEEDS_HUMAN_REVIEW",
    )
    parser.add_argument(
        "--legacy-evidence-first",
        action="store_true",
        help="诊断模式：复现修复前「取第一条证据」的旧适配行为，用于核对拒绝原因分类，不得当作正式导入结果",
    )
    args = parser.parse_args()

    try:
        paper_ids = parse_paper_selection(args.paper, args.papers)
        files = select_shadow_files(Path(args.directory), paper_ids)
    except ValueError as exc:
        print(str(exc))
        return 2
    if not files:
        print("未找到 shadow 图谱文件")
        return 2

    entities, relations = [], []
    unresolved_review_items = 0
    total_relations_by_paper: dict[str, int] = {}
    total_relations_by_type: Counter[str] = Counter()
    rejection_records: list[dict] = []
    human_review_items: list[dict] = []
    selected_papers: list[str] = []

    for path in files:
        document = json.loads(path.read_text(encoding="utf-8"))
        paper_id = str(document.get("paper_id") or path.name.split("_")[0])
        selected_papers.append(paper_id)
        validation = validate_doc(document, build_context(paper_id, PROFILE_AUTO), profile=PROFILE_AUTO)
        if validation.errors:
            print(f"{paper_id}: validation errors={len(validation.errors)}; import stopped")
            return 1
        converted_entities, current_relations = graph_artifact_to_models(document)
        if args.legacy_evidence_first:
            raw_by_id = {
                str(row.get("relation_id")): row
                for row in (document.get("relations") or [])
                if isinstance(row, dict)
            }
            work_relations = [
                relation_with_legacy_first_evidence(relation, raw_by_id.get(relation.relation_id, {}))
                for relation in current_relations
            ]
        else:
            work_relations = current_relations

        entities.extend(converted_entities)
        relations.extend(work_relations)
        unresolved_review_items += len(document.get("review_items") or [])
        total_relations_by_paper[paper_id] = len(work_relations)
        for relation in work_relations:
            total_relations_by_type[relation.relation_type.value] += 1

        records = audit_document(paper_id, document, converted_entities, work_relations)
        if args.legacy_evidence_first:
            current_rejected_ids = {
                record["relation_id"]
                for record in audit_document(paper_id, document, converted_entities, current_relations)
            }
            for record in records:
                accepted_after_fix = record["relation_id"] not in current_rejected_ids
                record["adapter_fix_accepted"] = accepted_after_fix
                if record.get("requires_human_review"):
                    record["disposition"] = "NEEDS_HUMAN_REVIEW"
                elif accepted_after_fix:
                    record["disposition"] = "FIXED_BY_ADAPTER"
                else:
                    record["disposition"] = "STILL_REJECTED"
        rejection_records.extend(records)
        human_review_items.extend(
            collect_review_items(paper_id, document, converted_entities, current_relations)
        )

    client = Neo4jClient(uri="mock://shadow-import-dry-run")
    client.connect()
    first = build_graph(entities, relations, client)
    second = build_graph(entities, relations, client)

    summary = summarize_rejections(
        rejection_records,
        total_relations_by_paper=total_relations_by_paper,
        total_relations_by_type=dict(total_relations_by_type),
    )
    if args.legacy_evidence_first:
        dispositions = Counter(record.get("disposition") for record in rejection_records)
        summary["dispositions"] = {
            "FIXED_BY_ADAPTER": dispositions.get("FIXED_BY_ADAPTER", 0),
            "NEEDS_HUMAN_REVIEW": dispositions.get("NEEDS_HUMAN_REVIEW", 0),
            "STILL_REJECTED": dispositions.get("STILL_REJECTED", 0),
        }
        summary["adapter_fix_resolves_legacy_rejection"] = sum(
            1 for record in rejection_records if record.get("adapter_fix_accepted")
        )
    summary["classification_matches_runtime"] = len(rejection_records) == first.relations_rejected

    output = _resolve_output(args.output)
    rejections_output = (
        _resolve_output(args.rejections_output)
        if args.rejections_output
        else output.with_name(f"{output.stem}_rejections.json")
    )
    generated_at = _now()
    mode = "mock_dry_run"
    rejections_payload = build_rejections_report(
        mode=mode,
        papers=selected_papers,
        records=rejection_records,
        summary=summary,
        generated_at=generated_at,
        legacy_evidence_first=args.legacy_evidence_first,
    )
    _write_json(rejections_output, rejections_payload)

    checklist_json: Path | None = None
    checklist_md: Path | None = None
    if args.review_checklist:
        checklist_json = _resolve_output(args.review_checklist)
        checklist_md = checklist_json.with_suffix(".md")
        checklist_payload = {
            "schema": 1,
            "generated_at": generated_at,
            "papers": sorted(set(selected_papers)),
            "status_legend": {
                "NEEDS_HUMAN_REVIEW": "机器无法确认语义/实体命名，必须人工裁决；不计入已通过",
                "human_decision": "由人工填写 CONFIRMED/ACCEPTED/FALSE_POSITIVE/BLOCKED 等结论",
            },
            "counted_as_passed": False,
            "summary": {"NEEDS_HUMAN_REVIEW": len(human_review_items)},
            "items": human_review_items,
        }
        _write_json(checklist_json, checklist_payload)
        checklist_md.write_text(
            render_review_checklist_markdown(checklist_payload), encoding="utf-8"
        )

    report = {
        "mode": mode,
        "evidence_selection": (
            "legacy_first_diagnostic" if args.legacy_evidence_first else "reference_aware_default"
        ),
        "legacy_evidence_first_diagnostic": args.legacy_evidence_first,
        "papers": len(files),
        "paper_ids": selected_papers,
        "entities_input": len(entities),
        "relations_input": len(relations),
        "relation_types": dict(sorted(total_relations_by_type.items())),
        "review_items_unresolved": unresolved_review_items,
        "human_review": {
            "needs_human_review": len(human_review_items),
            "counted_as_imported_pass": False,
            "checklist_file": _display_path(checklist_json) if checklist_json else None,
            "checklist_markdown": _display_path(checklist_md) if checklist_md else None,
        },
        "rejection_classification": summary,
        "first_import": first.model_dump(),
        "second_import": second.model_dump(),
        "relation_count_after_import": client.relation_count(),
        "production_import_performed": False,
        "rejections_file": _display_path(rejections_output),
    }
    client.close()
    _write_json(output, report)
    print(
        "DRY RUN: "
        f"papers={report['papers']} entities={report['entities_input']} "
        f"relations={report['relations_input']} unresolved_reviews={unresolved_review_items}"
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
    print(
        f"rejections={len(rejection_records)} primary={summary['primary_categories']} "
        f"needs_human_review={len(human_review_items)}"
    )
    print(f"report={output}")
    print(f"rejections_file={rejections_output}")
    if checklist_json is not None:
        print(f"review_checklist={checklist_json}")
        print(f"review_checklist_md={checklist_md}")
    if not summary["classification_matches_runtime"]:
        print(
            "分类拒绝数与运行时拒绝数不一致: "
            f"classified={len(rejection_records)} runtime={first.relations_rejected}"
        )
        return 1
    return 1 if first.relations_rejected or second.relations_created or second.relations_rejected else 0


if __name__ == "__main__":
    sys.exit(main())
