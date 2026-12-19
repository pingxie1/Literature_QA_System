"""K1-J: 实验性回答入口、提示词/缓存隔离、引用方向元数据与批处理任务校验。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from src.config.settings import load_config
from src.generation.llm_cache import LLMResponseCache, cache_key, prompt_digest
from src.generation.llm_client import BaseLLM
from src.generation.prompt_builder import PROMPT_VERSION, PROMPT_VERSION_STRUCTURED_GRAPH
from src.pipeline.qa_pipeline import (
    QAPipeline,
    STRATEGY_PLANS,
    build_runtime,
    resolve_prompt_style,
    resolve_strategy_plan,
)
from src.retrieval.entity_matcher import EntityMatcher
from src.schemas.chunk import Chunk
from src.schemas.retrieval import Matched, RetrievalResult, SourceType

QUESTION = "这篇论文引用了哪些工作？"


class _CaptureLLM(BaseLLM):
    name = "test-capture"

    def __init__(self, answer_text: str | None = None) -> None:
        self.calls = 0
        self.messages: list[list[dict]] = []
        self.answer_text = answer_text

    def generate(self, messages, **kwargs):
        del kwargs
        self.calls += 1
        self.messages.append(messages)
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        import re

        ids = re.findall(r"^\[(.+?)\] paper=", user, flags=re.MULTILINE)
        if self.answer_text is not None:
            return self.answer_text
        if not ids:
            return json.dumps(
                {
                    "answer": "根据当前检索证据，无法确定。",
                    "evidence_ids": [],
                    "status": "insufficient_evidence",
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "answer": "根据检索证据：" + " ".join(ids[:2]),
                "evidence_ids": ids[:2],
                "status": "answered",
            },
            ensure_ascii=False,
        )


def _settings():
    settings = load_config()
    settings.neo4j.uri = "mock://reviewed-corpus"
    settings.neo4j.user = None
    settings.neo4j.password = None
    settings.embedding.provider = "hash"
    settings.retrieval.rerank.enabled = False
    settings.llm.max_retries = 0
    return settings


def _runtime(tmp_path, llm=None, cache=None):
    return build_runtime(
        settings=_settings(),
        llm=llm or _CaptureLLM(),
        cache=cache or LLMResponseCache(tmp_path / "llm.json"),
    )


def _graph(rid="graph:P002_R025", relation_id="P002_R025") -> RetrievalResult:
    return RetrievalResult(
        result_id=rid,
        source_type=SourceType.GRAPH,
        content="RAG Paper -[CITES]-> DPR Paper. 证据：$[10]$",
        score=0.9,
        paper_id="P002",
        chunk_id=None,
        entity_ids=["P002_PAPER", "P002_CITED010"],
        evidence="$[10]$",
        metadata={
            "relation_id": relation_id,
            "relation_type": "CITES",
            "source_id": "P002_PAPER",
            "target_id": "P002_CITED010",
            "source_name": "RAG Paper",
            "target_name": "DPR Paper",
            "section": "1 Introduction",
            "page": None,
            "review_key": "rk:P002_R025",
        },
    )


def _text(rid="vector:P002:c0001") -> RetrievalResult:
    return RetrievalResult(
        result_id=rid,
        source_type=SourceType.VECTOR,
        content="RAG uses DPR and BART.",
        score=0.8,
        paper_id="P002",
        chunk_id="P002:c0001",
        evidence="RAG uses DPR and BART.",
        metadata={"section": "2 Methods", "page": 2},
    )


def test_strategy_plan_mapping_and_validation():
    assert resolve_strategy_plan("A") == {
        "strategy": "A",
        **STRATEGY_PLANS["A"],
    }
    assert resolve_strategy_plan("s3")["entity_strategy"] == "S3"
    assert resolve_strategy_plan("S3")["graph_min_slots"] == 3
    assert resolve_strategy_plan("S3")["require_citation_intent"] is True
    assert resolve_strategy_plan("S")["graph_min_slots"] == 0
    with pytest.raises(ValueError):
        resolve_strategy_plan("Q3")
    style, version, structured = resolve_prompt_style("structured_graph")
    assert style == "structured_graph" and structured is True
    assert version == PROMPT_VERSION_STRUCTURED_GRAPH
    with pytest.raises(ValueError):
        resolve_prompt_style("unknown")


def test_experimental_entry_passes_requested_strategy_to_retrieve(tmp_path, monkeypatch):
    pipeline = _runtime(tmp_path)
    calls = []

    def fake_retrieve(question, mode, top_k=5, paper_id=None, rerank=None, **kwargs):
        calls.append(
            {"mode": mode, "top_k": top_k, "paper_id": paper_id, "rerank": rerank, **kwargs}
        )
        return [Matched(child=_text())]

    monkeypatch.setattr(pipeline, "retrieve", fake_retrieve)
    payload = pipeline.answer_question_experimental(
        "RAG 使用什么检索器和生成器？",
        strategy="S3",
        top_k=5,
        paper_id="P002",
        prompt_style="structured_graph",
        graph_candidate_k=30,
        record_stages=True,
    )
    call = calls[-1]
    assert call["mode"] == "hybrid_kg"
    assert call["entity_strategy"] == "S3"
    assert call["require_citation_intent"] is True
    assert call["graph_min_slots"] == 3
    assert call["graph_candidate_k"] == 30
    assert call["record_stages"] is True
    trace = payload["trace"]
    assert trace["strategy"] == "S3"
    assert trace["mode"] == "hybrid_kg"
    assert trace["retrieval_params"]["entity_strategy"] == "S3"
    assert trace["retrieval_params"]["require_citation_intent"] is True
    assert trace["retrieval_params"]["graph_min_slots"] == 3
    assert trace["prompt_style"] == "structured_graph"
    assert trace["prompt_version"] == PROMPT_VERSION_STRUCTURED_GRAPH
    assert trace["result_ids"] == ["vector:P002:c0001"]
    assert trace["effective_evidence"][0]["result_id"] == "vector:P002:c0001"
    assert trace["prompt_digest"]
    assert trace["status"] == "answered"
    assert trace["cache_hit"] is False
    assert payload["answer"]["mode"] == "hybrid_kg"


def test_structured_graph_prompt_and_citation_direction_trace(tmp_path, monkeypatch):
    llm = _CaptureLLM()
    pipeline = _runtime(tmp_path, llm=llm)
    monkeypatch.setattr(
        pipeline, "retrieve", lambda *a, **k: [Matched(child=_graph()), Matched(child=_text())]
    )
    payload = pipeline.answer_question_experimental(
        QUESTION,
        strategy="S3",
        top_k=5,
        paper_id="P002",
        prompt_style="structured_graph",
    )
    prompt_body = llm.messages[-1][1]["content"]
    assert prompt_body.count("[graph:P002_R025]") == 1
    assert "来源论文：RAG Paper" in prompt_body
    assert "目标论文：DPR Paper" in prompt_body
    assert "关系：CITES（来源论文引用目标论文）" in prompt_body
    assert "review_key" not in prompt_body and "relation:P002_R025" not in prompt_body
    trace = payload["trace"]
    assert trace["prompt_version"] == PROMPT_VERSION_STRUCTURED_GRAPH
    assert trace["graph_results"] == 1
    assert trace["graph_relations"][0]["relation_id"] == "P002_R025"
    assert trace["graph_relations"][0]["source_id"] == "P002_PAPER"
    assert trace["graph_relations"][0]["target_id"] == "P002_CITED010"
    assert trace["graph_relations"][0]["relation_type"] == "CITES"
    # 引用校验输出包含图谱方向元数据
    graph_citations = [
        c for c in trace["citations"] if c.get("source_type") == "graph"
    ]
    assert graph_citations
    assert graph_citations[0]["direction"] == "source_to_target"
    assert graph_citations[0]["direction_verified"] is True
    assert graph_citations[0]["source_id"] == "P002_PAPER"
    assert graph_citations[0]["target_id"] == "P002_CITED010"


def test_legacy_and_structured_cache_are_isolated(tmp_path, monkeypatch):
    llm = _CaptureLLM()
    pipeline = _runtime(tmp_path, llm=llm)
    monkeypatch.setattr(pipeline, "retrieve", lambda *a, **k: [Matched(child=_text())])
    legacy_1 = pipeline.answer_question_experimental(
        QUESTION, strategy="S3", paper_id="P002", prompt_style="legacy"
    )
    legacy_2 = pipeline.answer_question_experimental(
        QUESTION, strategy="S3", paper_id="P002", prompt_style="legacy"
    )
    structured = pipeline.answer_question_experimental(
        QUESTION, strategy="S3", paper_id="P002", prompt_style="structured_graph"
    )
    assert legacy_1["trace"]["prompt_version"] == PROMPT_VERSION
    assert legacy_2["trace"]["cache_hit"] is True
    assert legacy_2["trace"]["llm_called"] is False
    assert structured["trace"]["cache_hit"] is False
    assert structured["trace"]["prompt_version"] == PROMPT_VERSION_STRUCTURED_GRAPH
    assert llm.calls == 2


def test_strategy_cache_isolated_even_with_identical_evidence(tmp_path, monkeypatch):
    llm = _CaptureLLM()
    pipeline = _runtime(tmp_path, llm=llm)
    monkeypatch.setattr(pipeline, "retrieve", lambda *a, **k: [Matched(child=_text())])
    first = pipeline.answer_question_experimental(
        QUESTION, strategy="A", paper_id="P002", prompt_style="legacy"
    )
    second = pipeline.answer_question_experimental(
        QUESTION, strategy="B", paper_id="P002", prompt_style="legacy"
    )
    assert first["trace"]["cache_hit"] is False
    assert second["trace"]["cache_hit"] is False
    assert llm.calls == 2


def test_cache_key_optional_isolation_preserves_default():
    base = dict(
        model_name="m",
        endpoint="http://x",
        temperature=0.0,
        max_tokens=100,
        prompt_version=PROMPT_VERSION,
        messages=[{"role": "user", "content": "q"}],
    )
    assert cache_key(**base) == cache_key(**base)
    assert cache_key(**base, strategy="A", prompt_style="legacy") != cache_key(
        **base, strategy="B", prompt_style="legacy"
    )
    assert cache_key(**base, strategy="S3", prompt_style="legacy") != cache_key(
        **base, strategy="S3", prompt_style="structured_graph"
    )


def test_default_answer_path_remains_compatible(tmp_path):
    llm = _CaptureLLM()
    pipeline = _runtime(tmp_path, llm=llm)
    answer = pipeline.answer_question("DPR 用了什么数据集？", mode="hybrid", top_k=3)
    assert answer.status in {"answered", "insufficient_evidence"}
    assert answer.runtime.requested_mode == "hybrid"
    assert pipeline.last_answer_trace is not None
    assert pipeline.last_answer_trace["strategy"] is None
    assert pipeline.last_answer_trace["prompt_style"] == "legacy"


def test_batch_script_validate_only_counts_calls(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_j_answer_batch.py"
    tasks = tmp_path / "tasks.json"
    tasks.write_text(
        json.dumps(
            {
                "tasks": [
                    {
                        "task_id": "q1_A_legacy",
                        "question": "Q1?",
                        "paper_id": "P002",
                        "strategy": "A",
                        "prompt_style": "legacy",
                    },
                    {
                        "task_id": "q1_S3_structured_graph",
                        "question": "Q1?",
                        "paper_id": "P002",
                        "strategy": "S3",
                        "prompt_style": "structured_graph",
                        "graph_candidate_k": 30,
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_j_answer_batch_test", script)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.path.insert(0, str(script.parent))
    spec.loader.exec_module(mod)
    loaded = mod.load_j_tasks(tasks)
    assert len(loaded) == 2
    assert loaded[1]["strategy"] == "S3"
    assert loaded[1]["graph_min_slots"] == 3
    assert loaded[1]["prompt_version"] == PROMPT_VERSION_STRUCTURED_GRAPH
    assert loaded[1]["graph_candidate_k"] == 30
    assert loaded[1]["prompt_style"] == "structured_graph"
