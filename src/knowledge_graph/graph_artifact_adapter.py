"""Convert validated on-disk graph artifacts into Neo4j import models."""

from __future__ import annotations

from src.schemas.entity import Entity
from src.schemas.relation import Relation


def _first_evidence(items: object) -> dict:
    if not isinstance(items, list):
        return {}
    for item in items:
        if isinstance(item, dict) and str(item.get("evidence_text") or item.get("quote") or "").strip():
            return item
    return {}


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
        selected = _first_evidence(evidence_rows)
        quote = str(selected.get("evidence_text") or selected.get("quote") or "").strip()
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
