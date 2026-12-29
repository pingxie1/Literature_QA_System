"""S23 优化：引用落地、上下文瘦身、向量后端显式化与索引文本去重。"""

from __future__ import annotations

import json

import pytest

from src.config.settings import EmbeddingConfig, load_config
from src.embedding.bge_m3 import BGEM3Embedding
from src.embedding.factory import build_embedder
from src.embedding.hash_model import DeterministicHashEmbedding
from src.embedding.vector_store import InMemoryVectorStore, build_index_manifest
from src.exceptions import ConfigError, DependencyError
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.prompt_builder import build_prompt
from src.generation.llm_client import MockLLM
import src.pipeline.qa_pipeline as qa_pipeline_module
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.index_text import render_index_text
from src.retrieval.parent import expand_to_parents
from src.retrieval.reranker import BaseReranker, BgeReranker, render_rerank_text, rerank_results
from src.schemas.answer import AnswerStatus
from src.schemas.chunk import Chunk
from src.schemas.retrieval import RetrievalResult, SourceType


def _child(chunk_id: str, content: str, *, parent_id: str | None = None) -> RetrievalResult:
    metadata = {"page": 3, "section": "3 Experiments"}
    if parent_id:
        metadata["parent_id"] = parent_id
    return RetrievalResult(
        result_id=f"vector:{chunk_id}",
        source_type="vector",
        content=content,
        score=0.9,
        paper_id=chunk_id.split(":")[0],
        chunk_id=chunk_id,
        evidence=content,
        metadata=metadata,
    )


def _draft(answer: str, ids: list[str]):
    return parse_answer(
        json.dumps({"answer": answer, "evidence_ids": ids, "status": "answered"}, ensure_ascii=False),
        question="问",
        mode="hybrid",
    )


def test_unsupported_number_drops_only_that_sentence():
    evidence = _child("P001:c0001", "检索器在 NQ 上达到 44.5% 准确率，指标为 Exact Match。")
    draft = _draft(
        "检索器达到 44.5% 的准确率。它在额外数据上达到 11.8%。",
        ["vector:P001:c0001"],
    )
    checked = validate_citations(draft, [evidence])
    grounded = checked.details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "44.5%" in grounded["answer"]
    assert "11.8%" not in grounded["answer"]
    assert grounded["citations"][0]["chunk_id"] == "P001:c0001"
    assert any("11.8%" in warning for warning in checked.warnings)


def test_all_sentences_unsupported_becomes_insufficient():
    evidence = _child("P001:c0001", "检索器在 NQ 上达到 44.5% 准确率。")
    draft = _draft("它在额外数据上达到 11.8%。", ["vector:P001:c0001"])
    grounded = validate_citations(draft, [evidence]).details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT
    assert grounded["citations"] == []
    assert grounded["evidence_ids"] == []
    assert "11.8%" not in grounded["answer"]


def test_unsupported_metric_name_is_dropped():
    evidence = _child("P001:c0001", "实验使用 Exact Match 作为评价指标。")
    draft = _draft("实验使用 B-1 作为评价指标。", ["vector:P001:c0001"])
    grounded = validate_citations(draft, [evidence]).details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT


def test_number_must_match_as_whole_token():
    evidence = _child("P001:c0001", "检索候选数量为 10。")
    draft = _draft("检索候选数量为 1。", ["vector:P001:c0001"])
    grounded = validate_citations(draft, [evidence]).details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT


def test_bare_chunk_id_is_accepted_when_unique():
    evidence = _child("P001:c0001", "DPR 在 Natural Questions 上评测。")
    draft = _draft("见 [P001:c0001]。", ["P001:c0001"])
    grounded = validate_citations(draft, [evidence]).details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert grounded["evidence_ids"] == ["vector:P001:c0001"]
    assert grounded["citations"][0]["chunk_id"] == "P001:c0001"


def test_parent_body_never_enters_prompt_and_cannot_ground_numbers():
    child = _child("P001:c0001", "检索器达到 44.5% 的准确率。", parent_id="P001:p0001")
    parent = Chunk(
        chunk_id="P001:p0001",
        paper_id="P001",
        content="邻块正文：额外数据上达到 11.8% 的准确率。",
        section="3 Experiments",
        page=None,
        block_type="paragraph",
        metadata={
            "level": "parent",
            "child_ids": ["P001:c0001"],
            "section_path": ["3 Experiments", "3.1 Setup"],
        },
    )
    matched = expand_to_parents([child], [parent])
    prompt = build_prompt("问", matched)[1]["content"]
    assert "3 Experiments > 3.1 Setup" in prompt
    assert "额外数据上达到 11.8%" not in prompt
    assert "11.8%" not in prompt

    draft = _draft("额外数据上达到 11.8% 的准确率。", ["vector:P001:c0001"])
    grounded = validate_citations(draft, matched).details["answer"]
    assert grounded["status"] == AnswerStatus.INSUFFICIENT


def test_index_text_excludes_paper_title_but_keeps_section():
    chunk = Chunk(
        chunk_id="P001:c0001",
        paper_id="P001",
        content="正文内容。",
        section="3.1 Setup",
        page=None,
        block_type="paragraph",
        metadata={
            "paper_title": "RAG",
            "section_path": ["RAG", "3 Experiments", "RAG", "3.1 Setup"],
        },
    )
    text = render_index_text(chunk)
    assert text.splitlines()[0] == "3 Experiments > 3.1 Setup"
    assert "RAG" not in text
    assert chunk.content == "正文内容。"


def test_embedding_provider_is_explicit():
    embedder = build_embedder(EmbeddingConfig(provider="hash", hash_dimension=8))
    assert isinstance(embedder, DeterministicHashEmbedding)

    with pytest.raises(DependencyError, match="model_path"):
        build_embedder(EmbeddingConfig(provider="local", model_path=None))

    with pytest.raises(ConfigError):
        build_embedder(EmbeddingConfig(provider="bogus"))


def test_invalid_provider_fails_config_load(tmp_path, monkeypatch):
    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    path = tmp_path / "config.yaml"
    path.write_text("embedding:\n  provider: bogus\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="embedding.provider"):
        load_config(config_path=path, env_path=tmp_path / "missing.env")


def test_min_indexable_chars_is_part_of_chunk_config():
    assert load_config().chunking.min_indexable_chars == 180


def test_cjk_adjacent_number_is_checked_and_bare_id_is_stripped():
    evidence = _child("P001:c0001", "检索器在 NQ 上达到 44.5% 准确率。")
    # 中文紧贴数字时也必须抽到 11.8%，不能被 \w 的词边界吞掉。
    draft = _draft("达到11.8%。见P001:c0001。", ["P001:c0001"])
    grounded = validate_citations(draft, [evidence]).details["answer"]
    assert grounded["status"] == AnswerStatus.ANSWERED
    assert "11.8%" not in grounded["answer"]
    assert "见P001:c0001" in grounded["answer"]


def test_rerank_text_uses_same_context_as_index_text_and_drops_title():
    chunk = Chunk(
        chunk_id="P001:c0001",
        paper_id="P001",
        content="正文内容。",
        section="3.1 Setup",
        page=2,
        block_type="table",
        metadata={
            "paper_title": "RAG",
            "section_path": ["RAG", "3 Experiments", "RAG", "3.1 Setup"],
            "caption_text": "Table 1: Results",
        },
    )
    item = RetrievalResult(
        result_id="vector:P001:c0001",
        source_type="vector",
        content=chunk.content,
        score=0.5,
        paper_id="P001",
        chunk_id="P001:c0001",
        evidence=chunk.content,
        metadata={
            "paper_title": "RAG",
            "section_path": ["RAG", "3 Experiments", "RAG", "3.1 Setup"],
            "caption_text": "Table 1: Results",
            "block_type": "table",
        },
    )
    rendered = render_rerank_text(item)
    assert rendered == render_index_text(chunk)
    assert rendered.splitlines()[0] == "3 Experiments > 3.1 Setup"
    assert "RAG" not in rendered
    assert "Caption: Table 1: Results" in rendered


def test_rerank_reorders_only_chunks_and_keeps_graph_position():
    class _Reranker(BaseReranker):
        def score(self, query, texts):
            del query, texts
            return [0.2, 0.9]

    first = _child("P001:c0001", "第一块。")
    second = _child("P001:c0002", "第二块。")
    first.metadata["rrf_score"] = 0.01
    second.metadata["rrf_score"] = 0.02
    graph = RetrievalResult(
        result_id="graph:rel1",
        source_type=SourceType.GRAPH,
        content="关系证据",
        score=0.01,
        paper_id="P001",
        evidence="关系证据",
        metadata={"rrf_score": 0.01},
    )
    ranked = rerank_results("问", [first, graph, second], _Reranker())
    assert [item.chunk_id or item.result_id for item in ranked] == [
        "P001:c0002",
        "graph:rel1",
        "P001:c0001",
    ]
    assert ranked[0].metadata["rerank_score"] == 0.9
    assert ranked[0].metadata["rrf_score"] == 0.02
    assert "rerank_score" not in graph.metadata


def test_bge_reranker_accepts_scalar_and_single_item_list():
    class _Model:
        def __init__(self, value):
            self.value = value

        def compute_score(self, pairs, **kwargs):
            assert kwargs["normalize"] is True
            return self.value

    reranker = BgeReranker("unused")
    reranker._model = _Model(0.25)
    assert reranker.score("问", ["文本"]) == [0.25]
    reranker._model = _Model([0.75])
    assert reranker.score("问", ["文本"]) == [0.75]
    assert BgeReranker(None).score("问", []) == []


def test_bge_m3_adapter_is_local_dense_only_and_normalized():
    embedder = BGEM3Embedding(None)
    with pytest.raises(DependencyError, match="model_path"):
        embedder.load_model()

    class _Model:
        def __init__(self):
            self.calls = []

        def encode(self, texts, **kwargs):
            self.calls.append((texts, kwargs))
            return {"dense_vecs": [[3.0] + [0.0] * 1023]}

    model = _Model()
    embedder = BGEM3Embedding("unused", batch_size=4, max_length=1024)
    embedder._model = model
    vectors = embedder.encode(["查询"])
    assert len(vectors[0]) == 1024
    assert vectors[0][0] == pytest.approx(1.0)
    texts, kwargs = model.calls[0]
    assert texts == ["查询"]
    assert kwargs == {
        "batch_size": 4,
        "max_length": 1024,
        "return_dense": True,
        "return_sparse": False,
        "return_colbert_vecs": False,
    }


def _tiny_chunk() -> Chunk:
    return Chunk(
        chunk_id="T001:c0001",
        paper_id="T001",
        content="这是一段足够长的测试正文，用于检索与重排。",
        section="1 Intro",
        page=1,
        block_type="paragraph",
        metadata={
            "paper_title": "Test Paper",
            "section_path": ["Test Paper", "1 Intro"],
            "indexable": True,
        },
    )


def test_runtime_reuses_persisted_vector_index_with_matching_manifest(tmp_path, monkeypatch):
    settings = load_config()
    # 模拟正式 local 后端，但用哈希向量落盘；编码器替换成「一旦调用就报错」，以证明走的是持久化索引。
    settings.embedding.provider = "local"
    settings.embedding.model_path = "unused-local-model"
    settings.embedding.hash_dimension = 8
    settings.retrieval.rerank.enabled = False
    settings.retrieval.definition_channel.enabled = False
    settings.llm.max_retries = 0
    chunk = _tiny_chunk()
    text = render_index_text(chunk)
    store = InMemoryVectorStore(tmp_path / "vector_index.json")
    store.manifest = build_index_manifest(settings.embedding.model_dump(), [chunk], [text])
    store.add_documents([chunk], DeterministicHashEmbedding(8).encode([text]))

    class _NoEncode(DeterministicHashEmbedding):
        def encode(self, texts):
            raise AssertionError("匹配 manifest 的持久化索引不应重新编码")

    monkeypatch.setattr(qa_pipeline_module, "VECTOR_DB_DIR", tmp_path)
    monkeypatch.setattr(qa_pipeline_module, "_load_or_build_chunks", lambda _settings: ([chunk], []))
    monkeypatch.setattr(qa_pipeline_module, "build_embedder", lambda _config: _NoEncode(8))
    runtime = build_runtime(settings=settings, llm=MockLLM())
    assert len(runtime.vector_searcher.store) == 1


def test_rerank_candidate_pool_and_paper_filter_are_passed_to_channels(tmp_path, monkeypatch):
    settings = load_config()
    settings.embedding.provider = "hash"
    settings.embedding.hash_dimension = 8
    settings.llm.max_retries = 0
    settings.retrieval.rerank.enabled = True
    settings.retrieval.rerank.candidate_k = 7
    settings.retrieval.definition_channel.enabled = False
    chunk = _tiny_chunk()
    calls = {}

    def vector_stub(question, top_k, *, searcher, paper_id=None):
        del question, searcher
        calls["vector"] = (top_k, paper_id)
        result = _child("P002:c0001", "第一块。")
        result.paper_id = "P002"
        return [result]

    def bm25_stub(question, top_k, *, searcher, paper_id=None):
        del question, searcher
        calls["bm25"] = (top_k, paper_id)
        result = _child("P002:c0002", "第二块。")
        result.paper_id = "P002"
        return [result]

    class _Reranker(BaseReranker):
        def score(self, query, texts):
            del query, texts
            return [0.1, 0.9]

    monkeypatch.setattr(qa_pipeline_module, "VECTOR_DB_DIR", tmp_path)
    monkeypatch.setattr(qa_pipeline_module, "_load_or_build_chunks", lambda _settings: ([chunk], []))
    monkeypatch.setattr(qa_pipeline_module, "vector_search", vector_stub)
    monkeypatch.setattr(qa_pipeline_module, "bm25_search", bm25_stub)
    runtime = build_runtime(settings=settings, llm=MockLLM(), reranker=_Reranker())
    matched = runtime._retrieve("问", "hybrid", 5, paper_id="P002")
    assert calls == {"vector": (7, "P002"), "bm25": (7, "P002")}
    assert [item.chunk_id for item in matched] == ["P002:c0002", "P002:c0001"]
    assert matched[0].child.metadata["rerank_score"] == 0.9
