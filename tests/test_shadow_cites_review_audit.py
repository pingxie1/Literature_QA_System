"""S32 Shadow CITES 证据规则、227 条关系状态与 73/479 台账只读审计测试。"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.knowledge_graph.graph_artifact_adapter import graph_artifact_to_models
from src.knowledge_graph.shadow_cites_audit import (
    FOCUS_RELATION_IDS,
    audit_evidence_rule,
    build_cites_entry,
    build_focus_item,
    build_relation_status_rows,
    classify_review_item,
    heuristic_blind_spots,
    reconcile_review_items,
    run_audit,
    summarize_relation_statuses,
)

ROOT = Path(__file__).resolve().parents[1]
SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"
SCRIPT = ROOT / "scripts" / "audit_shadow_cites_review.py"

_REFERENCE_TEXT = (
    "[1] A. Author. 2017. A Real Paper Title for Retrieval. "
    "In Proceedings of the Test Conference, pages 1-10."
)
_MARKER = "$[1]$"


def _document(relations: list[dict], entities: list[dict] | None = None, paper_id: str = "P900") -> dict:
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
                "canonical_name": "A Real Paper Title for Retrieval",
                "aliases": [],
            },
        ]
    return {"paper_id": paper_id, "entities": entities, "relations": relations}


def _cites_row(
    relation_id: str = "P900_R001",
    *,
    target_id: str = "P900_CITED001",
    marker: str = _MARKER,
    reference_text: str = _REFERENCE_TEXT,
    marker_section: str = "1 Introduction",
    marker_block: str = "P900:B0001",
    reference_block: str = "P900:B0010",
) -> dict:
    return {
        "relation_id": relation_id,
        "source_entity_id": "P900_PAPER",
        "target_entity_id": target_id,
        "relation_type": "CITES",
        "evidence": [
            {
                "evidence_text": marker,
                "section": marker_section,
                "source_location": "正文引用标记",
                "block_id": marker_block,
                "quote_anchor": {"start": 10, "end": 15, "block_id": marker_block},
            },
            {
                "evidence_text": reference_text,
                "section": "References",
                "source_field": "references",
                "source_location": "参考文献第1条",
                "block_id": reference_block,
                "quote_anchor": {"start": 0, "end": len(reference_text), "block_id": reference_block},
            },
        ],
        "confidence": "high",
    }


def _entity(entity_id: str, name: str) -> dict:
    return {
        "entity_id": entity_id,
        "entity_type": "Paper",
        "canonical_name": name,
        "aliases": [],
    }


def test_evidence_rule_audit_records_structure_and_heuristic_blind_spot():
    entities = [
        _entity("P900_PAPER", "Source Paper"),
        _entity("P900_CITED001", "A Real Paper Title for Retrieval"),
        _entity("P900_CITED002", "Das 2017"),
    ]
    relations = [
        _cites_row("P900_R001"),
        _cites_row(
            "P900_R002",
            target_id="P900_CITED002",
            marker="$[2]$",
                reference_text=(
                    "[2] Rajarshi Das, Shehzaad Dhuliawala, and Andrew McCallum. 2017. "
                    "Multi-step retriever-reader interaction. In ICLR."
                ),
            reference_block="P900:B0011",
        ),
    ]
    document = _document(relations, entities)
    digest = hashlib.sha256(json.dumps(document).encode()).hexdigest()
    audit = audit_evidence_rule([("P900", document, digest)])

    assert audit["total_cites"] == 2
    assert audit["evidence_item_count_distribution"] == {"2": 2}
    assert audit["reference_entry_count_distribution"] == {"1": 2}
    assert audit["multi_reference_relations"] == []
    assert audit["marker_style_distribution"] == {"numbered_bracket": 2}
    assert audit["marker_number_matches_reference"] == {"True": 2}
    assert audit["page_non_null_cites"] == 0

    # 当前启发式会把 "Das 2017" 作为条目作者子串放行，审计记录为漏检红旗
    assert heuristic_blind_spots("Das 2017") == ["author_year_surname"]
    assert heuristic_blind_spots("Code Link: https://example.org/x") == ["url_in_name"]
    assert heuristic_blind_spots(", OpenReview.net") == ["edge_punctuation_fragment"]
    assert heuristic_blind_spots("Ghazvininejad") == ["single_token_name"]
    assert audit["machine_screen"]["needs_human_review"] == 0
    assert audit["machine_screen"]["passed_machine_name_screen"] == 2
    assert audit["machine_screen"]["blind_spot_counts"] == {"author_year_surname": 1}
    assert audit["machine_screen"]["blind_spot_total_relations"] == 1
    assert audit["machine_screen"]["blind_spot_examples"]["author_year_surname"][0][
        "relation_id"
    ] == "P900_R002"
    assert audit["s31_verification"]["current_adapter_pass"] == 2
    assert audit["s31_verification"]["legacy_first_evidence_rejected"] == 2
    assert audit["s31_verification"]["matches_s31_report"] is False


def test_focus_item_classifies_wrong_target_name_as_c_without_confirming():
    entities = [
        _entity("P002_PAPER", "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"),
        _entity("P002_CITED019", "doi: 10.1162/tacl _ a _ 00030"),
    ]
    reference = (
        "[19] Kelvin Guu, Tatsunori B. Hashimoto, Yonatan Oren, and Percy Liang. "
        "Generating sentences by editing prototypes. Transactions of the Association "
        "for Computational Linguistics, 6:437–450, 2018. doi: 10.1162/tacl _ a _ 00030. "
        "URL https://www.aclweb.org/anthology/Q18-1031."
    )
    row = _cites_row(
        "P002_R034",
        target_id="P002_CITED019",
        marker="$[19, 27]$",
        reference_text=reference,
        marker_section="5 Related Work",
        reference_block="P002:B0114",
    )
    document = _document([row], entities, paper_id="P002")
    mapped_entities, relations = graph_artifact_to_models(document)
    entity_map = {entity.entity_id: entity for entity in mapped_entities}
    entry = build_cites_entry("P002", relations[0], row, entity_map)
    focus = build_focus_item(entry)

    assert focus["review_category"] == "C"
    assert focus["entry_unique_candidate"] is True
    assert focus["candidate_title"] == "Generating sentences by editing prototypes"
    assert focus["title_found_in_reference_entry"] is True
    assert focus["current_name_equals_candidate_title"] is False
    assert focus["doi_found_in_reference_entry"] is True
    assert focus["current_name_is_matching_doi"] is True
    assert focus["year_found_in_reference_entry"] is True
    assert focus["marker_number_matches_reference"] is True
    assert focus["pdf_page"] is None
    assert focus["human_decision"] is None
    assert focus["human_note"] is None
    assert focus["machine_verified"] is False
    assert focus["semantic_review_status"] == "NEEDS_HUMAN_REVIEW"
    assert focus["evidence"] == reference
    assert len(focus["raw_evidence"]) == 2
    assert focus["citation_marker"] == "$[19, 27]$"


def test_relation_status_distinguishes_mock_pass_from_semantic_review():
    entities = [
        _entity("P900_PAPER", "Source Paper"),
        _entity("P900_CITED001", "A Real Paper Title for Retrieval"),
        _entity("P900_CITED002", "Kingma and Jimmy Ba"),
    ]
    author_ref = (
        "Diederik P. Kingma and Jimmy Ba. 2015. Adam: A method for stochastic optimization. "
        "In ICLR."
    )
    document = _document(
        [
            _cites_row("P900_R001"),
            _cites_row(
                "P900_R002",
                target_id="P900_CITED002",
                marker="$[2]$",
                reference_text=author_ref,
                reference_block="P900:B0011",
            ),
        ],
        entities,
    )
    entities_model, relations = graph_artifact_to_models(document)
    rows = build_relation_status_rows("P900", document, entities_model, relations)
    summary = summarize_relation_statuses(rows)

    assert [row["semantic_review_status"] for row in rows] == [
        "UNREVIEWED",
        "NEEDS_HUMAN_REVIEW",
    ]
    assert all(row["mock_import_status"] == "PASS" for row in rows)
    assert all(row["legacy_mock_status"] == "REJECTED_BEFORE_S31" for row in rows)
    assert all(row["adapter_fix_applied"] is True for row in rows)
    assert all(row["human_decision"] is None for row in rows)
    assert "未人工复核" in rows[0]["review_reason"]
    assert rows[1]["review_reason"] == "目标 Paper 实体的 canonical_name 形似作者列表，不是被引文献标题"
    counts = summary["status_counts"]
    assert counts["total_relations"] == 2
    assert counts["mock_import_pass"] == 2
    assert counts["mock_import_rejected"] == 0
    assert counts["legacy_rejected_before_s31"] == 2
    assert counts["adapter_fixed_by_s31"] == 2
    assert counts["needs_human_review"] == 1
    assert counts["human_confirmed"] == 0
    assert counts["human_rejected"] == 0
    assert counts["unreviewed"] == 1
    assert all(
        row["evidence_location"]["block_id"]
        for row in rows
    )


def test_reconciliation_uses_explicit_relation_ids_and_never_adds_blindly():
    entities = [
        _entity("P900_PAPER", "Source Paper"),
        _entity("P900_CITED001", "Kingma and Jimmy Ba"),
    ]
    author_ref = (
        "Diederik P. Kingma and Jimmy Ba. 2015. Adam: A method for stochastic optimization. "
        "In ICLR."
    )
    document = _document(
        [
            _cites_row(
                "P900_R001",
                target_id="P900_CITED001",
                reference_text=author_ref,
            )
        ],
        entities,
    )
    assert classify_review_item(
        {
            "issue_type": "schema_issue",
            "metadata": {"rule": "R10", "code": "category_missing"},
        }
    )["category"] == "entity_metadata_category_missing"
    assert classify_review_item(
        {"issue_type": "schema_issue", "metadata": {"kind": "self_named_entities"}}
    )["alias_or_naming"] is True
    assert classify_review_item(
        {"issue_type": "citation_matching", "metadata": {"candidates": ["T"]}}
    )["category"] == "citation_coverage_with_candidates"
    document["review_items"] = [
        {
            "item_id": "P900_REV001",
            "issue_type": "schema_issue",
            "description": "Method 缺少 method_category，已置 'Other' 待人工补",
            "metadata": {"rule": "R10", "code": "category_missing"},
            "related_relation_ids": ["P900_R001"],
        },
        {
            "item_id": "P900_REV002",
            "issue_type": "schema_issue",
            "description": "自建实体命名待复核",
            "metadata": {"kind": "self_named_entities"},
            "related_relation_ids": [],
        },
        {
            "item_id": "P900_REV003",
            "issue_type": "citation_matching",
            "description": "正文引用 missing 2020 在参考文献中找不到对应条目。",
            "metadata": {"surname": "missing", "year": 2020, "candidates": []},
        },
    ]
    recon = reconcile_review_items([("P900", document, "digest")])

    assert recon["candidates"]["total"] == 1
    assert recon["candidates"]["items"][0]["relation_id"] == "P900_R001"
    assert recon["review_items"]["total"] == 3
    assert recon["matching"]["overlap_count"] == 1
    assert recon["matching"]["overlap"][0]["review_item_id"] == "P900_REV001"
    assert recon["matching"]["candidates_without_review_item"] == 0
    assert recon["matching"]["review_items_without_candidate_link"] == 2
    assert recon["matching"]["union_distinct_records"] == 3
    assert recon["review_items"]["category_counts"] == {
        "citation_coverage_no_candidates": 1,
        "entity_metadata_category_missing": 1,
        "entity_naming_alias": 1,
    }
    assert recon["review_items"]["alias_or_naming_count"] == 1


_NEEDS_SHADOW = pytest.mark.skipif(
    not all(
        (SHADOW_DIR / f"{paper_id}_auto.json").is_file()
        for paper_id in ("P001", "P002", "P003")
    ),
    reason="本机没有 P001–P003 shadow 图谱",
)


def _hashes() -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(SHADOW_DIR.glob("P*_auto.json"))
    }


@_NEEDS_SHADOW
def test_local_shadow_audit_matches_s31_and_s32_counts_read_only():
    before = _hashes()
    payload = run_audit(SHADOW_DIR, ("P001", "P002", "P003"))
    after = _hashes()
    assert before == after

    assert payload["status"] == "AUDIT_COMPLETE_PENDING_HUMAN_DECISION"
    assert payload["scope"]["review_relation_count"] == 227
    assert payload["scope"]["read_only"] is True
    assert payload["scope"]["production_import_performed"] is False
    assert payload["scope"]["neo4j_connected"] is False

    summary = payload["relation_status_summary"]["status_counts"]
    assert summary["total_relations"] == 227
    assert summary["mock_import_pass"] == 227
    assert summary["mock_import_rejected"] == 0
    assert summary["legacy_rejected_before_s31"] == 57
    assert summary["adapter_fixed_by_s31"] == 57
    assert summary["needs_human_review"] == 7
    assert summary["human_confirmed"] == 0
    assert summary["human_rejected"] == 0
    assert summary["unreviewed"] == 220
    by_paper = payload["relation_status_summary"]["by_paper"]
    assert by_paper["P001"]["legacy_rejected_before_s31"] == 1
    assert by_paper["P002"]["legacy_rejected_before_s31"] == 53
    assert by_paper["P003"]["legacy_rejected_before_s31"] == 3
    assert by_paper["P002"]["needs_human_review"] == 7

    evidence = payload["cites_evidence_audit"]
    assert evidence["total_cites"] == 1654
    assert evidence["evidence_item_count_distribution"] == {"2": 1654}
    assert evidence["reference_entry_count_distribution"] == {"1": 1654}
    assert evidence["multi_reference_relations"] == []
    assert evidence["page_non_null_cites"] == 0
    assert evidence["marker_number_matches_reference"] == {
        "not_applicable": 597,
        "True": 1057,
    }
    s31 = evidence["s31_verification"]
    assert s31["current_adapter_pass"] == 1916
    assert s31["current_adapter_rejected"] == 0
    assert s31["legacy_first_evidence_pass"] == 1307
    assert s31["legacy_first_evidence_rejected"] == 609
    assert s31["matches_s31_report"] is True

    screen = evidence["machine_screen"]
    assert screen["needs_human_review"] == 73
    assert screen["passed_machine_name_screen"] == 1581
    assert screen["blind_spot_counts"] == {
        "author_year_surname": 4,
        "single_token_name": 1,
        "url_in_name": 1,
        "edge_punctuation_fragment": 4,
    }
    assert screen["blind_spot_total_relations"] == 10
    assert evidence["duplicates"]["target_name_groups_same_paper"] == 14
    assert evidence["duplicates"]["relations_in_duplicate_target_groups"] == 28
    assert evidence["duplicates"]["identical_reference_entry_texts"] == 0
    assert evidence["duplicates"]["identical_reference_entry_texts_cross_paper"] == 12

    focus = {item["relation_id"]: item for item in payload["focus_review_items"]}
    assert tuple(focus) == FOCUS_RELATION_IDS
    for item in focus.values():
        assert item["paper_id"] == "P002"
        assert item["relation_type"] == "CITES"
        assert item["review_category"] == "C"
        assert item["title_found_in_reference_entry"] is True
        assert item["current_name_equals_candidate_title"] is False
        assert item["semantic_review_status"] == "NEEDS_HUMAN_REVIEW"
        assert item["human_decision"] is None
        assert item["machine_verified"] is False
        assert item["pdf_page"] is None
    assert focus["P002_R034"]["current_name_is_matching_doi"] is True

    rows = payload["relations"]
    assert len(rows) == 227
    assert all(row["mock_import_status"] == "PASS" for row in rows)
    assert all(row["evidence"] for row in rows)
    assert all(row["evidence_location"].get("block_id") for row in rows)
    assert all(row["semantic_review_status"] not in {"HUMAN_CONFIRMED", "HUMAN_REJECTED"} for row in rows)
    assert {row["relation_id"] for row in rows if row["semantic_review_status"] == "NEEDS_HUMAN_REVIEW"} == set(FOCUS_RELATION_IDS)

    recon = payload["review_reconciliation"]
    assert recon["candidates"]["total"] == 73
    assert recon["candidates"]["reason_counts"] == {
        "target_name_looks_like_author_list": 66,
        "target_name_is_doi": 7,
    }
    assert recon["review_items"]["total"] == 479
    assert recon["review_items"]["category_counts"] == {
        "citation_coverage_no_candidates": 205,
        "citation_coverage_with_candidates": 3,
        "entity_metadata_category_missing": 252,
        "entity_naming_alias": 18,
        "unmapped_extraction_entry": 1,
    }
    assert recon["review_items"]["alias_or_naming_count"] == 18
    matching = recon["matching"]
    assert matching["review_items_with_related_relation_ids_field"] == 252
    assert matching["review_items_with_nonempty_related_relation_ids"] == 0
    assert matching["embedded_relation_id_mentions"] == 0
    assert matching["overlap_count"] == 0
    assert matching["candidates_without_review_item"] == 73
    assert matching["review_items_without_candidate_link"] == 479
    assert matching["union_distinct_records"] == 552
    assert recon["duplicates"]["review_item_duplicate_ids"] == []


@_NEEDS_SHADOW
def test_cli_writes_s32_reports_and_keeps_shadow_unchanged(tmp_path):
    before = _hashes()
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--shadow-dir",
            str(SHADOW_DIR),
            "--papers",
            "P001,P002,P003",
            "--logs-dir",
            str(tmp_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "AUDIT_COMPLETE_PENDING_HUMAN_DECISION" in result.stdout
    assert "s31_matches_report=True" in result.stdout
    assert _hashes() == before

    cites_json = json.loads(
        (tmp_path / "shadow_cites_review_p001_p003.json").read_text(encoding="utf-8")
    )
    recon_json = json.loads(
        (tmp_path / "shadow_review_items_reconciliation.json").read_text(encoding="utf-8")
    )
    cites_md = (tmp_path / "shadow_cites_review_p001_p003.md").read_text(encoding="utf-8")
    recon_md = (tmp_path / "shadow_review_items_reconciliation.md").read_text(encoding="utf-8")
    assert cites_json["status"] == "AUDIT_COMPLETE_PENDING_HUMAN_DECISION"
    assert len(cites_json["relations"]) == 227
    assert len(cites_json["focus_review_items"]) == 7
    assert cites_json["focus_review_items"][0]["human_decision"] is None
    assert recon_json["matching"]["overlap_count"] == 0
    assert "P002_R025" in cites_md
    assert "AUDIT_COMPLETE_PENDING_HUMAN_DECISION" in cites_md
    assert "并集去重记录：552 条" in recon_md
