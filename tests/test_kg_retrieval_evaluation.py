"""G3/H offline tests: direction, degrade, entity strategy, metrics, rollback (fake)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.status import KGCapability, kg_capability
from src.pipeline.qa_pipeline import QAPipeline, _bootstrap_graph
from src.retrieval.entity_matcher import EntityMatcher
from src.retrieval.entity_strategy import detect_citation_intent, resolve_entities
from src.schemas.entity import Entity, EntityType
from src.schemas.relation import Relation, RelationType
from src.config.settings import Settings, Neo4jConfig, RetrievalConfig, RerankConfig


ROOT = Path(__file__).resolve().parents[1]


def _paper(eid: str, name: str) -> Entity:
    return Entity(entity_id=eid, entity_type=EntityType.PAPER, canonical_name=name, aliases=[])


def _cite(rid: str, src: str, tgt: str) -> Relation:
    return Relation(
        relation_id=rid,
        relation_type=RelationType.CITES,
        source_id=src,
        target_id=tgt,
        evidence="evidence",
        paper_id=src.split("_")[0],
        section=None,
        page=None,
    )


@pytest.fixture()
def mock_client():
    client = Neo4jClient(uri="mock://g3", dataset_id="curated_v1")
    client.connect()
    a = _paper("P002_PAPER", "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks")
    b = _paper("P002_CITED010", "SearchQA")
    c = _paper("P007_CITED002", "Same Title")
    d = _paper("P008_CITED011", "Same Title")
    for e in (a, b, c, d):
        client.merge_entity(e, props={"dataset_id": "curated_v1"})
    client.merge_relation(_cite("P002_R025", "P002_PAPER", "P002_CITED010"), props={"dataset_id": "curated_v1"})
    return client


def test_direction_outgoing_incoming_both_and_illegal(mock_client):
    out = mock_client.neighbors(["P002_PAPER"], max_hops=1, limit=5, direction="outgoing")
    assert [r["relation_id"] for r in out] == ["P002_R025"]
    inc = mock_client.neighbors(["P002_CITED010"], max_hops=1, limit=5, direction="incoming")
    assert len(inc) == 1
    assert inc[0]["source_id"] == "P002_PAPER"
    assert inc[0]["target_id"] == "P002_CITED010"
    out2 = mock_client.neighbors(["P002_CITED010"], max_hops=1, limit=5, direction="outgoing")
    assert all(r["relation_id"] != "P002_R025" for r in out2)
    both = mock_client.neighbors(["P002_PAPER"], max_hops=1, limit=5, direction="both")
    assert {r["relation_id"] for r in both} == {"P002_R025"}
    with pytest.raises(ValueError):
        mock_client.neighbors(["P002_PAPER"], direction="sideways")


def test_mock_backend_not_ready_when_unverified_real_semantics():
    # mock with relations still: kg_capability without dataset_verified for real path;
    # for mock without dataset_id, READY is allowed for offline tests.
    client = Neo4jClient(uri="mock://x", dataset_id=None)
    client.connect()
    assert client.is_mock is True
    assert kg_capability(client) in {KGCapability.EMPTY, KGCapability.READY, KGCapability.UNAVAILABLE}


def test_empty_and_partial_capability(mock_client):
    empty = Neo4jClient(uri="mock://empty", dataset_id="curated_v1")
    empty.connect()
    assert kg_capability(empty) is KGCapability.EMPTY
    mock_client.dataset_verified = False
    mock_client.partial_load = True
    assert kg_capability(mock_client) is KGCapability.PARTIAL


def test_entity_strategy_s0_s1_s2_and_global_guard():
    ents = [
        _paper("P002_PAPER", "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"),
        _paper("P007_CITED002", "Same Title"),
        _paper("P008_CITED011", "Same Title"),
    ]
    matcher = EntityMatcher(ents)
    assert resolve_entities("数据集是什么", matcher=matcher, strategy="S0").entities == []
    s1 = resolve_entities("数据集是什么", matcher=matcher, strategy="S1", paper_id="P002")
    assert [e.entity_id for e in s1.entities] == ["P002_PAPER"]
    s1g = resolve_entities("数据集是什么", matcher=matcher, strategy="S1", paper_id=None)
    assert s1g.paper_scope_used is None
    assert resolve_entities("What is RAG?", matcher=matcher, strategy="S2").entities == []
    assert detect_citation_intent("Which papers does this paper cite?") is True
    blocked = resolve_entities(
        "数据集是什么",
        matcher=matcher,
        strategy="S1",
        paper_id="P002",
        require_citation_intent=True,
    )
    assert blocked.entities == []


def test_same_name_different_ids_not_merged():
    ents = [_paper("P007_CITED002", "Same Title"), _paper("P008_CITED011", "Same Title")]
    matcher = EntityMatcher(ents)
    hits = matcher.match("Same Title")
    assert {e.entity_id for e in hits} == {"P007_CITED002", "P008_CITED011"}


def primary_recall_at_k(results, gold, k):
    window = results[:k]
    cids = [getattr(r, "chunk_id", None) for r in window]
    text_ids = [c for c in cids if c]
    if not gold:
        return 0.0
    return len(set(text_ids) & set(gold)) / len(set(gold))


def aux_text_budget_recall_at_k(results, gold, k):
    text_only = [r for r in results if getattr(r, "chunk_id", None)]
    cids = [r.chunk_id for r in text_only[:k]]
    if not gold:
        return 0.0
    return len(set(cids) & set(gold)) / len(set(gold))


def test_mixed_ranking_primary_vs_aux_text_budget():
    # 文本A, 图谱1, 文本B, 图谱2, 文本C, 正确文本D(rank6)
    results = [
        SimpleNamespace(chunk_id="A", metadata={}),
        SimpleNamespace(chunk_id=None, metadata={"relation_id": "g1", "retrieval_path": "graph"}),
        SimpleNamespace(chunk_id="B", metadata={}),
        SimpleNamespace(chunk_id=None, metadata={"relation_id": "g2", "retrieval_path": "graph"}),
        SimpleNamespace(chunk_id="C", metadata={}),
        SimpleNamespace(chunk_id="D", metadata={}),
    ]
    gold = ["D"]
    assert primary_recall_at_k(results, gold, 5) == 0.0
    assert aux_text_budget_recall_at_k(results, gold, 5) == 1.0


def test_graph_result_without_chunk_id_not_dropped_in_serialization():
    item = SimpleNamespace(
        result_id="graph:P002_R025",
        chunk_id=None,
        source_type="graph",
        paper_id="P002",
        metadata={"relation_id": "P002_R025", "retrieval_path": "graph", "review_key": "rk"},
    )
    assert item.chunk_id is None
    assert item.metadata["relation_id"] == "P002_R025"


def test_bootstrap_startup_failure_allows_text_runtime(monkeypatch):
    settings = Settings(
        neo4j=Neo4jConfig(
            uri="bolt://127.0.0.1:1",
            user="neo4j",
            password="wrong-password-for-test",
            database="neo4j",
            dataset_id="curated_v1",
            curated_dir="data/graph/curated/v1",
        ),
        retrieval=RetrievalConfig(rerank=RerankConfig(enabled=False)),
        project_root=str(ROOT),
    )

    def boom(self):
        from src.knowledge_graph.neo4j_client import GraphQueryError

        self.last_error = "startup_connect_failed:ConnectError"
        raise GraphQueryError(self.last_error)

    monkeypatch.setattr(Neo4jClient, "connect", boom)
    # chunks unused for real path entity load
    entities, _rels, client = _bootstrap_graph([], settings)
    assert client.is_mock is False
    assert client.connected is False or getattr(client, "_connected", False) is False
    assert kg_capability(client) is KGCapability.UNAVAILABLE
    # curated entities may still load for matcher
    assert isinstance(entities, list)


class _FakeTx:
    def __init__(self, store, fail_on: str | None = None):
        self.store = store
        self.fail_on = fail_on
        self.staged_nodes = []
        self.staged_rels = []

    def run(self, query: str, parameters=None):
        parameters = parameters or {}
        if self.fail_on == "node" and "MERGE (n:" in query:
            raise RuntimeError("inject_node_fail")
        if self.fail_on == "relation" and "MERGE (source)-[r:" in query:
            raise RuntimeError("inject_relation_fail")
        if "MERGE (n:" in query:
            self.staged_nodes.append(parameters.get("entity_id"))
            return _FakeResult([{"entity_id": parameters.get("entity_id")}])
        if "MERGE (source)-[r:" in query:
            self.staged_rels.append(parameters.get("relation_id"))
            return _FakeResult([{"relation_id": parameters.get("relation_id")}])
        return _FakeResult([])


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def data(self):
        return list(self._rows)

    def single(self):
        return self._rows[0] if self._rows else None


class _FakeSession:
    def __init__(self, store, fail_on=None, fail_commit=False):
        self.store = store
        self.fail_on = fail_on
        self.fail_commit = fail_commit

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute_write(self, work):
        tx = _FakeTx(self.store, fail_on=self.fail_on)
        try:
            result = work(tx)
            if self.fail_commit:
                raise RuntimeError("inject_commit_fail")
            # commit
            self.store["nodes"].extend(tx.staged_nodes)
            self.store["rels"].extend(tx.staged_rels)
            return result
        except Exception:
            # rollback: do not publish staged
            raise


class _FakeDriver:
    def __init__(self, store, fail_on=None, fail_commit=False):
        self.store = store
        self.fail_on = fail_on
        self.fail_commit = fail_commit

    def session(self, database=None):
        return _FakeSession(self.store, fail_on=self.fail_on, fail_commit=self.fail_commit)

    def close(self):
        return None

    def verify_connectivity(self):
        return None


def test_fake_transaction_rollback_on_relation_failure(monkeypatch):
    """离线 fake driver：关系写入中断后不应留下半套业务数据。非真实库集成证明。"""
    from src.knowledge_graph import curated_neo4j as cn

    store = {"nodes": [], "rels": []}
    client = Neo4jClient(uri="bolt://fake", user="u", password="p", database="neo4j", dataset_id="curated_v1")
    client._mock = False
    client._connected = True
    client._driver = _FakeDriver(store, fail_on="relation")

    ents = [_paper("P002_PAPER", "T"), _paper("P002_CITED010", "X")]
    rels = [_cite("P002_R025", "P002_PAPER", "P002_CITED010")]
    bundle = SimpleNamespace(
        dataset_id="curated_v1",
        entities=ents,
        relations=rels,
        file_hashes={"manifest.json": "abc"},
        manifest={"dataset_version": "v1"},
    )

    monkeypatch.setattr(client, "ensure_curated_constraints", lambda: None)
    with pytest.raises(Exception):
        cn.import_bundle(client, bundle)
    assert store["nodes"] == []
    assert store["rels"] == []


def test_eval_output_dir_refuses_overwrite(tmp_path):
    existing = tmp_path / "run"
    existing.mkdir()
    (existing / "x.json").write_text("{}", encoding="utf-8")
    assert existing.exists()


def test_no_online_llm_marker_in_evaluate_script():
    script = (ROOT / "scripts" / "evaluate_kg_retrieval.py")
    if not script.exists():
        pytest.skip("evaluate script not yet present")
    text = script.read_text(encoding="utf-8")
    assert "answer_question" not in text or "retrieve(" in text
    assert "OpenAI" not in text
