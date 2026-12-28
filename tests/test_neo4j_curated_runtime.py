"""Curated Neo4j 运行时适配离线测试（默认 fake/mock）。"""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.config.settings import Settings
from src.exceptions import GraphQueryError
from src.generation.llm_client import MockLLM
from src.knowledge_graph.curated_import import (
    CuratedImportError, curated_version_number, is_projected_dataset,
    load_curated_bundle, supports_defined_as, to_matcher_entities,
)
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.status import KGCapability, kg_capability
from src.pipeline.qa_pipeline import QAPipeline
from src.retrieval.entity_matcher import EntityMatcher
from src.retrieval.entity_strategy import relation_entities
from src.retrieval.graph_search import graph_search
from src.schemas.entity import Entity
from src.schemas.relation import Relation
from src.schemas.retrieval import RetrievalResult, SourceType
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


def test_relation_entities_keep_distinct_mentions_and_longest_overlaps():
    names = ["DPR", "Natural Questions", "GPT-4", "GPT-4 Turbo", "BERT", "BERT NER"]
    matcher = EntityMatcher([
        Entity(entity_id=name, canonical_name=name,
               entity_type="Dataset" if name == "Natural Questions" else "Method",
               aliases=["NQ"] if name == "Natural Questions" else [])
        for name in names
    ])

    def selected(query):
        return [e.entity_id for e in relation_entities(query, matcher).entities]

    assert selected("DPR 在 Natural Questions 上使用什么指标？") == names[:2]
    assert selected("DPR 是否使用 NQ 和 Natural Questions？") == names[:2]
    assert selected("使用了 GPT-4 Turbo 和 BERT NER 吗？") == ["GPT-4 Turbo", "BERT NER"]
    assert selected("使用了 BERT 和 BERT NER 吗？") == ["BERT", "BERT NER"]


@pytest.fixture
def real_backend(monkeypatch):
    """真实 URI 路由，所有数据库 I/O 均由离线替身承担。"""
    client = Neo4jClient(uri="bolt://example.invalid", dataset_id="curated_v3")
    client.connect = Mock(side_effect=lambda: setattr(client, "_connected", True))
    client.relation_count = Mock(return_value=1)
    verify = Mock(return_value={"ok": True})
    monkeypatch.setattr("src.knowledge_graph.curated_v2.check_projection", verify)
    bundle = SimpleNamespace(dataset_id=client.dataset_id, file_hashes={"manifest.json": "fixture"})
    monkeypatch.setattr("src.pipeline.qa_pipeline.load_curated_bundle", lambda *a, **kw: bundle)
    paper = Entity(entity_id="P002_PAPER", entity_type="Paper", canonical_name="Paper title")
    text = Mock(last_timings={})
    text.search.return_value = [RetrievalResult(
        result_id="vector:P002:c0001", source_type="vector", paper_id="P002",
        score=1.0, chunk_id="P002:c0001", content="Relevant text.")]
    query = Mock(return_value=[])
    monkeypatch.setattr("src.pipeline.qa_pipeline.graph_search", query)
    pipe = QAPipeline(Settings(), text, text, EntityMatcher([paper]), client, MockLLM())
    return pipe, client, verify, query


@pytest.mark.parametrize("failure", ["startup", "count_none", "count_exception", "query"])
def test_single_reconnect_and_reverify_before_read(real_backend, failure):
    pipe, client, verify, query = real_backend
    if failure != "startup":
        client._connected = client.dataset_verified = True
    if failure == "count_none":
        client.relation_count.side_effect = [None, 1]
    if failure == "count_exception":
        client.relation_count.side_effect = [ConnectionError(), 1]
    if failure == "query":
        query.side_effect = [GraphQueryError("offline"), []]
    answer = pipe.answer_question("P002 提出了什么？", "hybrid_kg")
    assert answer.runtime.kg_capability == "KG_READY" and not answer.runtime.degraded
    assert client.dataset_verified and not client.is_mock
    client.connect.assert_called_once()
    verify.assert_called_once()
    assert query.call_count == (2 if failure == "query" else 1)
    assert not pipe.last_graph_degradation


@pytest.mark.parametrize("failure", ["connect", "projection", "query_after_reconnect"])
def test_reconnect_failure_stays_unavailable_during_cooldown(real_backend, failure, monkeypatch):
    pipe, client, verify, query = real_backend
    now = [10.0]
    monkeypatch.setattr("src.pipeline.qa_pipeline.time.monotonic", lambda: now[0])
    if failure == "connect":
        client.connect.side_effect = ConnectionError()
    elif failure == "projection":
        verify.return_value = {"ok": False}
    else:
        query.side_effect = GraphQueryError("offline")
    for _ in range(2):
        answer = pipe.answer_question("P002 提出了什么？", "hybrid_kg")
        assert answer.runtime.kg_capability == "KG_UNAVAILABLE" and answer.runtime.degraded
        assert answer.retrieval_results and not answer.runtime.graph_results
        assert not client.is_mock and not client.connected and not client.dataset_verified
    client.connect.assert_called_once()
    assert query.call_count == (1 if failure == "query_after_reconnect" else 0)
    now[0] += 6
    client.connect.side_effect = lambda: setattr(client, "_connected", True)
    verify.return_value = {"ok": True}
    query.side_effect = None
    pipe.retrieve("P002 提出了什么？", "hybrid_kg")
    assert client.connect.call_count == 2 and pipe.kg_capability is KGCapability.READY


def test_v1_reconnect_verifies_manifest(real_backend):
    pipe, client, verify, _ = real_backend
    client.dataset_id = "curated_v1"
    client.verify_dataset_integrity = Mock(return_value={"ok": True})
    assert pipe._refresh_kg_capability() is KGCapability.READY
    assert client.verify_dataset_integrity.call_args.kwargs["expected_manifest_sha256"] == "fixture"
    verify.assert_not_called()


def test_definition_query_reconnect_failure_keeps_local_hits(real_backend, monkeypatch):
    pipe, client, verify, _ = real_backend
    client._connected = client.dataset_verified = True
    bridge = Mock(side_effect=ConnectionError())
    monkeypatch.setattr("src.retrieval.graph_search.bridge_definitions", bridge)
    hits = [object()]
    assert pipe._graph_definitions(hits, None) == hits
    client.connect.assert_called_once()
    verify.assert_called_once()
    assert bridge.call_count == 2
    assert pipe.kg_capability == KGCapability.UNAVAILABLE and not client.is_mock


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

    assert relation_entities("P002 引用了哪些论文？", matcher).paper_scope_used == "P002"
    assert hits("P002 提出了什么？")[0].metadata["relation_type"] == "PROPOSES"
    assert hits("DPR 是 P002 提出的吗？")[0].metadata["relation_type"] == "USES"
    assert hits("P001 用了什么方法？")[0].metadata["relation_type"] == "USES"
    assert hits("P001 用什么指标评测？")[0].metadata["relation_type"] == "EVALUATES_WITH"
    metrics = hits("P001 的 DPR 在 Natural Questions 上用了哪些指标？")
    assert {m.result_id for m in metrics} == {m.result_id for m in hits("P001 用什么指标评测？")}
    fever = hits("RAG 使用了 FEVER 吗？")
    assert any(m.paper_id == "P002" for m in fever)
    assert all(m.metadata["relation_type"] == "USES_DATASET" and "FEVER" in m.content for m in fever)
    assert hits("DPR 在 Natural Questions 上用了哪些指标？")[0].paper_id == "P001"
    for label, relation in (("数据集", "USES_DATASET"), ("指标", "EVALUATES_WITH"), ("方法", "USES")):
        question = f"哪些论文和 P002 使用了相同的{label}？"
        shared = hits(question)
        assert len({hit.paper_id for hit in shared[:3]}) == 3
        for hit in shared:
            ref = hit.metadata["reference"]
            assert ref["paper_id"] == "P002" and hit.paper_id != "P002"
            assert ref["relation_id"] in hit.result_id and hit.metadata["relation_id"] in hit.result_id
            assert ref["evidence_text"] in hit.content and hit.metadata["evidence_text"] in hit.content
            assert hit.metadata["relation_type"] == relation and hit.metadata["hops"] == 2
        hit = shared[0]
        draft = AnswerResult(question=question, status="answered", evidence_ids=[hit.result_id],
                             answer=f"{hit.paper_id} 与 P002 有共享概念 [{hit.result_id}]。")
        citation = validate_citations(draft, shared).details["answer"]["citations"][0]
        assert citation["reference"]["relation_id"] == hit.metadata["reference"]["relation_id"]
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
    assert relation_intent("P020 引用了什么论文？") == "CITES"
    assert relation_intent("哪些论文引用了 P020？") == "CITES_INBOUND"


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

@pytest.mark.parametrize("version", ["v2", "v3"])
def test_natural_relations_and_direction(version):
    from pathlib import Path
    from src.knowledge_graph.curated_neo4j import import_bundle

    path = Path("data/graph/curated") / version
    if not (path / "manifest.json").exists():
        pytest.skip("需要本地冻结图谱")
    client = _client(f"curated_{version}")
    bundle = load_curated_bundle(path, dataset_id=client.dataset_id)
    import_bundle(client, bundle)
    matcher = EntityMatcher(to_matcher_entities(bundle))

    def hits(q):
        return graph_search(relation_entities(q, matcher).entities, q, client, top_k=10)

    for q, pid, kind in [("GraphRAG 用了哪些数据集？", "P003", "USES_DATASET"),
                         ("OpenScholar 用了哪些评价指标？", "P020", "EVALUATES_WITH"),
                         ("DPR 引用了什么论文？", "P001", "CITES")]:
        resolved = relation_entities(q, matcher)
        assert resolved.reason == kind + ":method_owner" and resolved.paper_scope_used == pid
        assert {(x.paper_id, x.metadata["relation_type"]) for x in hits(q)} == {(pid, kind)}
    for prefix in ("哪些论文", "哪些文献", "哪些工作", "几篇", "which papers", "GraphRAG 和"):
        assert relation_entities(prefix + "用了 DPR？", matcher).paper_scope_used is None
    assert relation_entities("GraphRAG 用了哪些数据集？", matcher, "P002").paper_scope_used == "P002"
    assert len({x.paper_id for x in hits("哪些论文用了 DPR？")}) > 1
    assert [x.paper_id for x in hits("哪些论文用了 FEVER 数据集？")][:2] == ["P002", "P010"]
    assert "FEVER" in hits("P002 在事实验证任务上使用了哪个数据集？")[0].content
    incoming = hits("哪些论文引用了 DPR？")
    assert incoming and all(x.metadata["relation_type"] == "CITES" for x in incoming)
    for name in ("P001", "Dense Passage Retrieval"):
        assert [x.result_id for x in hits(f"哪些论文引用了 {name}？")] == [x.result_id for x in incoming]
    assert hits("哪些论文引用了 SQuAD？")
    assert not hits("哪些论文引用了未知论文？")
    assert "Danqi Chen" in {x.metadata["target_name"] for x in hits("P001 的作者有哪些？")}
    assert {x.paper_id for x in hits("Danqi Chen 参与了库中哪些论文？")} == {"P001"}
    assert not hits("未知作者参与了哪些论文？")
    client.close()


@pytest.mark.parametrize("strategy", ["S", "S3"])
def test_explicit_strict_strategy_never_uses_new_routes(real_backend, strategy):
    pipe, client, _, query = real_backend
    client._connected = client.dataset_verified = True
    for q in ("哪些论文引用了 P002？", "P002 的作者有哪些？", "P002 用什么方法？"):
        assert pipe._graph_channel(q, 5, entity_strategy=strategy, paper_id_for_entities="P002") == []
        assert pipe.last_entity_resolve.strategy == strategy
    query.assert_not_called()


@pytest.mark.parametrize("dataset,number", [
    ("curated_v1", 1), ("curated_v2", 2), ("curated_v3", 3), ("curated_v4", 4),
    ("curated_v4_staging", 4), ("curated_v10", 10), ("curated_v2_snapshot_1", 2),
    (None, None), ("", None), ("curated_v0", None), ("curated_v4x", None),
    ("curated_v4_", None), ("archive_curated_v4", None), ("curated_v4/other", None),
])
def test_curated_capabilities(dataset, number):
    assert curated_version_number(dataset) == number
    assert is_projected_dataset(dataset) is ((number or 0) >= 2)
    assert supports_defined_as(dataset) is ((number or 0) >= 3)


@pytest.mark.parametrize("dataset,version,definitions", [
    ("curated_v2", "v2", False), ("curated_v3", "v3", True),
    ("curated_v4", "v4", True), ("curated_v4_staging", "v4", True),
    ("curated_v10", "v10", True),
])
def test_projected_namespace_routes_and_verifies(tmp_path, dataset, version, definitions):
    from src.knowledge_graph.curated_neo4j import import_bundle, verify_against_bundle
    from src.pipeline.qa_pipeline import _verify_graph_projection
    from src.retrieval.relation_search import search_defined_as

    entities = [
        dict(entity_id=eid, canonical_name=name, entity_type=kind, paper_id="P001",
             global_id=f"G_{kind.upper()}_{eid}", global_name=name)
        for eid, name, kind in [("P001_PAPER", "Paper title", "Paper"),
                                ("P001_A1", "Ada Example", "Author"),
                                ("P001_M1", "Retriever", "Method"),
                                ("P001_M2", "Bi-encoder", "Method")]
    ]
    common = dict(paper_id="P001", verified_by="test",
                  evidence=[dict(evidence_text="A retriever uses a bi-encoder.", chunk_uid="uid",
                                 chunk_ids=["P001:c0001"], pdf_pages=[1])])
    edges = [dict(common, relation_id="P001_R1", source_entity_id="P001_PAPER",
                  target_entity_id="P001_A1", relation_type="AUTHORED_BY", origin="test")]
    if definitions:
        edges.append(dict(common, relation_id="P001_R2", source_entity_id="P001_M1",
                          target_entity_id="P001_M2", relation_type="DEFINED_AS", role="retriever",
                          definition_entry_id="entry", definition_summary="Bi-encoder",
                          origin="definition_channel"))
    outputs = {}
    for name, rows in [("entities", entities), ("relations", edges), ("review_item_resolutions", [])]:
        raw = json.dumps(rows).encode()
        (tmp_path / f"{name}.json").write_bytes(raw)
        outputs[f"{name}.json"] = {"sha256": hashlib.sha256(raw).hexdigest()}
    (tmp_path / "manifest.json").write_text(
        json.dumps(dict(dataset_version=version, output_files=outputs)), encoding="utf8")
    with pytest.raises(CuratedImportError, match="版本不一致"):
        load_curated_bundle(tmp_path, dataset_id="curated_v7")
    bundle = load_curated_bundle(tmp_path, dataset_id=dataset)
    client = _client(dataset)
    import_bundle(client, bundle)
    assert verify_against_bundle(client, bundle)["ok"]
    _verify_graph_projection(client, bundle)
    assert client.dataset_verified
    pipe = QAPipeline(Settings(), Mock(), Mock(), EntityMatcher(to_matcher_entities(bundle)),
                      client, MockLLM())
    hit, = pipe._graph_channel("P001 的作者有哪些？", 5)
    assert hit.metadata["target_name"] == "Ada Example"
    assert pipe.last_entity_resolve.reason == "AUTHORED_BY"
    rows = search_defined_as(client, paper_id="P001")
    assert [r["relation_id"] for r in rows] == (["P001_R2"] if definitions else [])
    pipe.close()
    (tmp_path / "relations.json").write_text("[]", encoding="utf8")
    with pytest.raises(CuratedImportError, match="哈希不符"):
        load_curated_bundle(tmp_path, dataset_id=dataset)
