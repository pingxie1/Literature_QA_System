"""Curated v1 -> Neo4j 写入与只读验收。"""

from __future__ import annotations

from typing import Any

from src.knowledge_graph.curated_import import (
    FORBIDDEN_RELATION_IDS,
    CuratedBundle,
    entity_props,
    relation_props,
    stable_json_loads,
)
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.curated_v2 import check_projection, write_projection


def detect_conflicts(client: Neo4jClient, bundle: CuratedBundle) -> list[str]:
    """同一数据集同一 ID 若端点/标题与待导入不一致则报告冲突。"""

    if bundle.dataset_id in {"curated_v2", "curated_v3"}:
        return check_projection(client, bundle, partial=True)["conflicts"]
    conflicts: list[str] = []
    if client.is_mock:
        return conflicts
    dataset_id = bundle.dataset_id
    for entity in bundle.entities:
        rows = client.execute_query(
            "MATCH (n:Paper {dataset_id: $dataset_id, entity_id: $entity_id}) "
            "RETURN n.canonical_name AS canonical_name, n.paper_id AS paper_id LIMIT 1",
            {"dataset_id": dataset_id, "entity_id": entity.entity_id},
        )
        if not rows:
            continue
        existing_name = rows[0].get("canonical_name")
        if existing_name and existing_name != entity.canonical_name:
            conflicts.append(
                f"entity {entity.entity_id}: canonical_name conflict "
                f"{existing_name!r} vs {entity.canonical_name!r}"
            )
    for relation in bundle.relations:
        rows = client.execute_query(
            "MATCH ()-[r:CITES {dataset_id: $dataset_id, relation_id: $relation_id}]->() "
            "RETURN coalesce(r.source_id, startNode(r).entity_id) AS source_id, "
            "coalesce(r.target_id, endNode(r).entity_id) AS target_id, "
            "r.paper_id AS paper_id LIMIT 1",
            {"dataset_id": dataset_id, "relation_id": relation.relation_id},
        )
        if not rows:
            continue
        row = rows[0]
        if row.get("source_id") != relation.source_entity_id or row.get("target_id") != relation.target_entity_id:
            conflicts.append(
                f"relation {relation.relation_id}: endpoint conflict "
                f"{row.get('source_id')}->{row.get('target_id')} vs "
                f"{relation.source_entity_id}->{relation.target_entity_id}"
            )
        if row.get("paper_id") and row.get("paper_id") != relation.paper_id:
            conflicts.append(
                f"relation {relation.relation_id}: paper_id conflict "
                f"{row.get('paper_id')!r} vs {relation.paper_id!r}"
            )
    return conflicts


def import_bundle(client: Neo4jClient, bundle: CuratedBundle) -> dict[str, Any]:
    """在单一写事务中 MERGE 全部节点与关系。"""

    if bundle.dataset_id in {"curated_v2", "curated_v3"}:
        return write_projection(client, bundle)
    dataset_id = bundle.dataset_id
    manifest_sha = bundle.file_hashes["manifest.json"]
    dataset_version = str(bundle.manifest.get("dataset_version") or "v1")

    def _work(tx):
        for entity in bundle.entities:
            props = entity_props(
                entity,
                dataset_id=dataset_id,
                manifest_sha256=manifest_sha,
                dataset_version=dataset_version,
            )
            tx.run(
                "MERGE (n:Paper {dataset_id: $dataset_id, entity_id: $entity_id}) "
                "SET n.canonical_name = $canonical_name, n.aliases = $aliases, "
                "n.entity_type = $entity_type, "
                "n.original_canonical_name = $original_canonical_name, "
                "n.description = $description, n.paper_id = $paper_id, "
                "n.name_resolved = $name_resolved, "
                "n.name_resolution_review_keys_json = $name_resolution_review_keys_json, "
                "n.external_json = $external_json, n.evidence_json = $evidence_json, "
                "n.dataset_version = $dataset_version, n.manifest_sha256 = $manifest_sha256 "
                "RETURN n.entity_id AS entity_id",
                props,
            )
        for relation in bundle.relations:
            props = relation_props(
                relation,
                dataset_id=dataset_id,
                manifest_sha256=manifest_sha,
                dataset_version=dataset_version,
            )
            tx.run(
                "MATCH (source:Paper {dataset_id: $dataset_id, entity_id: $source_id}) "
                "MATCH (target:Paper {dataset_id: $dataset_id, entity_id: $target_id}) "
                "MERGE (source)-[r:CITES {dataset_id: $dataset_id, relation_id: $relation_id}]->(target) "
                "SET r.evidence = $evidence, r.paper_id = $paper_id, "
                "r.section = $section, r.page = $page, "
                "r.source_id = $source_id, r.target_id = $target_id, "
                "r.relation_type = $relation_type, "
                "r.review_key = $review_key, r.shadow_path = $shadow_path, "
                "r.confidence = $confidence, r.target_resolved = $target_resolved, "
                "r.human_decision = $human_decision, r.reviewer = $reviewer, "
                "r.reviewed_at = $reviewed_at, r.evidence_json = $evidence_json, "
                "r.dataset_version = $dataset_version, r.manifest_sha256 = $manifest_sha256 "
                "RETURN r.relation_id AS relation_id",
                props,
            )
        return {"entities": len(bundle.entities), "relations": len(bundle.relations)}

    client.ensure_curated_constraints()
    return client.execute_write(_work)


def verify_against_bundle(client: Neo4jClient, bundle: CuratedBundle) -> dict[str, Any]:
    """按数据集逐对象交叉验证。"""

    if bundle.dataset_id in {"curated_v2", "curated_v3"}:
        return check_projection(client, bundle)

    dataset_id = bundle.dataset_id
    report: dict[str, Any] = {
        "ok": False,
        "entity_count": None,
        "relation_count": None,
        "missing_entities": [],
        "missing_relations": [],
        "name_mismatches": [],
        "endpoint_mismatches": [],
        "evidence_mismatches": [],
        "forbidden_present": [],
        "unauthorized_types": [],
        "source_papers": [],
        "target_count": None,
        "dangling": None,
        "name_resolved_true": 0,
        "name_resolved_false": 0,
    }
    integrity = client.verify_dataset_integrity(
        expected_entities=len(bundle.entities),
        expected_relations=len(bundle.relations),
        expected_manifest_sha256=bundle.file_hashes["manifest.json"],
    )
    report["entity_count"] = integrity.get("entity_count")
    report["relation_count"] = integrity.get("relation_count")
    report["dangling"] = integrity.get("dangling")
    report["unauthorized_types"] = integrity.get("unauthorized_types") or []

    if client.is_mock:
        for entity in bundle.entities:
            got = client.get_entity(entity.entity_id)
            if got is None:
                report["missing_entities"].append(entity.entity_id)
            elif got.canonical_name != entity.canonical_name:
                report["name_mismatches"].append(entity.entity_id)
            if entity.name_resolved is True:
                report["name_resolved_true"] += 1
            elif entity.name_resolved is False:
                report["name_resolved_false"] += 1
        for relation in bundle.relations:
            got = client.get_relation(relation.relation_id)
            if got is None:
                report["missing_relations"].append(relation.relation_id)
            else:
                if got.source_id != relation.source_entity_id or got.target_id != relation.target_entity_id:
                    report["endpoint_mismatches"].append(relation.relation_id)
                meta_json = got.metadata.get("evidence_json")
                if meta_json is not None:
                    loaded = stable_json_loads(meta_json) if isinstance(meta_json, str) else meta_json
                    if loaded != relation.evidence:
                        report["evidence_mismatches"].append(relation.relation_id)
        report["source_papers"] = sorted({r.paper_id for r in bundle.relations})
        report["target_count"] = len({r.target_entity_id for r in bundle.relations})
    else:
        for entity in bundle.entities:
            rows = client.execute_query(
                "MATCH (n:Paper {dataset_id: $dataset_id, entity_id: $entity_id}) "
                "RETURN n.canonical_name AS canonical_name, n.aliases AS aliases, "
                "n.name_resolved AS name_resolved, n.original_canonical_name AS original_canonical_name, "
                "n.external_json AS external_json, n.evidence_json AS evidence_json LIMIT 1",
                {"dataset_id": dataset_id, "entity_id": entity.entity_id},
            )
            if not rows:
                report["missing_entities"].append(entity.entity_id)
                continue
            row = rows[0]
            if row.get("canonical_name") != entity.canonical_name:
                report["name_mismatches"].append(entity.entity_id)
            if entity.name_resolved is True:
                report["name_resolved_true"] += 1
            elif entity.name_resolved is False:
                report["name_resolved_false"] += 1
            if stable_json_loads(row.get("external_json")) != entity.external:
                report["evidence_mismatches"].append(f"entity-external:{entity.entity_id}")
            if stable_json_loads(row.get("evidence_json")) != entity.evidence:
                report["evidence_mismatches"].append(f"entity-evidence:{entity.entity_id}")
        for relation in bundle.relations:
            rows = client.execute_query(
                "MATCH ()-[r:CITES {dataset_id: $dataset_id, relation_id: $relation_id}]->() "
                "RETURN coalesce(r.source_id, startNode(r).entity_id) AS source_id, "
                "coalesce(r.target_id, endNode(r).entity_id) AS target_id, "
                "r.paper_id AS paper_id, r.review_key AS review_key, "
                "r.evidence AS evidence, r.evidence_json AS evidence_json, "
                "r.target_resolved AS target_resolved LIMIT 1",
                {"dataset_id": dataset_id, "relation_id": relation.relation_id},
            )
            if not rows:
                report["missing_relations"].append(relation.relation_id)
                continue
            row = rows[0]
            if row.get("source_id") != relation.source_entity_id or row.get("target_id") != relation.target_entity_id:
                report["endpoint_mismatches"].append(relation.relation_id)
            if stable_json_loads(row.get("evidence_json")) != relation.evidence:
                report["evidence_mismatches"].append(relation.relation_id)
        for rid in FORBIDDEN_RELATION_IDS:
            rows = client.execute_query(
                "MATCH ()-[r {dataset_id: $dataset_id, relation_id: $relation_id}]->() "
                "RETURN r.relation_id AS relation_id LIMIT 1",
                {"dataset_id": dataset_id, "relation_id": rid},
            )
            if rows:
                report["forbidden_present"].append(rid)
        src_rows = client.execute_query(
            "MATCH ()-[r:CITES {dataset_id: $dataset_id}]->() "
            "RETURN collect(DISTINCT r.paper_id) AS papers, "
            "count(DISTINCT coalesce(r.target_id, endNode(r).entity_id)) AS targets",
            {"dataset_id": dataset_id},
        )
        report["source_papers"] = sorted(src_rows[0]["papers"] or [])
        report["target_count"] = int(src_rows[0]["targets"] or 0)

    report["ok"] = (
        report["entity_count"] == len(bundle.entities)
        and report["relation_count"] == len(bundle.relations)
        and not report["missing_entities"]
        and not report["missing_relations"]
        and not report["name_mismatches"]
        and not report["endpoint_mismatches"]
        and not report["evidence_mismatches"]
        and not report["forbidden_present"]
        and not report["unauthorized_types"]
        and (report["dangling"] in (None, 0))
    )
    return report
