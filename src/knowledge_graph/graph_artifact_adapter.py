"""Convert validated on-disk graph artifacts into Neo4j import models."""

from __future__ import annotations

from src.schemas.entity import Entity
from src.schemas.relation import Relation

# 与 relation_processor 对 CITES 的最低证据长度保持一致；只用于在原始多条证据中
# 选择已经存在的参考条目，不修改、不拼接、不补造证据文本。
_CITES_MIN_EVIDENCE_CHARS = 12


def _evidence_text(item: dict) -> str:
    return str(item.get("evidence_text") or item.get("quote") or "").strip()


def is_reference_entry(item: object) -> bool:
    """证据项是否来自参考文献条目（``source_field=references`` 或 References 章节）。"""

    if not isinstance(item, dict):
        return False
    source_field = str(item.get("source_field") or "").strip().lower()
    section = str(item.get("section") or "").strip().lower()
    return source_field == "references" or section == "references"


def select_relation_evidence(evidence_rows: object, relation_type: object = None) -> dict:
    """从 artifact 的 evidence 列表中选一条作为传输模型的 ``Relation.evidence``。

    ``Relation`` 的传输结构只存一条引文，完整定位信息仍保留在
    ``Relation.metadata.evidence``。CITES 的 artifact 证据通常有两条：正文里的
    引用标记（如 ``$[1]$``、``Kulis, 2013``）和参考文献条目。旧实现固定取第一条，
    导致真实存在的参考条目被丢弃、CITES 因证据过短被运行时拒绝。这里对 CITES
    优先取参考文献条目原文（多条时取最长），没有参考条目时才取满足最低长度的
    原证据项；其它关系类型维持取第一条非空证据。所有文本均为原始证据逐字引用。
    """

    if not isinstance(evidence_rows, list):
        return {}
    candidates: list[tuple[int, dict, str]] = []
    for item in evidence_rows:
        if not isinstance(item, dict):
            continue
        text = _evidence_text(item)
        if text:
            candidates.append((len(candidates), item, text))
    if not candidates:
        return {}

    if str(relation_type or "").strip().upper() == "CITES":
        references = [row for row in candidates if is_reference_entry(row[1])]
        pool = references or [
            row for row in candidates if len(row[2]) >= _CITES_MIN_EVIDENCE_CHARS
        ]
        if pool:
            return max(pool, key=lambda row: (len(row[2]), -row[0]))[1]
    return candidates[0][1]


def graph_artifact_to_models(document: dict) -> tuple[list[Entity], list[Relation]]:
    """Map a shadow/manual graph document while preserving all provenance metadata.

    The Neo4j transport model stores one quote in ``Relation.evidence``. All
    locations from the artifact remain in ``Relation.metadata.evidence`` so the
    importer can persist them or a downstream reviewer can inspect them.
    """

    paper_id = str(document.get("paper_id") or "").strip()
    if not paper_id:
        raise ValueError("graph artifact has no paper_id")

    entities = [
        Entity(
            entity_id=str(row["entity_id"]),
            entity_type=str(row["entity_type"]),
            canonical_name=str(row["canonical_name"]),
            aliases=[str(alias) for alias in row.get("aliases", [])],
        )
        for row in document.get("entities", [])
    ]
    relations: list[Relation] = []
    for row in document.get("relations", []):
        evidence_rows = row.get("evidence", [])
        selected = select_relation_evidence(evidence_rows, row.get("relation_type"))
        quote = _evidence_text(selected)
        if not quote:
            raise ValueError(f"{row.get('relation_id')}: no quotable evidence")
        page = selected.get("page")
        relations.append(
            Relation(
                relation_id=str(row["relation_id"]),
                source_id=str(row["source_entity_id"]),
                target_id=str(row["target_entity_id"]),
                relation_type=str(row["relation_type"]),
                evidence=quote,
                paper_id=paper_id,
                section=str(selected.get("section") or "") or None,
                page=int(page) if page is not None else None,
                metadata={
                    "confidence": row.get("confidence"),
                    "evidence": evidence_rows,
                    "source_channel": row.get("source_channel"),
                },
            )
        )
    return entities, relations
