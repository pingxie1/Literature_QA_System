"""Offline UI test. No model, index, database or browser server required."""
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_paper_scope_and_graph_ui(monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    from src.pipeline import qa_pipeline
    calls = []

    def answer(question, **params):
        calls.append(params)
        return SimpleNamespace(answer="fixture", status="answered", mode=params["mode"],
                               runtime=None, notice=None, retrieval_results=[],
                               citations=[dict(evidence_id="graph:R", paper_id="P005",
                                               relation_id="R", source_name="Source",
                                               target_name="Target", relation_type="CITES")])

    monkeypatch.setattr(qa_pipeline, "build_runtime",
                        lambda settings: SimpleNamespace(answer_question=answer))
    ui = testing.AppTest.from_file(str(Path(__file__).parents[1]/"app.py")).run(timeout=20)
    assert not ui.exception
    assert ui.radio[0].value == "hybrid_kg"
    assert len(ui.selectbox[1].options) == 5
    if "P005" not in (s.split(" ")[0] for s in ui.selectbox[0].options):
        pytest.skip("local metadata unavailable")
    ui.selectbox[0].select("P005")
    ui.selectbox[1].select(ui.selectbox[1].options[-1])
    ui.checkbox[0].check().run()
    ui.button[0].click().run()
    assert not ui.exception
    assert calls == [dict(strategy="S3", mode="hybrid_kg", top_k=5, paper_id="P005",
                          graph_candidate_k=30, prompt_style="structured_graph")]
    assert any("Source → CITES → Target" in t.value for t in ui.text)
