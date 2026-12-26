"""Offline UI test. No model, index, database or browser server required."""
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def offline_graph(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "mock://offline")


def graph_ready(**kwargs):
    return "KG_READY", "本次重连成功"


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
                        lambda settings: SimpleNamespace(answer_question=answer, last_answer_trace=None,
                                                         graph_status=graph_ready))
    ui = testing.AppTest.from_file(str(Path(__file__).parents[1]/"app.py")).run(timeout=20)
    assert not ui.exception
    assert any("Neo4j 已降级" in w.value for w in ui.warning)
    assert any("model_name=" in c.value and "reasoning_effort=" in c.value for c in ui.caption)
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
                          graph_candidate_k=30, prompt_style="structured_graph", bypass_cache=False)]
    assert any("Source → CITES → Target" in t.value for t in ui.text)
    assert any("Neo4j 就绪" in s.value and "重连成功" in s.value for s in ui.success)


@pytest.mark.parametrize("count,draft,dropped,final,expected", [
    (0, "insufficient_evidence", 0, "insufficient_evidence", "未检到证据"),
    (2, "insufficient_evidence", 0, "insufficient_evidence", "模型主动拒答"),
    (2, "answered", 1, "insufficient_evidence", "引用校验器裁剪降级"),
    (2, "answered", 1, "answered", "已删除 1 句"),
])
def test_bypass_and_run_diagnostics(monkeypatch, count, draft, dropped, final, expected):
    testing = pytest.importorskip("streamlit.testing.v1")
    from src.pipeline import qa_pipeline
    from src.schemas.answer import AnswerResult
    from src.schemas.runtime import RuntimeStatus

    calls = []
    trace = dict(evidence_count=count, draft_status=draft, elapsed_seconds=1.23,
                 validation=dict(dropped_sentences=dropped, warnings=["原文没有该数字"] if dropped else []))

    def answer(question, **params):
        calls.append(params["bypass_cache"])
        runtime = RuntimeStatus(requested_mode=params["mode"], llm_status="ok",
                                kg_capability="KG_READY" if count else "KG_UNAVAILABLE",
                                degraded=not count, cache_hit=not calls[-1],
                                llm_called=calls[-1], llm_latency_ms=125 if calls[-1] else 0)
        return AnswerResult(question=question, answer="fixture", status=final, mode=params["mode"],
                            runtime=runtime)

    monkeypatch.setattr(qa_pipeline, "build_runtime",
                        lambda settings: SimpleNamespace(answer_question=answer, last_answer_trace=trace,
                                                         graph_status=graph_ready))
    ui = testing.AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run(timeout=20)
    ui.checkbox(key="bypass_cache").check()
    ui.button[0].click().run()
    assert not ui.exception and calls == [True]
    summary = " ".join(c.value for c in ui.caption)
    assert ("图谱就绪（KG_READY）" if count else "图谱降级（KG_UNAVAILABLE）") in summary
    assert all(x in summary for x in ("实时调用", "LLM ok", "125 ms", "1.23 s"))
    assert any(expected in w.value for w in ui.warning)
    if dropped:
        assert any("原文没有该数字" in t.value for t in ui.text)
    if final == "answered":
        ui.checkbox(key="bypass_cache").uncheck()
        ui.button[0].click().run()
        assert calls == [True, False] and any("缓存命中" in c.value for c in ui.caption)
