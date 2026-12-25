import json
from copy import deepcopy

import pytest

from scripts.apply_review_decisions import apply_one
from scripts.build_review_sheet import read_sheet, row, sample, statistics, write_sheet


def sample_row(**changes):
    result = row("spot_check", "P001", "USES", "Paper", "DPR", ["Evidence"], [1], "why")
    result.update(agent_verdict="correct", agent_reason="match")
    result.update(changes)
    return result


def test_stable_sample_and_resume(tmp_path):
    doc = dict(paper_id="P001", entities=[dict(entity_id=str(i), canonical_name=str(i))
                                        for i in range(52)], review_items=[],
               relations=[dict(source_entity_id="0", target_entity_id=str(i), relation_id=str(i),
                               relation_type="USES", evidence=[dict(evidence_text="example")])
                          for i in range(1, 52)])
    rows = sample([doc], {})
    doc["relations"].reverse()
    for r in doc["relations"]:
        r["relation_id"] = "new" + r["relation_id"]
    assert len(rows) == 40 and rows == sample([doc], {})
    path = tmp_path / "sheet.csv"
    write_sheet(path, [sample_row(human_verdict="agree")])
    write_sheet(path, [sample_row()])
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert read_sheet(path)[0]["human_verdict"] == "agree"
    with pytest.raises(ValueError):
        write_sheet(path, [sample_row(quotes="changed")])


def test_wilson_and_priority():
    rows = [sample_row() for _ in range(40)]
    rows[0].update(human_verdict="disagree")
    with pytest.raises(ValueError, match="human_note"):
        statistics(rows)
    rows[0]["human_note"] = "change"
    metric = statistics(rows)["relations"]["USES"]
    assert metric["correct"] == 39 and metric["human"] == 1 and metric["passed"]
    rows[1]["agent_verdict"] = "incorrect"
    assert not statistics(rows)["relations"]["USES"]["passed"]


@pytest.mark.parametrize("op", ["set_relation", "exclude_entry", "reject_applied_to",
                                "reject_citation", "cite_surface", "not_cited"])
def test_apply_idempotent(op):
    table = dict(entries=[dict(source_field="body", canonical_name="DPR", entity_type="Method")],
                 applied_to=[dict(method="DPR", task="QA")], citations={})
    doc = dict(entities=[dict(reference_position=2, canonical_name="Book", external=True)])
    fix = dict(op=op, source_field="body", relation_type="PROPOSES", position=2, surface="Author")
    r = sample_row(agent_fix=json.dumps(fix), human_verdict="agree", agent_verdict="incorrect")
    if op == "reject_applied_to":
        r.update(relation_type="APPLIED_TO", source="DPR", target="QA")
    elif op not in {"set_relation", "exclude_entry"}:
        r.update(relation_type="CITES", target="Book")
    apply_one(table, r, doc)
    before = deepcopy(table)
    apply_one(table, r, doc)
    assert table == before and '"verified_by": "human"' in json.dumps(table)
    if op == "set_relation":
        assert table["entries"][0]["relation_type"] == "PROPOSES"
    elif op == "exclude_entry":
        assert not table["applied_to"] and table["entries"][0]["origin"] == "excluded"
    elif op == "reject_applied_to":
        assert table["applied_to"][0]["decision"] == "REJECTED"
    else:
        assert table["citations"]["2"]["decision"] == {
            "reject_citation": "REJECTED", "cite_surface": "CONFIRMED", "not_cited": "NOT_CITED"}[op]


def test_apply_disambiguates_duplicate_cited_title_by_quotes():
    table = dict(entries=[], applied_to=[], citations={})
    doc = dict(
        entities=[
            dict(entity_id="P012_CITED025", reference_position=25, canonical_name="DPR", external=True),
            dict(entity_id="P012_CITED026", reference_position=26, canonical_name="DPR", external=True),
        ],
        relations=[
            dict(relation_type="CITES", target_entity_id="P012_CITED025",
                 evidence=[dict(evidence_text="[25]"), dict(evidence_text="[25] DPR")]),
            dict(relation_type="CITES", target_entity_id="P012_CITED026",
                 evidence=[dict(evidence_text="[26]"), dict(evidence_text="[26] DPR")]),
        ],
    )
    r = sample_row(relation_type="CITES", target="DPR", quotes="[26]\n[26] DPR", human_verdict="agree")
    apply_one(table, r, doc)
    assert list(table["citations"]) == ["26"]
    assert table["citations"]["26"]["verified_by"] == "human"
    ambiguous = sample_row(relation_type="CITES", target="DPR", quotes="unrelated", human_verdict="agree")
    with pytest.raises(ValueError):
        apply_one(table, ambiguous, doc)
