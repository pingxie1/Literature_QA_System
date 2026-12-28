"""Offline UI test. No model, index, database or browser server required."""
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def offline_graph(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "mock://offline")
    st = pytest.importorskip("streamlit")
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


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

    monkeypatch.setattr(qa_pipeline, "build_shared_backbone", lambda cfg: object())
    monkeypatch.setattr(qa_pipeline, "build_session_pipeline",
                        lambda backbone: SimpleNamespace(answer_question=answer, last_answer_trace={"validation": {"ok": True}},
                                                         graph_status=graph_ready))
    ui = testing.AppTest.from_file(str(Path(__file__).parents[1]/"app.py")).run(timeout=20)
    assert not ui.exception
    assert any("Neo4j 就绪" in w.value for w in ui.success)
    assert any("model_name=" in c.value and "reasoning_effort=" in c.value for c in ui.caption)
    assert ui.radio[0].value == "hybrid_kg"
    slider = ui.sidebar.slider[0]
    assert (slider.min, slider.max, slider.value) == (1, 12, 5)
    assert len(ui.selectbox[1].options) == 5
    if "P005" not in (s.split(" ")[0] for s in ui.selectbox[0].options):
        pytest.skip("local metadata unavailable")
    ui.selectbox[0].select("P005")
    ui.selectbox[1].select(ui.selectbox[1].options[-1])
    ui.checkbox[0].check().run()
    ui.button(key="submit").click().run()
    assert not ui.exception
    assert callable(calls[0].pop("on_retrieved"))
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
                 validation=dict(ok=True, dropped_sentences=dropped, warnings=["原文没有该数字"] if dropped else []))

    def answer(question, **params):
        calls.append(params["bypass_cache"])
        runtime = RuntimeStatus(requested_mode=params["mode"], llm_status="ok",
                                kg_capability="KG_READY" if count else "KG_UNAVAILABLE",
                                degraded=not count, cache_hit=not calls[-1],
                                llm_called=calls[-1], llm_latency_ms=125 if calls[-1] else 0)
        return AnswerResult(question=question, answer="fixture", status=final, mode=params["mode"],
                            runtime=runtime)

    monkeypatch.setattr(qa_pipeline, "build_shared_backbone", lambda cfg: object())
    monkeypatch.setattr(qa_pipeline, "build_session_pipeline",
                        lambda backbone: SimpleNamespace(answer_question=answer, last_answer_trace=trace,
                                                         graph_status=graph_ready))
    ui = testing.AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run(timeout=20)
    ui.checkbox(key="bypass_cache").check()
    ui.button(key="submit").click().run()
    assert not ui.exception and calls == [True]
    summary = " ".join(c.value for c in ui.caption)
    assert ("图谱就绪（KG_READY）" if count else "图谱降级（KG_UNAVAILABLE）") in summary
    assert all(x in summary for x in ("实时调用", "LLM ok", "125 ms", "1.23 s"))
    assert any(expected in w.value for w in ui.warning)
    if dropped:
        assert any("原文没有该数字" in t.value for t in ui.text)
    if final == "answered":
        ui.checkbox(key="bypass_cache").uncheck()
        ui.button(key="submit").click().run()
        assert calls == [True, False] and any("缓存命中" in c.value for c in ui.caption)


def test_workbench_sharing_examples_and_history(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from src.pipeline import qa_pipeline
    from src.schemas.retrieval import Matched, RetrievalResult
    from app import EXAMPLES

    backbones, sessions, calls = [], [], []
    def build(cfg):
        backbones.append(object())
        return backbones[-1]

    def session(shared):
        def answer(q, **kwargs):
            callback = kwargs.pop("on_retrieved")
            calls.append((q, kwargs))
            hit = RetrievalResult(result_id="def:P002:c0028", paper_id="P002",
                                  source_type="definition", content="retriever", score=1)
            callback([Matched(child=hit)], {"total": .123})
            return SimpleNamespace(answer="检索器 [def:P002:c0028]", status="answered",
                                   mode=kwargs["mode"], runtime=None, notice=None,
                                   retrieval_results=[], citations=[dict(evidence_id=hit.result_id,
                                   paper_id="P002", quote="retriever")])
        assert shared is backbones[0]
        sessions.append(SimpleNamespace(answer_question=answer, graph_status=graph_ready,
                                       last_answer_trace={"validation": {"ok": True}}))
        return sessions[-1]

    monkeypatch.setattr(qa_pipeline, "build_shared_backbone", build)
    monkeypatch.setattr(qa_pipeline, "build_session_pipeline", session)
    a, b = [AppTest.from_file(str(Path(__file__).parents[1]/"app.py")).run(timeout=20) for _ in range(2)]
    assert not a.exception and not b.exception
    assert len(backbones) == 1 and len(sessions) == 2
    for index, (_, paper, q) in enumerate(EXAMPLES):
        a.button(key=f"example_{index}").click().run()
        assert a.text_area[0].value == q and a.sidebar.selectbox[0].value == paper
    a.button(key="submit").click().run()
    assert not a.exception
    assert any("0.123" in caption.value for caption in a.caption)
    assert any("blue-background" in x.value for x in a.markdown)
    assert len(a.session_state.history) == 1 and not b.session_state.history
    a.text_area[0].input("第二个问题").run()
    a.button(key="submit").click().run()
    assert calls[-1][0] == "第二个问题" and "history" not in calls[-1][1]
    assert len(a.session_state.history) == 2
    a.button(key="clear_history").click().run()
    assert not a.session_state.history and not a.exception


def test_history_limit_and_context_fallback(tmp_path):
    from app import remember, page_preview, source_context
    state = {}
    result = SimpleNamespace(answer="答", citations=[], status="answered", runtime=None)
    for n in range(12):
        remember(state, str(n), {}, result, {})
    assert [r["question"] for r in state["history"]] == [str(i) for i in range(2, 12)]
    item = dict(paper_id="P001", pdf_pages=[1], quote="source text")
    assert page_preview(item, tmp_path) is None and source_context(item, tmp_path) is None
    raw = tmp_path / "data/raw"
    raw.mkdir(parents=True)
    (raw / "P001_clean.md").write_text("before source\ntext after", encoding="utf8")
    assert source_context(item, tmp_path) == ("before ", "source text", " after")
    assert source_context(dict(item, paper_id="../P001"), tmp_path) is None


def test_retrieved_callback_precedes_generation_and_validation(monkeypatch):
    from src.pipeline import qa_pipeline as qa
    from src.config.settings import Settings
    from src.schemas.chunk import Chunk
    from src.generation.llm_client import MockLLM

    cfg = Settings()
    cfg.neo4j.uri = "mock://offline"
    cfg.embedding.provider = "hash"
    cfg.retrieval.rerank.enabled = False
    cfg.retrieval.definition_channel.enabled = False
    chunk = Chunk(chunk_id="P001:c0001", paper_id="P001", content="Retrieval evidence.",
                  block_type="paragraph", metadata={"indexable": True})
    monkeypatch.setattr(qa, "_load_or_build_chunks", lambda settings: ([chunk], []))
    llm = MockLLM()
    pipe = qa.build_runtime(cfg, llm=llm)
    events = []
    validate = qa.validate_citations

    def retrieved(hits, timings):
        assert hits and "total" in timings
        events.append("retrieved")
        hits[0].child.content = "tampered"
        timings.clear()

    def generate(*args, **kwargs):
        events.append("generate")
        return '{"answer":"值为 9999 [vector:P001:c0001]。","evidence_ids":["vector:P001:c0001"],"status":"answered"}'

    def check(draft, evidence):
        events.append("validate")
        assert evidence[0].content == "Retrieval evidence."
        return validate(draft, evidence)

    monkeypatch.setattr(llm, "generate", generate)
    monkeypatch.setattr(qa, "validate_citations", check)
    answer = pipe.answer_question("retrieval", mode="vector", on_retrieved=retrieved, bypass_cache=True)
    assert events == ["retrieved", "generate", "validate"] and "total" in pipe.last_retrieve_timings
    assert "9999" not in answer.answer and answer.status == "insufficient_evidence"
    pipe.close()


@pytest.mark.parametrize("validation", [{}, {"ok": False}])
def test_unvalidated_answer_never_rendered_or_saved(monkeypatch, validation):
    from streamlit.testing.v1 import AppTest
    from src.pipeline import qa_pipeline
    from src.schemas.answer import AnswerResult

    draft = "DO_NOT_DISPLAY"
    def answer(question, **kwargs):
        return AnswerResult(question=question, answer=draft, status="answered")
    trace = {"validation": dict(validation, warnings=["已删除无证据支撑的句子: " + draft])}
    monkeypatch.setattr(qa_pipeline, "build_shared_backbone", lambda cfg: object())
    monkeypatch.setattr(qa_pipeline, "build_session_pipeline",
                        lambda _: SimpleNamespace(answer_question=answer, graph_status=graph_ready,
                                                  last_answer_trace=trace))
    ui = AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run(timeout=20)
    ui.button(key="submit").click().run()
    assert not ui.exception and ui.error
    assert not ui.session_state.history
    for group in (ui.markdown, ui.text, ui.caption, ui.warning, ui.error, ui.info):
        assert all(draft not in item.value for item in group)
