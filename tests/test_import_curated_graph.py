"""Curated 导入脚本离线测试（默认 fake/mock，不连真实 Neo4j）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.knowledge_graph.curated_import import (
    DEFAULT_DATASET_ID,
    CuratedImportError,
    load_curated_bundle,
    stable_json_dumps,
    stable_json_loads,
    summarize_bundle,
    to_matcher_entities,
    to_transport_models,
)
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.curated_neo4j import (
    detect_conflicts,
    import_bundle,
    verify_against_bundle,
)


ROOT = Path(__file__).resolve().parents[1]
CURATED = ROOT / "data" / "graph" / "curated" / "v1"


def _write_min_curated(tmp_path: Path, *, mutate=None) -> Path:
    ents = [
        {
            "entity_id": "P002_PAPER",
            "entity_type": "Paper",
            "canonical_name": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
            "original_canonical_name": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
            "aliases": ["RAG"],
            "description": None,
            "paper_id": "P002",
            "name_resolved": False,
            "name_resolution_review_keys": [],
            "external": {"doi": "x"},
            "evidence": [],
        },
        {
            "entity_id": "P002_CITED010",
            "entity_type": "Paper",
            "canonical_name": "SearchQA",
            "original_canonical_name": "Ugur Guney",
            "aliases": [],
            "description": None,
            "paper_id": None,
            "name_resolved": True,
            "name_resolution_review_keys": ["k1"],
            "external": None,
            "evidence": [{"evidence_text": "ref"}],
        },
        {
            "entity_id": "P007_CITED002",
            "entity_type": "Paper",
            "canonical_name": "Retrieval-based language models and applications",
            "original_canonical_name": "same-title-a",
            "aliases": [],
            "description": None,
            "paper_id": None,
            "name_resolved": True,
            "name_resolution_review_keys": [],
            "external": None,
            "evidence": [],
        },
        {
            "entity_id": "P008_CITED011",
            "entity_type": "Paper",
            "canonical_name": "Retrieval-based language models and applications",
            "original_canonical_name": "same-title-b",
            "aliases": [],
            "description": None,
            "paper_id": None,
            "name_resolved": True,
            "name_resolution_review_keys": [],
            "external": None,
            "evidence": [],
        },
    ]
    rels = [
        {
            "relation_id": "P002_R025",
            "relation_type": "CITES",
            "source_entity_id": "P002_PAPER",
            "target_entity_id": "P002_CITED010",
            "paper_id": "P002",
            "review_key": "review_item:P002_R025",
            "shadow_path": "data/graph/v2/_shadow/P002_auto.json",
            "confidence": 0.9,
            "target_resolved": True,
            "human_decision": "CONFIRMED",
            "reviewer": "bot",
            "reviewed_at": "2026-01-01T00:00:00+08:00",
            "evidence": [
                {
                    "evidence_text": "$[10]$",
                    "section": "Related",
                    "page": 3,
                    "source_field": "body",
                },
                {
                    "evidence_text": "[10] SearchQA: A New Q&A Dataset",
                    "section": "References",
                    "page": 10,
                    "source_field": "references",
                },
            ],
        }
    ]
    resolutions = [{"review_key": "x", "human_decision": "CONFIRMED"}]
    manifest = {
        "schema_version": "curated_graph_v1",
        "dataset_version": "v1",
        "output_files": {},
        "stats": {"entities": 4, "relations": 1},
    }
    payload = {
        "entities.json": ents,
        "relations.json": rels,
        "review_item_resolutions.json": resolutions,
        "manifest.json": manifest,
    }
    if mutate:
        mutate(payload)
    out = tmp_path / "curated"
    out.mkdir()
    for name, data in payload.items():
        (out / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return out


def test_load_real_curated_81_71():
    bundle = load_curated_bundle(CURATED, require_frozen_hashes=True)
    summary = summarize_bundle(bundle)
    assert summary["entities"] == 81
    assert summary["relations"] == 71
    assert summary["resolutions"] == 271
    assert summary["source_paper_count"] == 10
    assert summary["target_entity_count"] == 71
    entities = to_matcher_entities(bundle)
    assert len(entities) == 81
    assert {e.entity_id for e in entities} >= {"P007_CITED002", "P008_CITED011"}


def test_missing_endpoint_rejected(tmp_path):
    def mutate(payload):
        payload["relations.json"][0]["target_entity_id"] = "MISSING"

    path = _write_min_curated(tmp_path, mutate=mutate)
    with pytest.raises(CuratedImportError, match="缺少目标端点"):
        load_curated_bundle(path, require_frozen_hashes=False)


def test_duplicate_entity_id_rejected(tmp_path):
    def mutate(payload):
        payload["entities.json"].append(dict(payload["entities.json"][0]))

    path = _write_min_curated(tmp_path, mutate=mutate)
    with pytest.raises(CuratedImportError, match="重复 entity_id"):
        load_curated_bundle(path, require_frozen_hashes=False)


def test_duplicate_relation_id_rejected(tmp_path):
    def mutate(payload):
        payload["relations.json"].append(dict(payload["relations.json"][0]))

    path = _write_min_curated(tmp_path, mutate=mutate)
    with pytest.raises(CuratedImportError, match="重复 relation_id"):
        load_curated_bundle(path, require_frozen_hashes=False)


@pytest.mark.parametrize("decision", ["REJECTED", "HOLD", "PENDING"])
def test_non_confirmed_rejected(tmp_path, decision):
    def mutate(payload):
        payload["relations.json"][0]["human_decision"] = decision

    path = _write_min_curated(tmp_path, mutate=mutate)
    with pytest.raises(CuratedImportError, match="非 CONFIRMED"):
        load_curated_bundle(path, require_frozen_hashes=False)


def test_manifest_hash_mismatch_on_real_dir(tmp_path):
    # copy real entities but break hash expectation via require_frozen on tmp copy
    path = _write_min_curated(tmp_path)
    with pytest.raises(CuratedImportError, match="哈希不匹配"):
        load_curated_bundle(path, require_frozen_hashes=True)


def test_corrupt_json(tmp_path):
    out = tmp_path / "bad"
    out.mkdir()
    for name in [
        "entities.json",
        "relations.json",
        "review_item_resolutions.json",
        "manifest.json",
    ]:
        (out / name).write_text("{not-json", encoding="utf-8")
    with pytest.raises(CuratedImportError, match="损坏"):
        load_curated_bundle(out, require_frozen_hashes=False)


def test_same_name_different_ids_preserved(tmp_path):
    path = _write_min_curated(tmp_path)
    bundle = load_curated_bundle(path, require_frozen_hashes=False)
    names = [e.canonical_name for e in bundle.entities if e.entity_id.startswith("P007") or e.entity_id.startswith("P008")]
    assert names.count("Retrieval-based language models and applications") == 2


def test_dataset_isolation_and_idempotent_import(tmp_path):
    path = _write_min_curated(tmp_path)
    bundle = load_curated_bundle(path, dataset_id="curated_v1", require_frozen_hashes=False)
    client = Neo4jClient(uri="mock://curated", dataset_id="curated_v1")
    client.connect()
    import_bundle(client, bundle)
    import_bundle(client, bundle)
    assert client.entity_count() == 4
    assert client.relation_count() == 1
    # other dataset same ids should not collide
    other = Neo4jClient(uri="mock://other", dataset_id="other_ds")
    other.connect()
    # manually merge same entity_id under other dataset via client methods
    from src.schemas.entity import Entity
    from src.schemas.relation import Relation

    e = Entity(entity_id="P002_PAPER", entity_type="Paper", canonical_name="Other", aliases=[])
    other.merge_entity(
        e,
        props={
            "dataset_id": "other_ds",
            "dataset_version": "x",
            "manifest_sha256": "0",
            "entity_type": "Paper",
        },
    )
    assert other.get_entity("P002_PAPER") is not None
    assert client.get_entity("P002_PAPER").canonical_name != "Other"


def test_direction_endpoints_and_evidence_roundtrip(tmp_path):
    path = _write_min_curated(tmp_path)
    bundle = load_curated_bundle(path, require_frozen_hashes=False)
    client = Neo4jClient(uri="mock://ev", dataset_id="curated_v1")
    client.connect()
    import_bundle(client, bundle)
    report = verify_against_bundle(client, bundle)
    assert report["ok"] is True
    rel = client.get_relation("P002_R025")
    assert rel is not None
    assert rel.source_id == "P002_PAPER"
    assert rel.target_id == "P002_CITED010"
    loaded = stable_json_loads(rel.metadata.get("evidence_json"))
    assert loaded == bundle.relations[0].evidence
    rows = client.neighbors(["P002_PAPER"], max_hops=1, limit=10, direction="outgoing")
    assert [r["relation_id"] for r in rows] == ["P002_R025"]


def test_aliases_and_original_name(tmp_path):
    path = _write_min_curated(tmp_path)
    bundle = load_curated_bundle(path, require_frozen_hashes=False)
    paper = next(e for e in bundle.entities if e.entity_id == "P002_PAPER")
    assert "RAG" in paper.aliases
    cited = next(e for e in bundle.entities if e.entity_id == "P002_CITED010")
    assert cited.original_canonical_name == "Ugur Guney"
    assert cited.name_resolved is True


def test_nested_evidence_serialization():
    payload = [{"a": 1, "b": [2, {"c": "中文"}]}]
    text = stable_json_dumps(payload)
    assert stable_json_loads(text) == payload


def test_connect_failure_for_real_uri():
    client = Neo4jClient(
        uri="bolt://127.0.0.1:1",
        user="neo4j",
        password="invalid-password-for-test",
        dataset_id="curated_v1",
    )
    with pytest.raises(Exception):
        client.connect()


def test_dry_run_does_not_require_write(tmp_path):
    path = _write_min_curated(tmp_path)
    bundle = load_curated_bundle(path, require_frozen_hashes=False)
    client = Neo4jClient(uri="mock://dry", dataset_id="curated_v1")
    client.connect()
    # dry-run path only detects conflicts; no import
    assert detect_conflicts(client, bundle) == []
    assert client.relation_count() == 0


def test_resolutions_not_imported_as_graph_facts(tmp_path):
    path = _write_min_curated(tmp_path)
    bundle = load_curated_bundle(path, require_frozen_hashes=False)
    assert len(bundle.resolutions) == 1
    client = Neo4jClient(uri="mock://res", dataset_id="curated_v1")
    client.connect()
    import_bundle(client, bundle)
    assert client.relation_count() == 1
    assert client.entity_count() == 4


def test_unknown_existing_conflict(tmp_path):
    path = _write_min_curated(tmp_path)
    bundle = load_curated_bundle(path, require_frozen_hashes=False)
    client = Neo4jClient(uri="mock://conflict", dataset_id="curated_v1")
    client.connect()
    import_bundle(client, bundle)
    # mutate in-memory meta to simulate conflicting title
    client._entities["P002_PAPER"].canonical_name = "CHANGED"  # noqa: SLF001
    # get_entity still returns changed; conflict detector for mock returns []
    # Real conflict checks rely on execute_query; for mock we assert re-import overwrites only via MERGE semantics
    import_bundle(client, bundle)
    assert client.get_entity("P002_PAPER").canonical_name.startswith("Retrieval-Augmented")


def test_partial_load_flag():
    client = Neo4jClient(uri="mock://partial", dataset_id="curated_v1")
    client.connect()
    client.partial_load = True
    from src.knowledge_graph.status import KGCapability, kg_capability

    # mock with relations
    from src.schemas.entity import Entity
    from src.schemas.relation import Relation

    a = Entity(entity_id="a", entity_type="Paper", canonical_name="A", aliases=[])
    b = Entity(entity_id="b", entity_type="Paper", canonical_name="B", aliases=[])
    client.merge_entity(a, props={"dataset_id": "curated_v1"})
    client.merge_entity(b, props={"dataset_id": "curated_v1"})
    client.merge_relation(
        Relation(
            relation_id="r1",
            source_id="a",
            target_id="b",
            relation_type="CITES",
            evidence="enough evidence text",
            paper_id="P002",
        ),
        props={"dataset_id": "curated_v1"},
    )
    assert kg_capability(client) == KGCapability.PARTIAL


def test_forbidden_relations_not_in_real_bundle():
    bundle = load_curated_bundle(CURATED, require_frozen_hashes=True)
    ids = {r.relation_id for r in bundle.relations}
    assert "P017_R026" not in ids
    assert "P017_R034" not in ids


def test_v2_whitelist_and_dataset_isolation():
    from src.knowledge_graph.curated_import import _parse_entity, _parse_relation
    bad = {"entity_id": "P001_D001", "canonical_name": "name", "entity_type": "Dataset"}
    with pytest.raises(CuratedImportError):
        _parse_entity(bad, 0)
    assert _parse_entity(bad, 0, "v2").entity_type == "Dataset"
    with pytest.raises(CuratedImportError):
        _parse_entity(dict(bad, entity_type="Dataset) DELETE n"), 0, "v2")
    with pytest.raises(CuratedImportError, match="未授权"):
        _parse_relation(dict(relation_id="P001_R001", relation_type="INSTANCE_OF",
                             source_entity_id="a", target_entity_id="b", paper_id="P001"), 0, "v2")
    with pytest.raises(CuratedImportError, match="版本"):
        load_curated_bundle(CURATED, dataset_id="curated_v2")


def test_projection_round_trip_v2():
    path = CURATED.with_name("v2")
    if not (path / "manifest.json").exists():
        pytest.skip("需要本地 v2 构建产物")
    bundle = load_curated_bundle(path, dataset_id="curated_v2")
    client = Neo4jClient(uri="mock://local", dataset_id=bundle.dataset_id)
    client.connect()
    for _ in range(2):
        assert not detect_conflicts(client, bundle)
        import_bundle(client, bundle)
        assert verify_against_bundle(client, bundle)["ok"]
    assert len(client.v2_nodes) == len(bundle.entities)
    assert len(client.v2_edges) == len(bundle.relations)
    assert len({e.entity_type for e in to_matcher_entities(bundle)}) == 6
    assert len({r.relation_type for r in to_transport_models(bundle)[1]}) == 7
    node = next(n for n in client.v2_nodes.values() if n["variant"] == "WebQSP")
    assert node["projected"] == "G_DATASET_webquestions"
    node["projected"] = None
    assert not verify_against_bundle(client, bundle)["ok"]
