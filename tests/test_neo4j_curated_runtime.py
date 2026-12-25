"""Curated Neo4j 运行时适配离线测试（默认 fake/mock）。"""

from __future__ import annotations

from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.status import KGCapability, kg_capability
from src.retrieval.graph_search import graph_search
from src.schemas.entity import Entity
from src.schemas.relation import Relation
from src.schemas.retrieval import SourceType
from src.fusion.deduplicator import deduplicate_results


def _client(dataset_id="curated_v1"):
    client = Neo4jClient(uri="mock://runtime", dataset_id=dataset_id)
    client.connect()
    return client


def _seed(client: Neo4jClient):
    a = Entity(entity_id="P002_PAPER", entity_type="Paper", canonical_name="RAG Paper", aliases=["RAG"])
    b = Entity(entity_id="P002_CITED010", entity_type="Paper", canonical_name="SearchQA", aliases=[])
    client.merge_entity(a, props={"dataset_id": client.dataset_id, "entity_type": "Paper"})
    client.merge_entity(b, props={"dataset_id": client.dataset_id, "entity_type": "Paper"})
    client.merge_relation(
        Relation(
            relation_id="P002_R025",
            source_id="P002_PAPER",
            target_id="P002_CITED010",
            relation_type="CITES",
            evidence="SearchQA reference evidence text",
            paper_id="P002",
            section="References",
            page=10,
            metadata={"review_key": "rk", "evidence_json": "[]"},
        ),
        props={
            "dataset_id": client.dataset_id,
            "review_key": "rk",
            "evidence_json": "[]",
            "relation_type": "CITES",
        },
    )


def test_mock_vs_real_flags_and_relation_count():
    mock = _client()
    assert mock.is_mock is True
    assert mock.relation_count() == 0
    _seed(mock)
    assert mock.relation_count() == 1
    assert kg_capability(mock) == KGCapability.READY  # mock 无强制 verify


def test_empty_partial_unavailable_status():
    empty = _client()
    assert kg_capability(empty) == KGCapability.EMPTY
    partial = _client()
    _seed(partial)
    partial.partial_load = True
    assert kg_capability(partial) == KGCapability.PARTIAL
    assert kg_capability(None) == KGCapability.UNAVAILABLE
    down = Neo4jClient(uri="mock://x", dataset_id="curated_v1")
    assert kg_capability(down) == KGCapability.UNAVAILABLE


def test_neighbors_structure_direction_and_dedupe():
    client = _client()
    _seed(client)
    rows = client.neighbors(["P002_PAPER"], max_hops=1, limit=5, direction="outgoing")
    assert len(rows) == 1
    row = rows[0]
    for key in [
        "relation_id",
        "relation_type",
        "source_id",
        "target_id",
        "source_name",
        "target_name",
        "paper_id",
        "evidence",
        "section",
        "page",
        "hops",
    ]:
        assert key in row
    assert row["source_id"] == "P002_PAPER"
    assert row["target_id"] == "P002_CITED010"
    # reverse start should not invent reverse CITES under outgoing
    rev = client.neighbors(["P002_CITED010"], max_hops=1, limit=5, direction="outgoing")
    assert rev == []


def test_dataset_isolation_same_id():
    a = _client("curated_v1")
    b = Neo4jClient(uri="mock://other", dataset_id="other_ds")
    b.connect()
    _seed(a)
    e = Entity(entity_id="P002_PAPER", entity_type="Paper", canonical_name="Other", aliases=[])
    b.merge_entity(e, props={"dataset_id": "other_ds", "entity_type": "Paper"})
    assert a.get_entity("P002_PAPER").canonical_name == "RAG Paper"
    assert b.get_entity("P002_PAPER").canonical_name == "Other"


def test_graph_search_result_id_and_chunk_none_fusion():
    client = _client()
    _seed(client)
    entity = Entity(entity_id="P002_PAPER", entity_type="Paper", canonical_name="RAG Paper", aliases=[])
    hits = graph_search([entity], "q", client=client, top_k=5, max_hops=1)
    assert hits and hits[0].chunk_id is None
    assert hits[0].result_id == "graph:P002_R025"
    assert hits[0].source_type is SourceType.GRAPH
    # duplicate should collapse by relation_id, not merge all graph hits
    fused = deduplicate_results(hits + hits)
    assert len(fused) == 1


def test_close_releases_connection_flag():
    client = _client()
    client.close()
    assert client.connected is False

def test_hybrid_kg_disconnect_keeps_text_retrieval(tmp_path):
    from src.config.settings import load_config
    from src.generation.llm_cache import LLMResponseCache
    from src.generation.llm_client import BaseLLM
    from src.pipeline.qa_pipeline import build_runtime
    from src.schemas.retrieval import SourceType

    class _NoLLM(BaseLLM):
        name = "offline"

        def generate(self, messages, **kwargs):
            raise RuntimeError("no llm")

    settings = load_config()
    settings.neo4j.uri = "mock://reviewed-corpus"
    settings.neo4j.user = None
    settings.neo4j.password = None
    settings.embedding.provider = "hash"
    settings.retrieval.rerank.enabled = False
    pipe = build_runtime(
        settings=settings,
        llm=_NoLLM(),
        cache=LLMResponseCache(tmp_path / "llm_cache.json"),
    )
    pipe.graph_client.close()
    results = pipe.retrieve("Retrieval-Augmented Generation", mode="hybrid_kg", top_k=5, rerank=False)
    assert results
    assert pipe.kg_capability == KGCapability.UNAVAILABLE
    assert pipe.last_graph_degradation
    assert "KG_UNAVAILABLE" in pipe.last_graph_degradation
    for item in results:
        child = item.child if hasattr(item, "child") else item
        assert child.source_type is not SourceType.GRAPH
    pipe.close()


def test_v2_routing_variants_and_citations():
    from pathlib import Path
    import pytest
    from src.knowledge_graph.curated_import import load_curated_bundle, to_matcher_entities
    from src.knowledge_graph.curated_neo4j import import_bundle
    from src.retrieval.entity_matcher import EntityMatcher
    from src.retrieval.entity_strategy import relation_entities
    from src.generation.prompt_builder import render_evidence_body
    from src.generation.citation_validator import validate_citations
    from src.schemas.answer import AnswerResult
    path = Path(__file__).resolve().parents[1] / "data/graph/curated/v2"
    if not (path / "manifest.json").exists():
        pytest.skip("需要本地 v2 构建产物")
    client = _client("curated_v2")
    bundle = load_curated_bundle(path, dataset_id="curated_v2")
    import_bundle(client, bundle)
    matcher = EntityMatcher(to_matcher_entities(bundle))

    def hits(q):
        selected = relation_entities(q, matcher)
        return graph_search(selected.entities, q, client, top_k=30)

    assert relation_entities("P002 引用了哪些论文？", matcher) is None
    assert hits("P002 提出了什么？")[0].metadata["relation_type"] == "PROPOSES"
    assert hits("DPR 是 P002 提出的吗？")[0].metadata["relation_type"] == "USES"
    assert hits("P001 用了什么方法？")[0].metadata["relation_type"] == "USES"
    assert hits("P001 用什么指标评测？")[0].metadata["relation_type"] == "EVALUATES_WITH"
    assert hits("P001 用于哪些任务？")[0].metadata["relation_type"] == "APPLIED_TO"
    assert not hits("P999 用了哪些数据集？")
    nq = hits("哪些论文用了 NQ？")
    assert {"P001", "P002", "P006"} <= {r.paper_id for r in nq}
    assert "open 设置" in nq[0].content
    web = hits("哪些论文用了 WebQSP？")
    assert {r.paper_id for r in web} == {"P011", "P014", "P015", "P016"}
    assert all("WebQSP" in r.content and r.metadata["pdf_pages"] for r in web)
    r = web[0]
    assert "图谱证据" in render_evidence_body(r)
    answer = AnswerResult(question="P011 用了哪些数据集？", status="answered",
                          answer=f"P011 使用 WebQSP [{r.result_id}]。", evidence_ids=[r.result_id])
    checked = validate_citations(answer, [r])
    assert checked.ok and checked.details["answer"]["citations"]


def test_citation_quality_is_not_a_bibliography_request():
    from src.retrieval.entity_strategy import relation_intent
    assert relation_intent("P020 的引用质量指标是什么？") == "EVALUATES_WITH"
    assert relation_intent("P020 引用了什么论文？") is None
    assert relation_intent("哪些论文引用了 P020？") is None


def test_online_default_config_points_to_curated_v3_and_allows_env_override(monkeypatch):
    from src.config.settings import load_config

    monkeypatch.delenv("NEO4J_DATASET_ID", raising=False)
    monkeypatch.delenv("NEO4J_CURATED_DIR", raising=False)
    cfg = load_config()
    assert cfg.neo4j.dataset_id == "curated_v3"
    assert cfg.neo4j.curated_dir == "data/graph/curated/v3"
    assert cfg.retrieval.definition_channel.enabled is True
    assert cfg.retrieval.definition_channel.use_kg_defined_as is True

    monkeypatch.setenv("NEO4J_DATASET_ID", "curated_v1")
    monkeypatch.setenv("NEO4J_CURATED_DIR", "data/graph/curated/v1")
    overridden = load_config()
    assert overridden.neo4j.dataset_id == "curated_v1"
    assert overridden.neo4j.curated_dir == "data/graph/curated/v1"


def test_curated_v3_cross_paper_relation_survives_two_channel_text_rrf():
    from pathlib import Path
    import pytest
    from src.config.settings import Settings
    from src.generation.llm_cache import LLMResponseCache
    from src.generation.llm_client import MockLLM
    from src.knowledge_graph.curated_import import load_curated_bundle, to_matcher_entities
    from src.knowledge_graph.curated_neo4j import import_bundle
    from src.pipeline.qa_pipeline import QAPipeline
    from src.retrieval.entity_matcher import EntityMatcher
    from src.schemas.retrieval import RetrievalResult

    path = Path(__file__).resolve().parents[1] / "data/graph/curated/v3"
    if not (path / "manifest.json").exists():
        pytest.skip("需要本地 v3 构建产物")
    client = _client("curated_v3")
    bundle = load_curated_bundle(path, dataset_id="curated_v3")
    import_bundle(client, bundle)
    matcher = EntityMatcher(to_matcher_entities(bundle))

    # 模拟 12 个同时命中 vector 与 bm25 的双路文本块（其 RRF 均高于单路图结果）
    class _HeavyText:
        def __init__(self, prefix: str):
            self.prefix = prefix

        def search(self, query, top_k, paper_id=None):
            return [
                RetrievalResult(
                    result_id=f"{self.prefix}:P001:c{i:04d}",
                    source_type=self.prefix,
                    score=1.0 - i * 0.01,
                    paper_id="P001",
                    chunk_id=f"P001:c{i:04d}",
                    content=f"Unrelated overlapping text {i}",
                )
                for i in range(1, 13)
            ]

    cfg = Settings()
    cfg.retrieval.rerank.enabled = False
    cfg.retrieval.definition_channel.enabled = False
    pipe = QAPipeline(
        cfg,
        _HeavyText("vector"),
        _HeavyText("bm25"),
        matcher,
        client,
        MockLLM(),
        cache=LLMResponseCache(enabled=False),
    )
    hits = pipe.retrieve("哪些论文用了 WebQSP？", mode="hybrid_kg", top_k=10)
    graph_papers = {m.child.paper_id for m in hits if m.child.source_type is SourceType.GRAPH}
    assert {"P011", "P014", "P015", "P016"} <= graph_papers
    assert pipe.last_quota_decision.enabled is True
    assert pipe.last_quota_decision.reason.startswith("curated_relation_cross_paper:")
