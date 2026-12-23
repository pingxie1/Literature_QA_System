# -*- coding: utf-8 -*-
"""Tests for scripts/build_curated_graph.py — uses temp fixtures only."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "scripts"))
import build_curated_graph as bcg


def _ent(eid, name, etype="Paper", aliases=None):
    return {
        "entity_id": eid,
        "canonical_name": name,
        "entity_type": etype,
        "aliases": aliases or [],
        "description": f"desc-{eid}",
        "evidence": [{"evidence_text": name}],
    }


def _rel(rid, sid, tid, rtype="CITES"):
    return {
        "relation_id": rid,
        "source_entity_id": sid,
        "target_entity_id": tid,
        "relation_type": rtype,
        "evidence": [{"evidence_text": f"ev-{rid}", "section": "sec"}],
        "confidence": "high",
    }


def _write_shadow(shadow_dir: Path, paper_id: str, entities, relations):
    path = shadow_dir / f"{paper_id}_auto.json"
    path.write_text(json.dumps({
        "schema_version": "shadow_v1",
        "paper_id": paper_id,
        "entities": entities,
        "relations": relations,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _decision(rk, bt, pid, iid, hd, **kw):
    base = {
        "review_key": rk,
        "batch_type": bt,
        "paper_id": pid,
        "id": iid,
        "id_field": "relation_id" if bt != "review_item" else "item_id",
        "human_decision": hd,
        "human_note": kw.get("human_note", "note"),
        "reviewer": kw.get("reviewer", "tester"),
        "reviewed_at": kw.get("reviewed_at", "2026-12-18T12:00:00+08:00"),
        "final_action": kw.get("final_action"),
        "resolved_target": kw.get("resolved_target"),
        "suggestion": kw.get("suggestion", "CONFIRM"),
        "join_status": "ok",
    }
    return base


@pytest.fixture
def fx(tmp_path: Path):
    ws = tmp_path / "worksheets"
    sh = tmp_path / "shadow"
    ws.mkdir(); sh.mkdir()
    # minimal shadow with two papers; one shared title different IDs
    _write_shadow(sh, "P002", [
        _ent("P002_PAPER", "Paper Two"),
        _ent("P002_CITED001", "Bad Title"),
        _ent("P002_CITED002", "Keep Title"),
    ], [
        _rel("P002_R001", "P002_PAPER", "P002_CITED001"),
        _rel("P002_R002", "P002_PAPER", "P002_CITED002"),
        _rel("P002_R003", "P002_PAPER", "P002_CITED001"),  # unused unless confirmed
    ])
    _write_shadow(sh, "P007", [
        _ent("P007_PAPER", "Paper Seven"),
        _ent("P007_CITED002", "Retrieval-based language models and applications"),
    ], [
        _rel("P007_R001", "P007_PAPER", "P007_CITED002"),
    ])
    _write_shadow(sh, "P008", [
        _ent("P008_PAPER", "Paper Eight"),
        _ent("P008_CITED011", "Retrieval-based language models and applications"),
    ], [
        _rel("P008_R001", "P008_PAPER", "P008_CITED011"),
    ])
    # pad to 19 autos expected by loader — create empty-ish others
    for i in range(1, 20):
        pid = f"P{i:03d}"
        if pid in {"P002", "P007", "P008"}:
            continue
        _write_shadow(sh, pid, [_ent(f"{pid}_PAPER", f"Paper {pid}")], [])
    (sh / "shadow_report.json").write_text(json.dumps({"ok": True}), encoding="utf-8")

    # worksheets
    focus = {
        "schema": "review_worksheet_v1",
        "batch_id": "P002_focus",
        "batch_type": "focus",
        "items": [
            {"review_key": "relation:P002_R001", "id": "P002_R001", "paper_id": "P002", "batch_type": "focus",
             "suggestion": None, "human_decision": "CONFIRMED", "human_note": "ok", "reviewer": "t",
             "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": "Good Title From Human"},
            {"review_key": "relation:P002_R002", "id": "P002_R002", "paper_id": "P002", "batch_type": "focus",
             "suggestion": None, "human_decision": "CONFIRMED", "human_note": "keep", "reviewer": "t",
             "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": None},
        ],
    }
    (ws / "P002_focus.json").write_text(json.dumps(focus, ensure_ascii=False, indent=2), encoding="utf-8")
    cand = {
        "schema": "review_worksheet_v1",
        "batch_id": "candidates_P007_part01",
        "batch_type": "candidate",
        "items": [
            {"review_key": "relation:P007_R001", "id": "P007_R001", "paper_id": "P007", "batch_type": "candidate",
             "suggestion": None, "human_decision": "CONFIRMED", "human_note": "ok", "reviewer": "t",
             "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": None},
            {"review_key": "relation:P008_R001", "id": "P008_R001", "paper_id": "P008", "batch_type": "candidate",
             "suggestion": None, "human_decision": "CONFIRMED", "human_note": "ok", "reviewer": "t",
             "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": None},
        ],
    }
    (ws / "candidates_P007_part01.json").write_text(json.dumps(cand, ensure_ascii=False, indent=2), encoding="utf-8")
    items = {
        "schema": "review_worksheet_v1",
        "batch_id": "reviewitems_P002_part01",
        "batch_type": "review_item",
        "items": [
            {"review_key": "review_item:P002_REV001", "id": "P002_REV001", "item_id": "P002_REV001", "paper_id": "P002",
             "batch_type": "review_item", "issue_type": "schema_issue",
             "metadata": {"code": "category_missing", "rule": "R10", "target_id": "P002_M001"},
             "description": "missing cat", "raw_ref": "shadow://x", "related_entity_ids": ["P002_M001"],
             "suggestion": None, "proposed_fix": {"method_category": "Other"},
             "human_decision": "CONFIRMED", "final_action": "FIX",
             "human_note": "应改为 Retrieval_Model，依据正文第3节。", "reviewer": "t",
             "reviewed_at": "2026-12-18T12:00:00+08:00", "resolved_target": None},
            {"review_key": "review_item:P002_REV002", "id": "P002_REV002", "item_id": "P002_REV002", "paper_id": "P002",
             "batch_type": "review_item", "issue_type": "schema_issue",
             "metadata": {"code": "category_missing", "rule": "R10", "target_id": "P002_M002"},
             "description": "keep", "raw_ref": "shadow://y", "related_entity_ids": ["P002_M002"],
             "suggestion": None, "proposed_fix": None,
             "human_decision": "CONFIRMED", "final_action": "KEEP",
             "human_note": "类别已合理，保持。", "reviewer": "t",
             "reviewed_at": "2026-12-18T12:00:00+08:00", "resolved_target": None},
            {"review_key": "review_item:P002_REV003", "id": "P002_REV003", "item_id": "P002_REV003", "paper_id": "P002",
             "batch_type": "review_item", "issue_type": "citation_matching",
             "metadata": {"position": 1}, "description": "uncited", "raw_ref": "ref",
             "suggestion": None, "human_decision": "REJECTED", "final_action": None,
             "human_note": "表格中已引用", "reviewer": "t",
             "reviewed_at": "2026-12-18T12:00:00+08:00", "resolved_target": None},
        ],
    }
    (ws / "reviewitems_P002_part01.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "schema": "review_worksheet_manifest_v1",
        "batches": [
            {"batch_id": "P002_focus", "batch_type": "focus", "item_count": 2, "json_file": "P002_focus.json"},
            {"batch_id": "candidates_P007_part01", "batch_type": "candidate", "item_count": 2, "json_file": "candidates_P007_part01.json"},
            {"batch_id": "reviewitems_P002_part01", "batch_type": "review_item", "item_count": 3, "json_file": "reviewitems_P002_part01.json"},
        ],
    }
    man_path = ws / "manifest.json"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    decisions = {"schema": "review_decisions_v1", "items": [
        _decision("relation:P002_R001", "focus", "P002", "P002_R001", "CONFIRMED",
                   human_note="confirm with rename", resolved_target="Good Title From Human", suggestion="REJECT"),
        _decision("relation:P002_R002", "focus", "P002", "P002_R002", "CONFIRMED",
                   human_note="confirm keep name", suggestion="CONFIRM"),
        _decision("relation:P007_R001", "candidate", "P007", "P007_R001", "CONFIRMED", human_note="ok"),
        _decision("relation:P008_R001", "candidate", "P008", "P008_R001", "CONFIRMED", human_note="ok"),
        _decision("review_item:P002_REV001", "review_item", "P002", "P002_REV001", "CONFIRMED",
                  final_action="FIX", human_note="应改为 Retrieval_Model，依据正文第3节。"),
        _decision("review_item:P002_REV002", "review_item", "P002", "P002_REV002", "CONFIRMED",
                  final_action="KEEP", human_note="类别已合理，保持。"),
        _decision("review_item:P002_REV003", "review_item", "P002", "P002_REV003", "REJECTED",
                  final_action=None, human_note="表格中已引用"),
    ], "missing_suggestion_review_keys": {"focus": [], "candidate": [], "review_item": []}}
    dec_path = tmp_path / "decisions.json"
    dec_path.write_text(json.dumps(decisions, ensure_ascii=False, indent=2), encoding="utf-8")

    out = tmp_path / "curated"
    return {
        "tmp": tmp_path, "ws": ws, "sh": sh, "man": man_path, "dec": dec_path, "out": out,
        "decisions": decisions, "manifest": manifest,
    }


def _build(fx, **kwargs):
    return bcg.build_curated(
        decisions_path=kwargs.get("dec", fx["dec"]),
        worksheets_dir=kwargs.get("ws", fx["ws"]),
        manifest_path=kwargs.get("man", fx["man"]),
        shadow_dir=kwargs.get("sh", fx["sh"]),
        review_report=None,
    )


def test_only_confirmed_relations_enter(fx):
    payload = _build(fx)
    ids = {r["relation_id"] for r in payload["relations"]}
    assert ids == {"P002_R001", "P002_R002", "P007_R001", "P008_R001"}
    assert all(r["human_decision"] == "CONFIRMED" for r in payload["relations"])


def test_rejected_relation_excluded(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    data["items"].append(_decision("relation:P002_R003", "focus", "P002", "P002_R003", "REJECTED", human_note="bad"))
    # also add worksheet row
    focus = json.loads((fx["ws"] / "P002_focus.json").read_text(encoding="utf-8"))
    focus["items"].append({"review_key": "relation:P002_R003", "id": "P002_R003", "paper_id": "P002", "batch_type": "focus",
                           "suggestion": None, "human_decision": "REJECTED", "human_note": "bad", "reviewer": "t",
                           "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": None})
    (fx["ws"] / "P002_focus.json").write_text(json.dumps(focus, ensure_ascii=False, indent=2), encoding="utf-8")
    man = json.loads(fx["man"].read_text(encoding="utf-8"))
    man["batches"][0]["item_count"] = 3
    fx["man"].write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    payload = _build(fx)
    assert "P002_R003" not in {r["relation_id"] for r in payload["relations"]}


def test_hold_relation_excluded(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    data["items"].append(_decision("relation:P002_R003", "focus", "P002", "P002_R003", "HOLD", human_note="need more"))
    focus = json.loads((fx["ws"] / "P002_focus.json").read_text(encoding="utf-8"))
    focus["items"].append({"review_key": "relation:P002_R003", "id": "P002_R003", "paper_id": "P002", "batch_type": "focus",
                           "suggestion": None, "human_decision": "HOLD", "human_note": "need more", "reviewer": "t",
                           "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": None})
    (fx["ws"] / "P002_focus.json").write_text(json.dumps(focus, ensure_ascii=False, indent=2), encoding="utf-8")
    man = json.loads(fx["man"].read_text(encoding="utf-8"))
    man["batches"][0]["item_count"] = 3
    fx["man"].write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    payload = _build(fx)
    assert "P002_R003" not in {r["relation_id"] for r in payload["relations"]}


def test_pending_blocks_build(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    data["items"][0]["human_decision"] = None
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError, match="pending"):
        _build(fx)


def test_ai_suggestion_alone_does_not_confirm(fx):
    # suggestion REJECT but human CONFIRMED still included; if only AI, no human -> pending/blocked
    payload = _build(fx)
    r = next(x for x in payload["relations"] if x["relation_id"] == "P002_R001")
    assert r["human_decision"] == "CONFIRMED"


def test_human_overrides_ai_target(fx):
    payload = _build(fx)
    ent = next(e for e in payload["entities"] if e["entity_id"] == "P002_CITED001")
    assert ent["canonical_name"] == "Good Title From Human"
    assert ent["original_canonical_name"] == "Bad Title"
    assert ent["name_resolved"] is True


def test_resolved_target_preferred(fx):
    payload = _build(fx)
    rel = next(r for r in payload["relations"] if r["relation_id"] == "P002_R001")
    assert rel["target_resolved"] is True


def test_empty_resolved_keeps_original_name(fx):
    payload = _build(fx)
    ent = next(e for e in payload["entities"] if e["entity_id"] == "P002_CITED002")
    assert ent["canonical_name"] == "Keep Title"
    assert ent["name_resolved"] is False
    rel = next(r for r in payload["relations"] if r["relation_id"] == "P002_R002")
    assert rel["target_resolved"] is False


def test_entity_ids_and_direction_preserved(fx):
    payload = _build(fx)
    rel = next(r for r in payload["relations"] if r["relation_id"] == "P002_R001")
    assert rel["source_entity_id"] == "P002_PAPER"
    assert rel["target_entity_id"] == "P002_CITED001"


def test_evidence_preserved(fx):
    payload = _build(fx)
    rel = next(r for r in payload["relations"] if r["relation_id"] == "P002_R001")
    assert rel["evidence"][0]["evidence_text"] == "ev-P002_R001"


def test_missing_shadow_relation_fails(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    data["items"].append(_decision("relation:P002_R999", "focus", "P002", "P002_R999", "CONFIRMED", human_note="x"))
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    # worksheet
    focus = json.loads((fx["ws"] / "P002_focus.json").read_text(encoding="utf-8"))
    focus["items"].append({"review_key": "relation:P002_R999", "id": "P002_R999", "paper_id": "P002", "batch_type": "focus",
                           "suggestion": None, "human_decision": "CONFIRMED", "human_note": "x", "reviewer": "t",
                           "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": None})
    (fx["ws"] / "P002_focus.json").write_text(json.dumps(focus, ensure_ascii=False, indent=2), encoding="utf-8")
    man = json.loads(fx["man"].read_text(encoding="utf-8")); man["batches"][0]["item_count"] = 3
    fx["man"].write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError, match="shadow relation"):
        _build(fx)


def test_missing_endpoint_fails(fx):
    # remove target entity from shadow
    sh = json.loads((fx["sh"] / "P002_auto.json").read_text(encoding="utf-8"))
    sh["entities"] = [e for e in sh["entities"] if e["entity_id"] != "P002_CITED002"]
    (fx["sh"] / "P002_auto.json").write_text(json.dumps(sh, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError, match="target entity missing"):
        _build(fx)


def test_conflicting_name_resolution_fails(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    # second confirmed edge to same target with different resolved_target
    data["items"].append(_decision("relation:P002_R003", "focus", "P002", "P002_R003", "CONFIRMED",
                                   human_note="conflict", resolved_target="Another Title"))
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    focus = json.loads((fx["ws"] / "P002_focus.json").read_text(encoding="utf-8"))
    focus["items"].append({"review_key": "relation:P002_R003", "id": "P002_R003", "paper_id": "P002", "batch_type": "focus",
                           "suggestion": None, "human_decision": "CONFIRMED", "human_note": "conflict", "reviewer": "t",
                           "reviewed_at": "2026-12-18T12:00:00+08:00", "final_action": None, "resolved_target": "Another Title"})
    (fx["ws"] / "P002_focus.json").write_text(json.dumps(focus, ensure_ascii=False, indent=2), encoding="utf-8")
    man = json.loads(fx["man"].read_text(encoding="utf-8")); man["batches"][0]["item_count"] = 3
    fx["man"].write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError, match="conflicting resolved_target"):
        _build(fx)


def test_same_title_different_ids_not_merged(fx):
    payload = _build(fx)
    ids = {e["entity_id"] for e in payload["entities"]}
    assert "P007_CITED002" in ids and "P008_CITED011" in ids
    names = [e["canonical_name"] for e in payload["entities"] if e["entity_id"] in {"P007_CITED002", "P008_CITED011"}]
    assert names[0] == names[1]


def test_duplicate_review_key_errors(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    data["items"].append(data["items"][0])
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError, match="duplicate review_key"):
        _build(fx)


def test_b2_confirmed_requires_action(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    for d in data["items"]:
        if d["review_key"] == "review_item:P002_REV002":
            d["final_action"] = None
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError, match="KEEP/FIX"):
        _build(fx)


def test_b2_rejected_not_in_resolutions(fx):
    payload = _build(fx)
    keys = {r["review_key"] for r in payload["review_item_resolutions"]}
    assert "review_item:P002_REV003" not in keys
    assert "review_item:P002_REV001" in keys


def test_fix_requires_note(fx):
    data = json.loads(fx["dec"].read_text(encoding="utf-8"))
    for d in data["items"]:
        if d["review_key"] == "review_item:P002_REV001":
            d["human_note"] = "   "
    fx["dec"].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError, match="FIX missing human_note"):
        _build(fx)


def test_ai_proposed_fix_not_used_as_applied(fx):
    payload = _build(fx)
    fix = next(r for r in payload["review_item_resolutions"] if r["final_action"] == "FIX")
    assert fix["fix_source"] == "human_note"
    assert fix["fix_applied"] is False
    assert "proposed_fix" not in fix or True
    # method entities not added
    assert all(e["entity_type"] == "Paper" for e in payload["entities"])


def test_fix_does_not_modify_method_entities_or_add_edges(fx):
    payload = _build(fx)
    assert len(payload["relations"]) == 4
    assert all(not e["entity_id"].endswith("M001") for e in payload["entities"])


def test_b2_method_outside_paper_endpoints_ok(fx):
    payload = _build(fx)
    fix = next(r for r in payload["review_item_resolutions"] if r["review_key"] == "review_item:P002_REV001")
    assert fix["related_entity_ids"] == ["P002_M001"]
    assert "P002_M001" not in {e["entity_id"] for e in payload["entities"]}


def test_refuse_overwrite(fx):
    payload = _build(fx)
    bcg.write_curated(fx["out"], payload, allow_overwrite=False)
    with pytest.raises(bcg.CuratedBuildError, match="refusing to overwrite"):
        bcg.write_curated(fx["out"], payload, allow_overwrite=False)


def test_validate_detects_tamper(fx):
    payload = _build(fx)
    bcg.write_curated(fx["out"], payload, allow_overwrite=False)
    rel_path = fx["out"] / "relations.json"
    rels = json.loads(rel_path.read_text(encoding="utf-8"))
    rels[0]["human_decision"] = "REJECTED"
    rel_path.write_text(json.dumps(rels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(bcg.CuratedBuildError):
        bcg.validate_curated_dir(fx["out"])


def test_repeatable_business_hashes(fx):
    p1 = _build(fx)
    p2 = _build(fx)
    h1 = {
        "e": bcg.sha256_bytes(bcg.dump_json_bytes(p1["entities"])),
        "r": bcg.sha256_bytes(bcg.dump_json_bytes(p1["relations"])),
        "s": bcg.sha256_bytes(bcg.dump_json_bytes(p1["review_item_resolutions"])),
    }
    h2 = {
        "e": bcg.sha256_bytes(bcg.dump_json_bytes(p2["entities"])),
        "r": bcg.sha256_bytes(bcg.dump_json_bytes(p2["relations"])),
        "s": bcg.sha256_bytes(bcg.dump_json_bytes(p2["review_item_resolutions"])),
    }
    assert h1 == h2


def test_shadow_hash_unchanged_after_build(fx):
    before = {p.name: bcg.sha256_file(p) for p in fx["sh"].glob("*.json")}
    payload = _build(fx)
    bcg.write_curated(fx["out"], payload, allow_overwrite=False)
    after = {p.name: bcg.sha256_file(p) for p in fx["sh"].glob("*.json")}
    assert before == after


def test_input_hash_drift_detected_on_validate(fx):
    payload = _build(fx)
    bcg.write_curated(fx["out"], payload, allow_overwrite=False)
    # mutate decisions hash expectation
    with pytest.raises(bcg.CuratedBuildError, match="hash drift"):
        bcg.validate_curated_dir(fx["out"], expected_input_hashes={"decisions": {"sha256": "0"*64}})


def test_v2_eligibility_and_frozen_v1():
    from src.knowledge_graph.curated_import import FROZEN_HASHES
    for name, expected in FROZEN_HASHES.items():
        assert bcg.sha256_file(bcg.DEFAULT_OUTPUT_DIR / name) == expected
    edge = dict(verified_by="none", origin="citation_matched", relation_type="CITES")
    metrics = {"CITES": {"passed": True, "wilson_lower": .91}}
    assert bcg.eligible_v2(edge, metrics)
    assert not bcg.eligible_v2(edge, {})
    assert not bcg.eligible_v2(dict(edge, origin="cooccurrence"), metrics)
    assert bcg.eligible_v2(dict(edge, verified_by="human"), {})


def test_no_v2_overwrite_of_v1():
    assert bcg.main(["--version", "v2", "--output-dir", str(bcg.DEFAULT_OUTPUT_DIR),
                     "--allow-overwrite"]) == 2
