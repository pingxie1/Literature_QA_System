"""核验表与证据级别的回归检查。"""
import json

import pytest

from src.extraction.alias import check_review_table, load_review_table
from src.extraction.seed_channel import build_for_paper
from src.paths import PROJECT_ROOT


def source(pid):
    path = next((PROJECT_ROOT / "data/extraction").glob(pid + "_*.json"))
    return json.loads(path.read_text(encoding="utf8"))


@pytest.mark.parametrize("change", [
    {"method": "unknown"}, {"task": "unknown"}, {"basis": " "}, {"decision": "maybe"},
    {"quotes": []}, {"quotes": [""]}, {"decided_by": "bot"}, {"verified_by": "bot"}, {},
])
def test_bad_review_or_duplicate(change):
    paper = source("P001")["paper"]
    table = load_review_table("P001", paper)
    if not change:
        table["applied_to"].append(table["applied_to"][0])
    table["applied_to"][0].update(change)
    with pytest.raises(ValueError, match="applied_to"):
        check_review_table(table, "P001", paper)


@pytest.mark.parametrize("pid", ["P001", "P002", "P007", "P008", "P017"])
def test_reviewed_edges_and_survey_scope(pid):
    data = source(pid)
    table = load_review_table(pid, data["paper"])
    doc = build_for_paper(pid, data).doc
    names = {e["entity_id"]: e["canonical_name"] for e in doc["entities"]}
    edges = [r for r in doc["relations"] if r["relation_type"] == "APPLIED_TO"]
    expected = {(r["method"], r["task"]): r["quotes"] for r in table["applied_to"]
                if r["decision"] == "CONFIRMED"}
    assert len(edges) == len(expected)
    assert {(names[r["source_entity_id"]], names[r["target_entity_id"]]):
            [ev["evidence_text"] for ev in r["evidence"]] for r in edges} == expected
    assert len(doc["scope_excluded"]) == {"P008": 7, "P017": 3}.get(pid, 0)
    assert all(row["canonical_name"] not in names.values() for row in doc["scope_excluded"])
