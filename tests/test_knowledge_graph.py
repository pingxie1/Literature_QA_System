"""图谱规范化、白名单和可重复导入。"""

import pytest

from src.knowledge_graph.entity_processor import normalize_entity
from src.knowledge_graph.graph_builder import build_graph
from src.knowledge_graph.neo4j_client import Neo4jClient, _require_label
from src.knowledge_graph.relation_processor import validate_relation
from src.schemas.entity import Entity
from src.schemas.relation import Relation


def _entities():
    return [
        Entity(entity_id="paper:a", entity_type="Paper", canonical_name="论文A", aliases=[" 论文A ", "别名"]),
        Entity(entity_id="method:a", entity_type="Method", canonical_name="方法A", aliases=[]),
        Entity(entity_id="method:b", entity_type="Method", canonical_name="方法B", aliases=[]),
    ]


def _relation(**overrides):
    payload = {
        "relation_id": "rel:1",
        "source_id": "paper:a",
        "target_id": "method:a",
        "relation_type": "PROPOSES",
        "evidence": "模拟笔记明确写本文提出方法A，证据长度足够。",
        "paper_id": "M001",
        "section": "方法",
        "page": 1,
    }
    payload.update(overrides)
    return Relation(**payload)


def test_normalize_does_not_merge_by_similar_name():
    left = normalize_entity(Entity(entity_id="m1", entity_type="Method", canonical_name=" HippoRAG ", aliases=["HippoRAG"]))
    right = normalize_entity(
        Entity(entity_id="m2", entity_type="Method", canonical_name="HippoRAG v2", aliases=["HippoRAG"])
    )
    assert left.entity_id == "m1"
    assert right.entity_id == "m2"
    assert left.aliases == []
    assert right.aliases == ["HippoRAG"]


def test_relation_rules_separate_propose_use_and_cite():
    assert validate_relation(_relation()).ok
    used = _relation(relation_type="USES", metadata={"role": "proposed"})
    assert validate_relation(used).ok is False
    cite = _relation(
        relation_id="rel:cite",
        relation_type="CITES",
        target_id="method:b",
        evidence="见原文",
    )
    assert validate_relation(cite).ok is False


def test_import_is_idempotent_and_refuses_evidence_overwrite():
    client = Neo4jClient(uri="mock://graph")
    client.connect()
    entities = _entities()
    relation = _relation()
    first = build_graph(entities, [relation], client)
    second = build_graph(entities, [relation], client)
    assert first.entities_created == 3
    assert first.relations_created == 1
    assert second.entities_created == 0
    assert second.relations_created == 0
    assert second.relations_unchanged == 1
    conflict = _relation(evidence="这是另一条不同的证据，不能覆盖原证据。")
    third = build_graph(entities, [conflict], client)
    assert third.relations_rejected == 1
    assert client.get_relation("rel:1").evidence == relation.evidence


def test_labels_are_whitelisted_and_destructive_queries_fail():
    with pytest.raises(Exception):
        _require_label("Paper; DROP")
    client = Neo4jClient(uri="mock://guard")
    client.connect()
    with pytest.raises(Exception):
        client.execute_query("MATCH (n) DETACH DELETE n", {})
    with pytest.raises(Exception):
        client.execute_query("MERGE (n:Injected {entity_id: $entity_id}) RETURN n", {"entity_id": "x"})
