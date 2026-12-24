"""按白名单投影 Curated v2 / v3。KGInstance 是逐篇对象，KGGlobal 只表示规范概念。"""
from collections import defaultdict

from src.extraction.global_registry import CONCEPTS
from src.knowledge_graph.curated_import import entity_props, relation_props, stable_json_dumps
from src.knowledge_graph.neo4j_client import _require_label, _require_relation


def batches(bundle):
    props = dict(dataset_id=bundle.dataset_id, dataset_version=bundle.manifest["dataset_version"],
                 manifest_sha256=bundle.file_hashes["manifest.json"])
    nodes, edges = defaultdict(list), defaultdict(list)
    for e in bundle.entities:
        label = _require_label(e.entity_type)
        nodes[label].append(dict(entity_props(e, **props), group_id=e.raw["global_id"],
                                 global_name=e.raw["global_name"], variant=e.raw.get("variant"),
                                 global_aliases=e.raw.get("global_aliases", [])))
    for r in bundle.relations:
        kind = _require_relation(r.relation_type)
        edges[kind].append(dict(relation_props(r, **props), origin=r.raw["origin"],
                                verified_by=r.raw["verified_by"],
                                pdf_pages=sorted({p for ev in r.evidence for p in ev.get("pdf_pages", [])}),
                                evidence_text="\n".join(ev["evidence_text"] for ev in r.evidence)))
        if kind == "DEFINED_AS":
            edges[kind][-1].update(chunk_ids=sorted({cid for ev in r.evidence for cid in ev["chunk_ids"]}),
                                   role=r.raw["role"], definition_summary=r.raw["definition_summary"],
                                   definition_entry_id=r.raw["definition_entry_id"])
    return nodes, edges


def write_projection(client, bundle, *, explain=False):
    nodes, edges = batches(bundle)
    constraints = (("KGInstance", "entity_id"), ("KGGlobal", "global_id"))
    for label, field in (() if explain else constraints):
        client.execute_query(
            f"CYPHER 25 CREATE CONSTRAINT curated_{label} IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE (n.dataset_id, n.{field}) IS UNIQUE", {})

    def work(tx):
        for label, rows in nodes.items():
            query = (
                "CYPHER 25 UNWIND $rows AS row "
                "MERGE (n:KGInstance {dataset_id: row.dataset_id, entity_id: row.entity_id}) "
                f"SET n:{label}, n += row ")
            if label in CONCEPTS:
                query += (
                    "MERGE (g:KGGlobal {dataset_id: row.dataset_id, global_id: row.group_id}) "
                    f"SET g:{label}, g.canonical_name = row.global_name, g.aliases = row.global_aliases "
                    "MERGE (n)-[:INSTANCE_OF {dataset_id: row.dataset_id}]->(g) ")
            query += "RETURN count(n) AS written"
            if explain:
                tx.run("EXPLAIN " + query, {"rows": rows}).consume()
                continue
            result = tx.run(query, {"rows": rows}).single()
            if result["written"] != len(rows):
                raise ValueError("逐篇实体投影数量不一致")
        for kind, rows in edges.items():
            query = (
                "CYPHER 25 UNWIND $rows AS row "
                "MATCH (source:KGInstance {dataset_id: row.dataset_id, entity_id: row.source_id}) "
                "MATCH (target:KGInstance {dataset_id: row.dataset_id, entity_id: row.target_id}) "
                f"MERGE (source)-[r:{kind} {{dataset_id: row.dataset_id, relation_id: row.relation_id}}]->(target) "
                "SET r += row RETURN count(r) AS written")
            if explain:
                tx.run("EXPLAIN " + query, {"rows": rows}).consume()
                continue
            if tx.run(query, {"rows": rows}).single()["written"] != len(rows):
                raise ValueError("关系端点缺失")
        projected = [r for k in CONCEPTS for r in nodes.get(k, [])]
        return {"entities": len(bundle.entities), "relations": len(bundle.relations),
                "global_nodes": len({r["group_id"] for r in projected}), "instance_of": len(projected)}

    return client.execute_write(work)


def check_projection(client, bundle, *, partial=False):
    ds = {"ds": bundle.dataset_id}
    if client.is_mock:
        nodes, edges = list(client.v2_nodes.values()), list(client.v2_edges.values())
    else:
        nodes = client.execute_query(
            "CYPHER 25 MATCH (n:KGInstance {dataset_id: $ds}) "
            "OPTIONAL MATCH (n)-[:INSTANCE_OF {dataset_id: $ds}]->(g:KGGlobal {dataset_id: $ds}) "
            "RETURN n.entity_id AS entity_id, n.canonical_name AS canonical_name, "
            "n.manifest_sha256 AS manifest_sha256, g.global_id AS projected, n.variant AS variant", ds)
        edges = client.execute_query(
            "CYPHER 25 MATCH (s:KGInstance)-[r {dataset_id: $ds}]->(t:KGInstance) "
            "RETURN r.relation_id AS relation_id, type(r) AS relation_type, "
            "s.entity_id AS source_id, t.entity_id AS target_id, r.evidence_json AS evidence_json, "
            "r.chunk_ids AS chunk_ids, r.role AS role, r.definition_summary AS definition_summary, "
            "r.definition_entry_id AS definition_entry_id, r.pdf_pages AS pdf_pages, "
            "r.evidence_text AS evidence_text, r.manifest_sha256 AS manifest_sha256", ds)
    expected_nodes = {e.entity_id: e for e in bundle.entities}
    expected_edges = {r.relation_id: r for r in bundle.relations}
    conflicts = []
    manifest = bundle.file_hashes["manifest.json"]
    for node in nodes:
        e = expected_nodes.get(node["entity_id"])
        if (not e or node["canonical_name"] != e.canonical_name or node["manifest_sha256"] != manifest
                or node.get("variant") != e.raw.get("variant")
                or node.get("projected") != (e.raw["global_id"] if e.entity_type in CONCEPTS else None)):
            conflicts.append(node["entity_id"])
    for edge in edges:
        r = expected_edges.get(edge["relation_id"])
        if (not r or edge["relation_type"] != r.relation_type or edge["manifest_sha256"] != manifest
                or edge["source_id"] != r.source_entity_id or edge["target_id"] != r.target_entity_id
                or edge["evidence_json"] != stable_json_dumps(r.evidence)):
            conflicts.append(edge["relation_id"])
        elif r.relation_type == "DEFINED_AS" and (
                any(edge.get(k) != r.raw[k] for k in ("role", "definition_summary", "definition_entry_id"))
                or edge.get("chunk_ids") != sorted({cid for ev in r.evidence for cid in ev["chunk_ids"]})
                or edge.get("pdf_pages") != sorted({p for ev in r.evidence for p in ev["pdf_pages"]})
                or edge.get("evidence_text") != "\n".join(ev["evidence_text"] for ev in r.evidence)):
            conflicts.append(r.relation_id)
    if not partial:
        if (len(nodes) != len(expected_nodes) or len(edges) != len(expected_edges)
                or {n["entity_id"] for n in nodes} != expected_nodes.keys()
                or {r["relation_id"] for r in edges} != expected_edges.keys()):
            conflicts.append("数量或对象集合不一致")
    return dict(ok=not conflicts, conflicts=conflicts, entity_count=len(nodes), relation_count=len(edges))
