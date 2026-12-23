"""Shadow 图谱 mock 导入：证据选择、拒绝分类、论文筛选、人工复核清单与幂等性。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.knowledge_graph.graph_artifact_adapter import graph_artifact_to_models, select_relation_evidence
from src.knowledge_graph.relation_processor import validate_relation
from src.knowledge_graph.shadow_import_audit import (
    CATEGORY_PRIORITY,
    assess_cites_human_review,
    audit_document,
    build_rejection_record,
    build_review_item,
    classify_rejection,
    parse_paper_selection,
    relation_with_legacy_first_evidence,
    select_shadow_files,
    summarize_rejections,
)
from src.schemas.entity import Entity

ROOT = Path(__file__).resolve().parents[1]
SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"
SCRIPT = ROOT / "scripts" / "import_shadow_graph_mock.py"

_REFERENCE_TEXT = (
    "[1] A. Author. 2020. A Really Useful Paper Title for Retrieval. "
    "In Proceedings of the Test Conference, pages 1-10."
)
_MARKER = "$[1]$"


def _entities() -> list[Entity]:
    return [
        Entity(entity_id="P900_PAPER", entity_type="Paper", canonical_name="Source Paper", aliases=[]),
        Entity(
            entity_id="P900_CITED001",
            entity_type="Paper",
            canonical_name="A Really Useful Paper Title for Retrieval",
            aliases=[],
        ),
        Entity(entity_id="P900_M001", entity_type="Method", canonical_name="Method A", aliases=[]),
    ]


def _raw_row(**overrides) -> dict:
    row = {
        "relation_id": "P900_R001",
        "source_entity_id": "P900_PAPER",
        "target_entity_id": "P900_CITED001",
        "relation_type": "CITES",
        "evidence": [
            {
                "evidence_text": _MARKER,
                "section": "1 Introduction",
                "source_location": "正文引用标记",
                "block_id": "P900:B0001",
                "quote_anchor": {"start": 10, "end": 15},
            },
            {
                "evidence_text": _REFERENCE_TEXT,
                "section": "References",
                "source_field": "references",
                "source_location": "参考文献第1条",
                "block_id": "P900:B0010",
                "quote_anchor": {"start": 0, "end": len(_REFERENCE_TEXT)},
            },
        ],
        "confidence": "high",
    }
    row.update(overrides)
    return row


def _document(relations: list[dict] | None = None, entities: list[dict] | None = None) -> dict:
    if entities is None:
        entities = [
            {
                "entity_id": "P900_PAPER",
                "entity_type": "Paper",
                "canonical_name": "Source Paper",
                "aliases": [],
            },
            {
                "entity_id": "P900_CITED001",
                "entity_type": "Paper",
                "canonical_name": "A Really Useful Paper Title for Retrieval",
                "aliases": [],
            },
            {
                "entity_id": "P900_M001",
                "entity_type": "Method",
                "canonical_name": "Method A",
                "aliases": [],
            },
        ]
    return {"paper_id": "P900", "entities": entities, "relations": relations or []}


def test_cites_adapter_selects_reference_entry_and_preserves_all_evidence():
    doc = _document([_raw_row()])
    entities, relations = graph_artifact_to_models(doc)
    assert [entity.entity_id for entity in entities] == [
        "P900_PAPER",
        "P900_CITED001",
        "P900_M001",
    ]
    relation = relations[0]
    assert relation.evidence == _REFERENCE_TEXT
    assert len(relation.metadata["evidence"]) == 2
    assert relation.section == "References"
    assert validate_relation(relation).ok

    # 旧行为（固定第一条）会选到引用标记并触发 CITES 约束
    legacy = relation_with_legacy_first_evidence(relation, _raw_row())
    assert legacy.evidence == _MARKER
    assert validate_relation(legacy).ok is False


def test_evidence_selection_keeps_non_cites_first_and_never_invents_text():
    method_relation = _raw_row(
        relation_id="P900_R002",
        target_entity_id="P900_M001",
        relation_type="USES",
        evidence=[
            {
                "evidence_text": "Our model uses Method A in all experiments.",
                "section": "3 Method",
                "block_id": "P900:B0002",
            },
            {
                "evidence_text": "A second longer evidence sentence for the same relation.",
                "section": "4 Experiments",
                "source_field": "references",
                "block_id": "P900:B0009",
            },
        ],
    )
    doc = _document([method_relation])
    _, relations = graph_artifact_to_models(doc)
    assert relations[0].evidence == "Our model uses Method A in all experiments."

    # 所有证据都为空时仍拒绝映射，不补造引文
    empty = _raw_row(
        relation_id="P900_R003",
        relation_type="CITES",
        evidence=[{"evidence_text": "   ", "section": "References"}],
    )
    with pytest.raises(ValueError, match="no quotable evidence"):
        graph_artifact_to_models(_document([empty]))

    # CITES 无 References 标记时，才退到满足长度要求的原证据
    fallback = _raw_row(
        evidence=[
            {"evidence_text": "short", "section": "1 Introduction"},
            {
                "evidence_text": "A sufficiently long in-text citation sentence from the body.",
                "section": "1 Introduction",
                "block_id": "P900:B0001",
            },
        ]
    )
    selected = select_relation_evidence(fallback["evidence"], "CITES")
    assert selected["evidence_text"].startswith("A sufficiently long in-text citation")
    assert selected["evidence_text"] in {
        item["evidence_text"] for item in fallback["evidence"]
    }


def test_classify_rejection_reasons_and_overlap_summary():
    both = classify_rejection(
        ["证据过短，无法追溯到文献", "CITES 必须带有明确引用证据，不能只写见原文"]
    )
    assert both["primary_category"] == "evidence_missing_or_too_short"
    assert both["categories"] == ["evidence_missing_or_too_short", "cites_constraint"]

    cites_only = classify_rejection(["CITES 必须带有明确引用证据，不能只写见原文"])
    assert cites_only["primary_category"] == "cites_constraint"

    placeholder = classify_rejection(["证据是占位文本，不能建边"])
    assert placeholder["primary_category"] == "evidence_missing_or_too_short"

    endpoint = classify_rejection(["关系端点不存在: A -> B"], endpoint_missing=True)
    assert endpoint["primary_category"] == "endpoint_missing"

    locator = classify_rejection(["PROPOSES 与 USES 的两端不能是同一节点"], locator_ok=False)
    assert locator["primary_category"] == "evidence_not_locatable_or_insufficient_source"
    assert "other_validation_or_mapping" in locator["categories"]

    other = classify_rejection(["元数据标明这是使用关系，不能写成 PROPOSES"])
    assert other["primary_category"] == "other_validation_or_mapping"

    records = [
        {
            "paper_id": "P900",
            "relation_type": "CITES",
            "primary_category": both["primary_category"],
            "categories": both["categories"],
            "requires_human_review": False,
        },
        {
            "paper_id": "P900",
            "relation_type": "CITES",
            "primary_category": cites_only["primary_category"],
            "categories": cites_only["categories"],
            "requires_human_review": True,
        },
    ]
    summary = summarize_rejections(
        records,
        total_relations_by_paper={"P900": 5},
        total_relations_by_type={"CITES": 5},
    )
    assert summary["rejected_total"] == 2
    assert summary["primary_categories_sum"] == 2
    assert set(summary["primary_categories"]) == set(CATEGORY_PRIORITY)
    assert summary["primary_categories"]["evidence_missing_or_too_short"] == 1
    assert summary["primary_categories"]["cites_constraint"] == 1
    assert summary["overlap_categories"]["cites_constraint"] == 2
    assert summary["relations_with_multiple_reasons"] == 1
    assert summary["by_paper"]["P900"]["accepted_or_not_rejected"] == 3
    assert summary["requires_human_review"] == 1


def test_paper_selection_parsing_and_file_filtering(tmp_path):
    assert parse_paper_selection() is None
    assert parse_paper_selection("P001") == ["P001"]
    assert parse_paper_selection(papers="P003, p001,P003") == ["P001", "P003"]
    with pytest.raises(ValueError):
        parse_paper_selection("P001", "P002")
    with pytest.raises(ValueError):
        parse_paper_selection(papers="P1,P002")

    for name in ("P001_auto.json", "P002_auto.json", "P003_auto.json", "shadow_report.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert [path.name for path in select_shadow_files(tmp_path)] == [
        "P001_auto.json",
        "P002_auto.json",
        "P003_auto.json",
    ]
    assert [path.name for path in select_shadow_files(tmp_path, ["P003", "P001"])] == [
        "P003_auto.json",
        "P001_auto.json",
    ]
    with pytest.raises(ValueError, match="未找到"):
        select_shadow_files(tmp_path, ["P099"])


def test_rejection_record_contains_evidence_location_and_endpoint_mapping():
    doc = _document(
        [
            _raw_row(),
            _raw_row(
                relation_id="P900_R002",
                target_entity_id="P900_MISSING",
                relation_type="USES",
                evidence=[
                    {
                        "evidence_text": "Our model uses a missing endpoint method here.",
                        "section": "3 Method",
                        "block_id": "P900:B0002",
                    }
                ],
            ),
            _raw_row(
                relation_id="P900_R003",
                source_entity_id="P900_PAPER",
                target_entity_id="P900_PAPER",
                relation_type="PROPOSES",
                evidence=[{"evidence_text": "PROPOSES 与 USES 的两端不能是同一节点且无定位"}],
            ),
        ]
    )
    entities, current_relations = graph_artifact_to_models(doc)
    current_records = audit_document("P900", doc, entities, current_relations)
    assert [record["relation_id"] for record in current_records] == ["P900_R002", "P900_R003"]

    legacy_relations = [
        relation_with_legacy_first_evidence(relation, row)
        for relation, row in zip(current_relations, doc["relations"])
    ]
    records = audit_document("P900", doc, entities, legacy_relations)
    by_id = {record["relation_id"]: record for record in records}
    assert set(by_id) == {"P900_R001", "P900_R002", "P900_R003"}

    cites = by_id["P900_R001"]
    assert cites["target_entity"]["canonical_name"] == "A Really Useful Paper Title for Retrieval"
    assert cites["selected_evidence_text"] == _MARKER
    assert cites["evidence_location"]["block_id"] == "P900:B0001"
    assert cites["evidence_location"]["section"] == "1 Introduction"
    assert cites["evidence_location"]["source_location"] == "正文引用标记"
    assert len(cites["raw_evidence"]) == 2
    assert cites["primary_category"] == "evidence_missing_or_too_short"
    assert "cites_constraint" in cites["categories"]
    assert cites["requires_human_review"] is False

    endpoint = by_id["P900_R002"]
    assert endpoint["primary_category"] == "endpoint_missing"
    assert endpoint["target_entity"] == {
        "entity_id": "P900_MISSING",
        "canonical_name": None,
        "entity_type": None,
    }
    assert endpoint["source_entity"]["canonical_name"] == "Source Paper"
    assert any("关系端点不存在" in reason for reason in endpoint["rejection_reasons"])

    locator = by_id["P900_R003"]
    assert locator["primary_category"] == "evidence_not_locatable_or_insufficient_source"
    assert "other_validation_or_mapping" in locator["categories"]
    assert locator["evidence_location"]["block_id"] is None


def test_human_review_flags_only_unverifiable_target_entity_names():
    reference_row = _raw_row(
        evidence=[
            {"evidence_text": _MARKER, "section": "1 Introduction", "block_id": "P900:B0001"},
            {
                "evidence_text": _REFERENCE_TEXT,
                "section": "References",
                "source_field": "references",
                "block_id": "P900:B0010",
            },
        ]
    )

    def relation_for(name: str):
        entities = [
            Entity(
                entity_id="P900_PAPER",
                entity_type="Paper",
                canonical_name="Source Paper",
                aliases=[],
            ),
            Entity(
                entity_id="P900_CITED001",
                entity_type="Paper",
                canonical_name=name,
                aliases=[],
            ),
        ]
        document = _document(
            [reference_row],
            entities=[entity.model_dump(mode="json") for entity in entities],
        )
        mapped_entities, relations = graph_artifact_to_models(document)
        return mapped_entities, relations[0]

    entities, relation = relation_for("A Really Useful Paper Title for Retrieval, 2020")
    assert assess_cites_human_review(relation, reference_row, entities[1]) is None
    review_item = build_review_item("P900", relation, reference_row, {entity.entity_id: entity for entity in entities})
    assert review_item is None

    author_entities, author_relation = relation_for("Kingma and Jimmy Ba")
    author_assessment = assess_cites_human_review(author_relation, reference_row, author_entities[1])
    assert author_assessment is not None
    assert author_assessment["reason_code"] == "target_name_looks_like_author_list"
    author_item = build_review_item(
        "P900",
        author_relation,
        reference_row,
        {entity.entity_id: entity for entity in author_entities},
    )
    assert author_item["status"] == "NEEDS_HUMAN_REVIEW"
    assert author_item["human_decision"] is None
    assert author_item["machine_verified"] is False
    assert author_item["adapter_after_fix_accepted"] is True
    assert author_item["rejection_reasons"] == [
        "证据过短，无法追溯到文献",
        "CITES 必须带有明确引用证据，不能只写见原文",
    ]
    assert author_item["evidence_location"]["block_id"] == "P900:B0010"
    assert author_item["suggested_action"]

    doi_entities, doi_relation = relation_for("doi: 10.1000/xyz")
    doi_assessment = assess_cites_human_review(doi_relation, reference_row, doi_entities[1])
    assert doi_assessment["reason_code"] == "target_name_is_doi"

    unrelated_entities, unrelated_relation = relation_for("Completely Different Title")
    unrelated_assessment = assess_cites_human_review(
        unrelated_relation, reference_row, unrelated_entities[1]
    )
    assert unrelated_assessment["reason_code"] == "target_title_not_found_in_reference_entry"

    # 非 CITES 不在这一命名启发式范围内
    method_entities, method_relations = graph_artifact_to_models(
        _document(
            [
                _raw_row(
                    relation_id="P900_R009",
                    relation_type="USES",
                    target_entity_id="P900_M001",
                    evidence=[
                        {
                            "evidence_text": "Our model uses Method A in all experiments.",
                            "section": "3 Method",
                            "block_id": "P900:B0002",
                        }
                    ],
                )
            ]
        )
    )
    method_map = {entity.entity_id: entity for entity in method_entities}
    assert assess_cites_human_review(method_relations[0], _raw_row(), method_map["P900_M001"]) is None


_NEEDS_SHADOW = pytest.mark.skipif(
    not all((SHADOW_DIR / f"{paper_id}_auto.json").is_file() for paper_id in ("P001", "P002", "P003")),
    reason="本机没有 P001–P003 shadow 图谱",
)


def _run_import(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


@_NEEDS_SHADOW
def test_cli_paper_filter_after_fix_is_idempotent_and_checklist_is_separate(tmp_path):
    output = tmp_path / "after.json"
    rejections = tmp_path / "after_rejections.json"
    checklist = tmp_path / "checklist.json"
    result = _run_import(
        "--papers",
        "P001,P002",
        "--output",
        str(output),
        "--rejections-output",
        str(rejections),
        "--review-checklist",
        str(checklist),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["papers"] == 2
    assert report["paper_ids"] == ["P001", "P002"]
    assert report["entities_input"] == 142
    assert report["relations_input"] == 140
    assert report["first_import"]["relations_created"] == 140
    assert report["first_import"]["relations_rejected"] == 0
    assert report["second_import"]["entities_unchanged"] == 142
    assert report["second_import"]["relations_unchanged"] == 140
    assert report["second_import"]["relations_created"] == 0
    assert report["second_import"]["relations_rejected"] == 0
    assert report["human_review"]["needs_human_review"] == 7
    assert report["human_review"]["counted_as_imported_pass"] is False
    rejection_payload = json.loads(rejections.read_text(encoding="utf-8"))
    assert rejection_payload["rejected_total"] == 0
    assert rejection_payload["records"] == []
    checklist_payload = json.loads(checklist.read_text(encoding="utf-8"))
    assert len(checklist_payload["items"]) == 7
    assert {item["status"] for item in checklist_payload["items"]} == {"NEEDS_HUMAN_REVIEW"}
    assert all(item["paper_id"] == "P002" for item in checklist_payload["items"])
    assert checklist_payload["counted_as_passed"] is False


@_NEEDS_SHADOW
def test_validate_cli_supports_paper_filter(tmp_path):
    validate_script = ROOT / "scripts" / "validate_shadow_graphs.py"
    output = tmp_path / "validation.json"
    result = subprocess.run(
        [
            sys.executable,
            str(validate_script),
            "--papers",
            "P003,P001",
            "--output",
            str(output),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["papers"] == 2
    assert report["selected_papers"] == ["P001", "P003"]
    assert report["entities"] == 59 + 95
    assert report["relations"] == 58 + 87
    assert report["error_count"] == 0
    # 冻结 P003 有七条未标记的孤立书目，R14 只能报告，不能回写 shadow。
    assert report["warning_count"] == 7
    assert [(w["rule"], w["target_id"]) for row in report["rows"] for w in row["warnings"]] == [
        ("R14", f"P003_CITED{i:03d}") for i in (7, 9, 14, 17, 22, 26, 37)
    ]


@_NEEDS_SHADOW
def test_cli_legacy_diagnostic_reproduces_pilot_rejections(tmp_path):
    output = tmp_path / "before.json"
    rejections = tmp_path / "before_rejections.json"
    result = _run_import(
        "--papers",
        "P001,P002,P003",
        "--legacy-evidence-first",
        "--output",
        str(output),
        "--rejections-output",
        str(rejections),
    )
    assert result.returncode == 1
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["legacy_evidence_first_diagnostic"] is True
    assert report["relations_input"] == 227
    assert report["first_import"]["relations_created"] == 170
    assert report["first_import"]["relations_rejected"] == 57
    summary = report["rejection_classification"]
    assert report["rejections_file"].endswith("before_rejections.json")
    assert summary["rejected_total"] == 57
    assert summary["primary_categories_sum"] == 57
    assert summary["primary_categories"]["evidence_missing_or_too_short"] == 40
    assert summary["primary_categories"]["cites_constraint"] == 17
    assert summary["overlap_categories"]["cites_constraint"] == 57
    assert summary["dispositions"] == {
        "FIXED_BY_ADAPTER": 50,
        "NEEDS_HUMAN_REVIEW": 7,
        "STILL_REJECTED": 0,
    }
    payload = json.loads(rejections.read_text(encoding="utf-8"))
    assert payload["rejected_total"] == 57
    assert len(payload["records"]) == 57
    by_id = {record["relation_id"]: record for record in payload["records"]}
    assert by_id["P001_R031"]["primary_category"] == "cites_constraint"
    assert by_id["P001_R031"]["evidence_location"]["block_id"] == "P001:B0028"
    assert by_id["P001_R031"]["selected_evidence_text"] == "Kulis, 2013"
    assert len(by_id["P001_R031"]["raw_evidence"]) == 2
    assert by_id["P002_R025"]["requires_human_review"] is True
    assert by_id["P002_R025"]["human_review_reason"]
