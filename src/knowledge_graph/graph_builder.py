"""把实体和关系导入图谱。重复执行不产生重复节点，也不覆盖另一条证据。"""

from __future__ import annotations

from src.knowledge_graph.entity_processor import normalize_entity
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.relation_processor import validate_relation
from src.schemas.entity import Entity
from src.schemas.relation import Relation
from src.schemas.validation import GraphBuildReport


def build_graph(
    entities: list[Entity],
    relations: list[Relation],
    client: Neo4jClient,
) -> GraphBuildReport:
    """导入。调用方负责连接。本函数不连接正式库，也不改文献复核状态。"""

    report = GraphBuildReport()
    if not client._connected:  # noqa: SLF001 — 连接状态是适配器的公开前提
        client.connect()

    for entity in entities:
        normalized = normalize_entity(entity)
        existing = client.get_entity(normalized.entity_id)
        client.merge_entity(normalized)
        if existing is None:
            report.entities_created += 1
        else:
            report.entities_unchanged += 1

    for relation in relations:
        checked = validate_relation(relation)
        if not checked.ok:
            report.relations_rejected += 1
            report.errors.append(f"{relation.relation_id}: " + "; ".join(checked.errors))
            continue
        existing = client.get_relation(relation.relation_id)
        if existing is not None and existing.evidence.strip() != relation.evidence.strip():
            report.relations_rejected += 1
            report.errors.append(
                f"{relation.relation_id}: 已有不同证据，拒绝覆盖。请使用新的 relation_id 保留多条证据。"
            )
            continue
        try:
            client.merge_relation(relation)
        except Exception as exc:  # noqa: BLE001 — 导入要留下失败记录而不是中断整批
            report.relations_rejected += 1
            report.errors.append(f"{relation.relation_id}: {exc}")
            continue
        if existing is None:
            report.relations_created += 1
        else:
            report.relations_unchanged += 1
    return report
