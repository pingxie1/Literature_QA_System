"""阶段 C 离线只读审计测试：208 分类、10 条红旗、重复归因与人工复核包。"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.knowledge_graph.phase_c_audit import (
    build_duplicate_analysis,
    build_name_red_flag_register,
    render_citation_classification_markdown,
    render_duplicates_markdown,
    render_red_flags_markdown,
    render_review_package_markdown,
    run_phase_c_audit,
    write_phase_c_outputs,
)

ROOT = Path(__file__).resolve().parents[1]
SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"
EXTRACTION_DIR = ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息"
SCRIPT = ROOT / "scripts" / "audit_shadow_cites_review.py"

KNOWN_RED_FLAGS = {
    "author_year_surname": ["P003_R044", "P008_R179", "P013_R048", "P015_R017"],
    "single_token_name": ["P004_R026"],
    "url_in_name": ["P008_R406"],
    "edge_punctuation_fragment": [
        "P017_R040",
        "P017_R068",
        "P017_R145",
        "P017_R193",
    ],
}

_NEEDS_DATA = pytest.mark.skipif(
    not (
        all(
            (SHADOW_DIR / f"P{index:03d}_auto.json").is_file()
            for index in range(1, 20)
        )
        and EXTRACTION_DIR.is_dir()
    ),
    reason="本机没有全量 shadow 图谱或抽取产物",
)


def _hashes() -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(SHADOW_DIR.glob("*.json"))
    }


@pytest.fixture(scope="module")
def phase_c_payload():
    before = _hashes()
    payload = run_phase_c_audit(SHADOW_DIR, ("P001", "P002", "P003"))
    after = _hashes()
    return payload, before, after


@_NEEDS_DATA
def test_phase_c_citation_classification_covers_all_208_items(phase_c_payload):
    payload, before, after = phase_c_payload
    assert before == after
    assert payload["status"] == "PHASE_C_AUDIT_COMPLETE_PENDING_HUMAN_DECISION"
    assert payload["scope"]["read_only"] is True
    assert payload["scope"]["production_import_performed"] is False
    assert payload["scope"]["neo4j_connected"] is False
    assert payload["scope"]["source_artifacts_modified"] is False

    classification = payload["citation_classification"]
    assert classification["total"] == 208
    assert len(classification["items"]) == 208
    assert classification["category_counts"] == {
        "resolvable_parser_or_normalization": 66,
        "reference_exists_body_match_failed": 97,
        "unresolvable_external_missing_or_noise": 42,
        "needs_human_semantic_judgment": 3,
    }
    assert sum(classification["category_counts"].values()) == 208
    assert classification["subtype_counts"] == {
        "non_citation_or_date_artifact": 13,
        "missing_number_entry_recovered": 6,
        "reference_entry_still_not_cited_or_unmatched": 97,
        "identity_key_corrected": 31,
        "reference_entry_missing_or_external": 15,
        "same_surname_year_multiple_candidates": 3,
        "reference_entry_now_matched": 27,
        "reference_numbering_unavailable": 2,
        "missing_numbered_reference_entry": 12,
        "surname_normalized_with_particles_or_org": 2,
    }
    assert classification["by_paper"]["P017"]["reference_exists_body_match_failed"] == 39
    assert all(
        item["category"] in classification["category_labels"]
        for item in classification["items"]
    )
    assert all(item["human_decision"] is None for item in classification["items"])
    assert all(item["machine_verified"] is False for item in classification["items"])
    assert all(
        item["resolved_in_source_artifact"] is False
        for item in classification["items"]
    )

    by_id = {item["item_id"]: item for item in classification["items"]}
    assert by_id["P002_REV003"]["category"] == "resolvable_parser_or_normalization"
    assert by_id["P002_REV003"]["new_machine_check"]["rebuilt_relation_id"] == "P002_R007"
    assert by_id["P002_REV004"]["new_machine_check"]["rebuilt_relation_id"] == "P002_R025"
    assert by_id["P003_REV009"]["subtype"] == "identity_key_corrected"
    assert by_id["P003_REV009"]["new_machine_check"]["new_surname"] == "Microsoft"
    assert by_id["P016_REV008"]["subtype"] == "surname_normalized_with_particles_or_org"
    assert by_id["P016_REV008"]["new_machine_check"]["new_surname"] == "Van der Maaten"
    assert by_id["P018_REV005"]["subtype"] == "missing_number_entry_recovered"
    assert by_id["P005_REV004"]["category"] == "needs_human_semantic_judgment"
    assert by_id["P019_REV011"]["category"] == "needs_human_semantic_judgment"
    assert by_id["P019_REV013"]["category"] == "needs_human_semantic_judgment"

    rebuild = payload["machine_rebuild_comparison"]
    assert len(rebuild) == 19
    assert sum(item["matched"] for item in rebuild.values()) == 1691
    assert sum(item["review_items"] for item in rebuild.values()) == 146
    assert rebuild["P002"]["matched"] == 68
    assert rebuild["P010"]["matched"] == 78
    assert rebuild["P016"]["matched"] == 64
    assert rebuild["P018"]["matched"] == 38


@_NEEDS_DATA
def test_phase_c_name_red_flag_register_matches_10_known_flags(phase_c_payload):
    payload, _, _ = phase_c_payload
    register = payload["name_red_flag_register"]
    assert register["total_relations"] == 10
    assert register["flag_counts"] == {
        "author_year_surname": 4,
        "single_token_name": 1,
        "url_in_name": 1,
        "edge_punctuation_fragment": 4,
    }
    assert register["flag_relation_ids"] == {
        flag: sorted(ids) for flag, ids in KNOWN_RED_FLAGS.items()
    }
    assert {
        item["relation_id"] for item in register["items"]
    } == {rid for ids in KNOWN_RED_FLAGS.values() for rid in ids}
    for item in register["items"]:
        assert item["review_flag_status"] == "ISOLATED_PENDING_HUMAN_REVIEW"
        assert item["human_decision"] is None
        assert item["machine_verified"] is False
        assert item["auto_rejected"] is False
        assert item["auto_merged"] is False
        assert item["suggested_human_question"]
        assert item["reference_entry"]
        assert item["citation_marker"]


@_NEEDS_DATA
def test_phase_c_duplicate_analysis_registers_without_merging(phase_c_payload):
    payload, _, _ = phase_c_payload
    duplicates = payload["duplicate_analysis"]
    target = duplicates["target_name_duplicate_groups"]
    assert target["total_groups"] == 14
    assert target["relations_in_groups"] == 28
    assert target["category_counts"] == {
        "source_data_duplicate": 8,
        "identity_unclear": 5,
        "parser_duplicate_or_misattribution": 1,
    }
    p017_parser_groups = [
        group
        for group in target["items"]
        if group["category"] == "parser_duplicate_or_misattribution"
    ]
    assert len(p017_parser_groups) == 1
    assert p017_parser_groups[0]["relation_ids"] == ["P017_R040", "P017_R193"]
    assert p017_parser_groups[0]["paper_id"] == "P017"

    cross = duplicates["cross_paper_identical_reference_groups"]
    assert cross["total_groups"] == 12
    assert cross["paper_pair_counts"] == {"P014+P015": 12}
    assert all(group["papers"] == ["P014", "P015"] for group in cross["items"])

    for group in target["items"]:
        assert group["handling"] == "REGISTER_ONLY_PENDING_HUMAN_REVIEW"
        assert group["human_decision"] is None
        assert group["machine_verified"] is False
        assert group["auto_merged"] is False
        assert group["auto_deleted"] is False
        assert group["suggested_human_question"]
        assert len(group["relation_ids"]) >= 2
    for group in cross["items"]:
        assert group["handling"] == "REGISTER_ONLY_PENDING_HUMAN_REVIEW"
        assert group["human_decision"] is None
        assert group["auto_merged"] is False
        assert group["auto_deleted"] is False


@_NEEDS_DATA
def test_phase_c_review_package_contains_all_pending_human_items(phase_c_payload):
    payload, _, _ = phase_c_payload
    package = payload["review_package"]
    assert package["status"] == "PHASE_C_REVIEW_PACKAGE_PENDING_HUMAN_DECISION"
    assert package["read_only"] is True
    assert package["production_import_performed"] is False
    assert package["neo4j_connected"] is False
    assert package["source_artifacts_modified"] is False
    assert package["summary"] == {
        "needs_human_review_relations": 7,
        "candidate_relations": 73,
        "name_red_flag_relations": 10,
        "duplicate_target_name_groups": 14,
        "cross_paper_identical_reference_groups": 12,
        "citation_matching_review_items": 208,
        "other_review_items": 271,
        "review_items_total": 479,
        "review_items_reconciled_total": 479,
        "human_decisions_recorded": 0,
    }
    items = package["items"]
    assert len(items["needs_human_review_relations"]) == 7
    assert len(items["candidate_relations"]) == 73
    assert len(items["name_red_flag_relations"]) == 10
    assert len(items["duplicate_target_name_groups"]) == 14
    assert len(items["cross_paper_identical_reference_groups"]) == 12
    assert len(items["citation_matching_review_items"]) == 208
    assert len(items["other_review_items"]) == 271
    assert {item["relation_id"] for item in items["needs_human_review_relations"]} == {
        "P002_R025",
        "P002_R034",
        "P002_R042",
        "P002_R043",
        "P002_R050",
        "P002_R051",
        "P002_R071",
    }
    for collection in (
        "needs_human_review_relations",
        "candidate_relations",
        "name_red_flag_relations",
    ):
        for item in items[collection]:
            assert item["human_decision"] is None
            assert item["machine_verified"] is False
            assert item["suggested_human_question"]
    for collection in (
        "duplicate_target_name_groups",
        "cross_paper_identical_reference_groups",
    ):
        for item in items[collection]:
            assert item["human_decision"] is None
            assert item["machine_verified"] is False
    for item in items["other_review_items"]:
        assert item["human_decision"] is None
        assert item["machine_verified"] is False
        assert item["suggested_human_question"]


def test_phase_c_red_flag_register_ignores_focus_needs_human_review_entries():
    entries = [
        {
            "paper_id": "P900",
            "relation_id": "P900_R001",
            "source_entity": {"entity_id": "P900_PAPER"},
            "target_entity": {"entity_id": "P900_CITED001", "canonical_name": "Das 2017"},
            "semantic_review_status": "NEEDS_HUMAN_REVIEW",
        },
        {
            "paper_id": "P900",
            "relation_id": "P900_R002",
            "source_entity": {"entity_id": "P900_PAPER"},
            "target_entity": {"entity_id": "P900_CITED002", "canonical_name": "Das 2018"},
            "semantic_review_status": "PASSED_MACHINE_NAME_SCREEN",
        },
    ]
    register = build_name_red_flag_register(entries)
    assert register["total_relations"] == 1
    assert register["flag_relation_ids"]["author_year_surname"] == ["P900_R002"]


def test_phase_c_duplicate_analysis_keeps_unknown_groups_unclear():
    entries = [
        {
            "paper_id": "P900",
            "relation_id": "P900_R001",
            "target_entity": {"entity_id": "P900_CITED001", "canonical_name": "Same Title"},
            "reference_entry": "[1] Same Title. 2020.",
        },
        {
            "paper_id": "P900",
            "relation_id": "P900_R002",
            "target_entity": {"entity_id": "P900_CITED002", "canonical_name": "Same Title"},
            "reference_entry": "[2] Same Title. 2020.",
        },
    ]
    analysis = build_duplicate_analysis(entries)
    group = analysis["target_name_duplicate_groups"]["items"][0]
    assert group["category"] == "identity_unclear"
    assert group["handling"] == "REGISTER_ONLY_PENDING_HUMAN_REVIEW"
    assert group["auto_merged"] is False
    assert group["auto_deleted"] is False
    assert group["normalized_equal_after_number_strip"] is True
    assert analysis["cross_paper_identical_reference_groups"]["total_groups"] == 0


@_NEEDS_DATA
def test_phase_c_outputs_and_markdown_render(phase_c_payload, tmp_path):
    payload, _, _ = phase_c_payload
    paths = write_phase_c_outputs(payload, tmp_path)
    assert len(paths) == 8
    assert all(path.is_file() for path in paths.values())

    citation_json = json.loads(paths["citation_json"].read_text(encoding="utf-8"))
    red_flags_json = json.loads(paths["red_flags_json"].read_text(encoding="utf-8"))
    duplicates_json = json.loads(paths["duplicates_json"].read_text(encoding="utf-8"))
    package_json = json.loads(paths["package_json"].read_text(encoding="utf-8"))
    assert citation_json["citation_classification"]["total"] == 208
    assert red_flags_json["name_red_flag_register"]["total_relations"] == 10
    assert (
        duplicates_json["duplicate_analysis"]["target_name_duplicate_groups"][
            "total_groups"
        ]
        == 14
    )
    assert package_json["review_package"]["summary"]["candidate_relations"] == 73
    assert package_json["machine_rebuild_comparison"]["P002"]["matched"] == 68

    assert "阶段 C1" in render_citation_classification_markdown(payload)
    assert "P002_REV003" in render_citation_classification_markdown(payload)
    assert "P017_R040" in render_red_flags_markdown(payload)
    assert "P014+P015" in render_duplicates_markdown(payload)
    package_md = render_review_package_markdown(payload)
    assert "阶段 C3" in package_md
    assert "P002_R025" in package_md
    assert "human_decision=null" in package_md


@_NEEDS_DATA
def test_phase_c_cli_writes_read_only_outputs(tmp_path):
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
            "--phase-c",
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
    assert "PHASE_C_AUDIT_COMPLETE_PENDING_HUMAN_DECISION" in result.stdout
    assert "classifications=208" in result.stdout
    assert "red_flags=10" in result.stdout
    assert "duplicate_target_groups=14" in result.stdout
    assert _hashes() == before
    assert (tmp_path / "shadow_phase_c_citation_classification.json").is_file()
    assert (tmp_path / "shadow_phase_c_name_red_flags.json").is_file()
    assert (tmp_path / "shadow_phase_c_duplicates.json").is_file()
    assert (tmp_path / "shadow_phase_c_review_package.json").is_file()
    assert not (SHADOW_DIR / "shadow_phase_c_review_package.json").exists()
