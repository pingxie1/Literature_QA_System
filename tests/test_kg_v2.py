"""V2 使用独立版本，不能改变 K1 实际读取的块。"""
import json

import pytest

from src.extraction.alias import check_review_table, load_review_table
from src.extraction.cites_channel import collect_citation_keys, scan_numeric_citations
from src.extraction.references_parser import parse_reference
from src.extraction.seed_channel import build_for_paper, coupled_applied_to
from src.extraction.validators import ValidationReport, _r4_proposes, build_context, validate_doc
from src.paths import GRAPH_DIR, PROJECT_ROOT
from src.chunking.store import load_artifacts, active_version
from src.config.settings import load_config
from src.pipeline.qa_pipeline import _load_or_build_chunks

VERSION = "v3_s30_pages_p020"
FULL = GRAPH_DIR / "v2/full"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def source(pid):
    return read(next((PROJECT_ROOT / "data/extraction").glob(pid + "_*.json")))


def test_reviewed_auto_and_drift_guard():
    extraction = source("P003")
    paper = extraction["paper"]
    table = load_review_table("P003", paper)
    seed = build_for_paper("P003", extraction)
    assert seed.mode == "reviewed"
    assert "GraphRAG" in [e["canonical_name"] for e in seed.doc["entities"]]
    paper["method"]["proposed"].reverse()
    with pytest.raises(ValueError, match="漂移"):
        check_review_table(table, "P003", paper)


def test_roles_and_evidence_guard():
    edge = dict(relation_id="P001_R001", relation_type="PROPOSES", target_entity_id="P001_M001",
                basis="test", evidence=[{"evidence_text": "We use an existing retriever."}])
    report = ValidationReport("P001", "auto")
    relations = [edge]
    _r4_proposes(report, relations, reviewed=True)
    assert not relations and report.warnings and report.errors
    relations = [dict(edge, confirmed_contribution=True)]
    _r4_proposes(report, relations, reviewed=True)
    assert len(relations) == 1
    relations.append(dict(edge, relation_type="USES"))
    _r4_proposes(report, relations, reviewed=True)
    assert not relations


def test_coupled_applied_to_excludes_nested_and_cross_sentence():
    method = dict(entity_id="M", canonical_name="Dense Passage Retrieval", aliases=["DPR"])
    task = dict(entity_id="T", canonical_name="Passage Retrieval", aliases=[])
    def pairs(text):
        return list(coupled_applied_to([method], [task], [dict(block_type="paragraph", content=text)]))
    assert not pairs("Dense Passage Retrieval works.")
    assert not pairs("We test DPR. Passage retrieval is difficult.")
    quote = "We test DPR for passage retrieval."
    assert pairs(quote) == [("M", "T", quote)]


@pytest.mark.parametrize("text,author", [
    ("See [Van der Maaten et al., 2020]", "van der maaten"), ("Kim 2020", "kim"),
    ("Smith et al., (2020)", "smith"), ("Chen’s (2020)", "chen"),
    ("OpenAI Research (2020)", "openai research"),
])
def test_extended_citations_keep_original_surface(text, author):
    assert any(k.key == (author, 2020, None) and k.surface in text
               for k in collect_citation_keys(text, extended=True))


def test_numeric_variants_and_undated_reference():
    assert [c.number for c in scan_numeric_citations("¹² $^{13—15}$", superscript=True)] == [12, 13, 14, 15]
    ref = parse_reference("[5] Brave Software. Brave Search API.", extended=True)
    assert ref.number == 5 and ref.year is None and ref.title == "Brave Search API"


def test_full_graphs_and_k1():
    report = read(FULL / "extraction_report.json")
    assert report["chunks_version"] == VERSION
    assert report["totals"]["errors"] == 0 and report["totals"]["cites_19"] >= 1691
    scores = report["p001"]
    assert scores["cites"]["iou"] >= .8
    assert scores["PROPOSES"]["missing"] == scores["PROPOSES"]["extra"] == []
    for key, target in zip(("AUTHORED_BY", "USES_DATASET", "EVALUATES_WITH", "APPLIED_TO"), (8, 5, 3, 3)):
        assert scores[key]["matches"] >= target
    links = read(FULL / "k1_crosswalk.json")
    assert len(links) == 73 and all(x["ok"] for x in links)
    assert {x["k1_id"] for x in links if not x["relation_id"]} == {"P017_R026", "P017_R034"}
    assert sum(bool(x["resolved_target"]) for x in links) == 52
    chunks = load_artifacts(VERSION)[0]
    fixes = 0
    kinds, relations = set(), set()
    for n in range(1, 21):
        pid = f"P{n:03}"
        table = load_review_table(pid, source(pid)["paper"])
        fixes += len(table["k1_fixes"])
        graph = read(FULL / f"{pid}_graph.json")
        assert graph["paper_id"] == pid
        ctx = build_context(pid, "auto", chunks=[c for c in chunks if c.paper_id == pid])
        assert not validate_doc(graph, ctx, profile="auto").errors
        by_id = {e["entity_id"]: e for e in graph["entities"]}
        kinds.update(e["entity_type"] for e in graph["entities"])
        assert len(by_id) == len(graph["entities"])
        assert len({r["relation_id"] for r in graph["relations"]}) == len(graph["relations"])
        proposed = set()
        for r in graph["relations"]:
            kind = r["relation_type"]
            relations.add(kind)
            assert all(ev["page"] == ev["pdf_pages"][0] for ev in r["evidence"])
            target = by_id[r["target_entity_id"]]
            if kind == "PROPOSES":
                assert r["basis"] and r["decided_by"] == "Agent"
                proposed.add(target["canonical_name"])
            if n in (8, 17):
                assert kind in {"AUTHORED_BY", "CITES"}
            if kind == "CITES":
                assert r["target_entity_id"].startswith(pid + "_CITED")
        if n == 2:
            assert {"RAG-Sequence", "RAG-Token"} <= proposed
        if n in (12, 18):
            assert any(e["entity_type"] == "Dataset" and e["canonical_name"] in proposed
                       for e in graph["entities"])
    assert fixes == 154
    assert kinds == {"Author", "Paper", "Dataset", "Metric", "Task", "Method"}
    assert relations == {"PROPOSES", "USES", "AUTHORED_BY", "USES_DATASET",
                         "EVALUATES_WITH", "APPLIED_TO", "CITES"}


def test_v2_preserves_active_chunks_and_runtime():
    active = active_version()
    assert active in {"v3_s30_pages", VERSION}
    old = load_artifacts("v3_s30_pages")
    new = load_artifacts(VERSION)
    assert new[2]["papers"] == 20
    for before, after in zip(old[:2], new[:2]):
        assert before == [c for c in after if c.paper_id != "P020"]
        assert all(c.page for c in after if c.paper_id == "P020")
    expected = new[:2] if active == VERSION else old[:2]
    assert _load_or_build_chunks(load_config()) == expected
