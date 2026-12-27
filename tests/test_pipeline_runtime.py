"""S21-D/E：Pipeline 装配顺序、KG 状态标识、失败与缓存语义。"""

from __future__ import annotations

import json

import pytest

from src.config.settings import load_config
from src.exceptions import LLMAuthError, LLMTimeoutError, LLMTruncatedError
from src.generation.llm_cache import LLMResponseCache
from src.generation.llm_channel import LLMChannel
from src.generation.llm_client import BaseLLM
from src.knowledge_graph.status import KGCapability
from src.pipeline.qa_pipeline import build_runtime
from src.schemas.answer import AnswerResult, AnswerStatus

QUESTION = "DPR 在 Natural Questions 上如何评测？"


class _EchoLLM(BaseLLM):
    """确定性替身：复述提示词里的 evidence id。"""

    name = "test-echo"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, messages, **kwargs):
        del kwargs
        self.calls += 1
        user = next((item["content"] for item in reversed(messages) if item.get("role") == "user"), "")
        ids = __import__("re").findall(r"^\[(.+?)\] paper=", user, flags=__import__("re").MULTILINE)
        if not ids:
            return json.dumps(
                {"answer": "根据当前检索证据，无法确定。", "evidence_ids": [], "status": "insufficient_evidence"},
                ensure_ascii=False,
            )
        return json.dumps(
            {"answer": "根据检索证据：" + " ".join(ids[:2]), "evidence_ids": ids[:2], "status": "answered"},
            ensure_ascii=False,
        )


class _FailingLLM(BaseLLM):
    name = "test-failing"

    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def generate(self, messages, **kwargs):
        del messages, kwargs
        raise self.exc


class _FabricatingLLM(BaseLLM):
    name = "test-fabricating"

    def generate(self, messages, **kwargs):
        del messages, kwargs
        return json.dumps(
            {"answer": "见 P999 第 12 页。", "evidence_ids": ["vector:P999:c0001", "C1"], "status": "answered"},
            ensure_ascii=False,
        )


def _runtime(tmp_path, llm=None, settings=None):
    active = settings or load_config()
    # 离线单测强制 mock 图谱，避免误连本机正式 Neo4j / Curated
    active.neo4j.uri = "mock://reviewed-corpus"
    active.neo4j.user = None
    active.neo4j.password = None
    active.embedding.provider = "hash"
    active.retrieval.rerank.enabled = False
    active.llm.max_retries = 0  # 测试里不等退避
    cache = LLMResponseCache(tmp_path / "llm_cache.json")
    return build_runtime(settings=active, llm=llm or _EchoLLM(), cache=cache)


# --- 正常装配 -----------------------------------------------------------


def test_vector_mode_returns_children_with_context(tmp_path):
    pipeline = _runtime(tmp_path)
    answer = pipeline.answer_question(QUESTION, mode="vector", top_k=5)
    assert answer.status == AnswerStatus.ANSWERED
    assert answer.runtime is not None
    assert answer.runtime.requested_mode == "vector"
    assert answer.runtime.channels == ["vector"]
    assert answer.runtime.llm_called is True
    assert answer.runtime.llm_status == "ok"
    assert len(answer.retrieval_results) == 5
    assert all(citation["chunk_id"].startswith("P0") for citation in answer.citations)


def test_hybrid_mode_runs_two_channels(tmp_path):
    pipeline = _runtime(tmp_path)
    answer = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    expected = ["vector", "bm25", "definition"] if pipeline.settings.retrieval.definition_channel.enabled else ["vector", "bm25"]
    assert answer.runtime.channels == expected
    assert answer.runtime.graph_results == 0


def test_hybrid_kg_with_empty_graph_is_marked_not_ready(tmp_path):
    """当前运行时图谱只有 Paper 节点、0 条关系：不能宣称用到了知识图谱。"""

    pipeline = _runtime(tmp_path)
    answer = pipeline.answer_question(QUESTION, mode="hybrid_kg", top_k=5)
    runtime = answer.runtime
    assert answer.status in {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT}
    expected = ["vector", "bm25", "graph", "definition"] if pipeline.settings.retrieval.definition_channel.enabled else ["vector", "bm25", "graph"]
    assert runtime.channels == expected  # 通道被执行
    assert runtime.graph_results == 0  # 但没拿到图谱证据
    assert runtime.kg_capability == KGCapability.EMPTY.value
    assert runtime.degraded is True
    assert "KG_EMPTY" in (answer.notice or "")


def test_parent_switch_does_not_change_children(tmp_path):
    on = _runtime(tmp_path / "on").answer_question(QUESTION, mode="hybrid", top_k=5)
    off_settings = load_config()
    off_settings.neo4j.uri = "mock://reviewed-corpus"
    off_settings.neo4j.user = None
    off_settings.neo4j.password = None
    off_settings.embedding.provider = "hash"
    off_settings.retrieval.rerank.enabled = False
    off_settings.retrieval.parent_context.enabled = False
    off_settings.llm.max_retries = 0
    off = build_runtime(
        settings=off_settings,
        llm=_EchoLLM(),
        cache=LLMResponseCache(tmp_path / "off.json"),
    ).answer_question(QUESTION, mode="hybrid", top_k=5)

    def _children(answer):
        return [(item["result_id"], item["content"]) for item in answer.retrieval_results]

    assert _children(on) == _children(off)
    assert [item["chunk_id"] for item in on.citations] == [item["chunk_id"] for item in off.citations]


def test_missing_parent_table_keeps_working(tmp_path):
    pipeline = _runtime(tmp_path)
    pipeline.parents = {}
    matched = pipeline._retrieve(QUESTION, "hybrid", 5)
    assert len(matched) == 5
    assert all(item.parent is None for item in matched)
    answer = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    assert answer.status in {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT}


# --- 缓存 ---------------------------------------------------------------


def test_second_identical_question_hits_cache_and_skips_model(tmp_path):
    llm = _EchoLLM()
    pipeline = _runtime(tmp_path, llm=llm)
    first = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    second = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    assert llm.calls == 1
    assert first.runtime.cache_hit is False and first.runtime.llm_called is True
    assert second.runtime.cache_hit is True and second.runtime.llm_called is False
    assert first.answer == second.answer
    assert first.citations == second.citations


def test_validator_downgrade_never_cached(tmp_path):
    pipeline = _runtime(tmp_path, llm=_FabricatingLLM())
    first = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    second = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    assert not second.runtime.cache_hit and second.runtime.llm_called
    assert len(pipeline.cache) == 0
    assert pipeline.last_answer_trace["draft_status"] == AnswerStatus.ANSWERED
    for answer in (first, second):
        assert answer.citations == []
        assert answer.status == AnswerStatus.INSUFFICIENT
        assert "P999" not in answer.answer


def test_dropped_sentence_does_not_replace_good_cache(tmp_path, monkeypatch):
    pipeline = _runtime(tmp_path)
    first = pipeline.answer_question(QUESTION)
    raw = json.dumps(dict(answer="共 987654321 个数据集。", evidence_ids=first.evidence_ids, status="answered"))
    monkeypatch.setattr(pipeline.llm, "generate", lambda *a, **kw: raw)
    result = pipeline.answer_question(QUESTION, bypass_cache=True)
    assert result.status == AnswerStatus.INSUFFICIENT
    assert pipeline.last_answer_trace["validation"]["dropped_sentences"] == 1
    assert pipeline.last_answer_trace["validation"]["warnings"]
    cached = pipeline.answer_question(QUESTION)
    assert cached.runtime.cache_hit and cached.answer == first.answer


def test_cache_hit_still_runs_citation_validation(tmp_path, monkeypatch):
    pipeline = _runtime(tmp_path)
    bad = _FabricatingLLM().generate([])
    monkeypatch.setattr(pipeline.cache, "get", lambda key: bad)
    answer = pipeline.answer_question(QUESTION)
    assert answer.runtime.cache_hit and not answer.runtime.llm_called
    assert answer.status == AnswerStatus.INSUFFICIENT and not answer.citations


def test_bypass_refreshes_even_after_truncation_retry(tmp_path, monkeypatch):
    pipeline = _runtime(tmp_path)
    first = pipeline.answer_question(QUESTION)
    assert first.evidence_ids
    responses = iter([LLMTruncatedError("empty", empty=True),
                      json.dumps(dict(answer="刷新后", evidence_ids=first.evidence_ids, status="answered"))])

    def generate(messages, **kwargs):
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(pipeline.llm, "generate", generate)
    with monkeypatch.context() as patch:
        patch.setattr(pipeline.cache, "get", lambda key: pytest.fail("强制重跑不能读缓存"))
        fresh = pipeline.answer_question(QUESTION, bypass_cache=True)
    assert fresh.runtime.llm_attempts == 2 and not fresh.runtime.cache_hit
    assert fresh.answer == "刷新后"
    cached = pipeline.answer_question(QUESTION)
    assert cached.runtime.cache_hit and cached.answer == fresh.answer


def test_pipeline_thinking_separates_calls(tmp_path, monkeypatch):
    settings = load_config()
    settings.llm.thinking = "enabled"
    pipeline = _runtime(tmp_path, settings=settings)
    seen = []
    original = pipeline.llm.generate

    def generate(messages, **kwargs):
        seen.append(kwargs.get("thinking"))
        return original(messages, **kwargs)

    monkeypatch.setattr(pipeline.llm, "generate", generate)
    pipeline.answer_question(QUESTION)
    pipeline.llm_channel.thinking = "disabled"
    pipeline.answer_question(QUESTION)
    assert pipeline.answer_question(QUESTION).runtime.cache_hit
    assert seen == ["enabled", "disabled"]


def test_question_change_misses_cache(tmp_path):
    llm = _EchoLLM()
    pipeline = _runtime(tmp_path, llm=llm)
    pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    pipeline.answer_question("HippoRAG 使用了什么检索方法？", mode="hybrid", top_k=5)
    assert llm.calls == 2


def test_mode_change_can_miss_cache_when_evidence_differs(tmp_path):
    llm = _EchoLLM()
    pipeline = _runtime(tmp_path, llm=llm)
    vector = pipeline.answer_question(QUESTION, mode="vector", top_k=5)
    hybrid = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    assert hybrid.runtime.cache_hit is False  # 证据集合不同 → 提示词不同 → 不许复用
    assert vector.runtime.cache_hit is False
    assert llm.calls == 2


# --- 失败与降级 ---------------------------------------------------------


def test_llm_failure_returns_structured_error_not_fake_answer(tmp_path):
    pipeline = _runtime(tmp_path, llm=_FailingLLM(LLMTimeoutError("超时")))
    answer = pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    assert answer.status == AnswerStatus.ERROR
    assert answer.citations == [] and answer.evidence_ids == []
    assert "生成失败" in answer.answer
    assert answer.runtime.llm_status == "timeout"
    assert answer.runtime.llm_called is True
    assert answer.runtime.degraded is True
    assert answer.runtime.failure_reason
    assert len(answer.retrieval_results) == 5  # 证据仍然交出，便于排查


def test_auth_failure_is_not_retried(tmp_path):
    llm = _FailingLLM(LLMAuthError("认证失败"))
    pipeline = _runtime(tmp_path, llm=llm)
    pipeline.llm_channel = LLMChannel(llm, model_name="m", max_retries=2, sleep=lambda _s: None)
    answer = pipeline.answer_question(QUESTION, mode="vector", top_k=3)
    assert answer.status == AnswerStatus.ERROR
    assert answer.runtime.llm_attempts == 1


def test_failed_call_is_never_cached(tmp_path):
    llm = _FailingLLM(LLMTimeoutError("超时"))
    pipeline = _runtime(tmp_path, llm=llm)
    pipeline.answer_question(QUESTION, mode="hybrid", top_k=5)
    cache = pipeline.cache
    assert len(cache) == 0


def test_insufficient_evidence_is_reported_as_such(tmp_path):
    class _EmptyLLM(BaseLLM):
        name = "empty"

        def generate(self, messages, **kwargs):
            del messages, kwargs
            return json.dumps(
                {"answer": "根据当前检索证据，无法确定。", "evidence_ids": [], "status": "insufficient_evidence"},
                ensure_ascii=False,
            )

    pipeline = _runtime(tmp_path, llm=_EmptyLLM())
    answer = pipeline.answer_question("完全无关的问题：如何做红烧肉？", mode="vector", top_k=3)
    assert answer.status == AnswerStatus.INSUFFICIENT
    assert answer.citations == []
    assert len(pipeline.cache) == 0
    assert pipeline.last_answer_trace["draft_status"] == AnswerStatus.INSUFFICIENT


# --- 序列化兼容 ---------------------------------------------------------


def test_answer_result_round_trips_with_runtime(tmp_path):
    answer = _runtime(tmp_path).answer_question(QUESTION, mode="hybrid", top_k=3)
    payload = answer.model_dump(mode="json")
    assert payload["runtime"]["requested_mode"] == "hybrid"
    assert set(payload["runtime"]) == {
        "requested_mode",
        "channels",
        "graph_results",
        "kg_capability",
        "llm_called",
        "llm_status",
        "llm_attempts",
        "llm_latency_ms",
        "cache_hit",
        "degraded",
        "failure_reason",
    }
    assert AnswerResult.model_validate(payload) == answer


def test_old_answer_payload_without_runtime_still_parses():
    legacy = {
        "question": "问",
        "answer": "答",
        "citations": [],
        "evidence_ids": [],
        "retrieval_results": [],
        "status": "answered",
        "mode": "hybrid",
        "notice": None,
    }
    parsed = AnswerResult.model_validate(legacy)
    assert parsed.runtime is None


def test_shared_backbone_isolates_sessions_and_fallback(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from src.pipeline.qa_pipeline import build_shared_backbone, build_session_pipeline
    from src.retrieval.reranker import FallbackReranker, TransientRerankError
    from src.schemas.chunk import Chunk
    from unittest.mock import Mock

    chunks = [Chunk(chunk_id=pid + ":c0001", paper_id=pid, content="A passage on information retrieval. " * 4,
                    block_type="paragraph", metadata={"indexable": True}) for pid in ("P001", "P002")]
    monkeypatch.setattr("src.pipeline.qa_pipeline._load_or_build_chunks", lambda settings: (chunks, []))
    settings = load_config()
    settings.neo4j.uri = "mock://sessions"
    settings.embedding.provider = "hash"
    settings.retrieval.definition_channel.enabled = False
    settings.retrieval.rerank.enabled = True

    def score(q, texts):
        if "offline" in q:
            raise TransientRerankError("网络中断")
        return [0.9] * len(texts)

    primary, local = Mock(), Mock()
    primary.score.side_effect = score
    local.score.side_effect = lambda q, texts: [0.2] * len(texts)
    rr = FallbackReranker(primary, lambda: local)
    shared = build_shared_backbone(settings, reranker=rr)
    a, b = [build_session_pipeline(shared, llm=_EchoLLM()) for _ in range(2)]
    assert a.vector_searcher.store is b.vector_searcher.store
    assert a.bm25_searcher is b.bm25_searcher
    assert a.settings is not b.settings and a.graph_client is not b.graph_client
    assert a.llm_channel is not b.llm_channel and a.cache is not b.cache
    with ThreadPoolExecutor(2) as pool:
        x = pool.submit(a.answer_question, "offline retrieval", "vector", 1, "P001")
        y = pool.submit(b.answer_question, "online retrieval", "hybrid", 1, "P002")
    assert x.result().runtime.degraded and "本地" in x.result().runtime.failure_reason
    assert a.last_answer_trace["rerank_degradation"] == a.last_rerank_degradation
    assert not y.result().runtime.degraded and not b.last_rerank_degradation
    assert a.last_answer_trace["retrieval_params"]["paper_id"] == "P001"
    assert b.last_answer_trace["retrieval_params"]["paper_id"] == "P002"
    assert a.last_retrieve_timings is not b.last_retrieve_timings
    assert a.vector_searcher.last_timings is not b.vector_searcher.last_timings
    assert a.last_quota_decision is not b.last_quota_decision
    a.answer_question("recovered", "vector", 1, "P001")
    assert not a.last_rerank_degradation
    a.close()
    assert b.graph_client.connected
    b.close()
