"""A + C 两通道合并成一张图谱（S18）。

合并不是简单拼接，有两件必须做的事：

1. **重编号**。A 通道的关系是 ``{pid}_R001…``，C 通道也从 ``R001`` 开始；
   ``review_items`` 同样。直接拼接会出现同 id 的两条关系，而 R1–R15 不查 id 唯一性，
   错会被静默带进下游。这里统一按「A 在前、C 在后」重排。
2. **重算 ``extraction_summary``**。两个通道各写一份计数，合并后必须按实际条数重建，
   否则 R6 会判不一致（它会把记录值改成实际值并记 warning）。

实体 id 不需要重编：A 产出 ``{pid}_PAPER`` / ``{pid}_Mnnn``，C 产出 ``{pid}_CITEDnnn``，
前缀天然不重叠。
"""

from __future__ import annotations

from src.text_utils import normalize_for_match


def _count(items: list[dict], key: str) -> dict[str, int]:
    counted: dict[str, int] = {}
    for item in items:
        value = item.get(key)
        if value is None:
            continue
        counted[value] = counted.get(value, 0) + 1
    return counted


BASE_LEVEL = {"definition_channel": 2, "seed_structured": 2, "agent_judged": 1, "citation_matched": 1, "cooccurrence": 0}
VERIFIERS = ("none", "agent", "human")


def confidence(origin, verified_by):
    level = BASE_LEVEL[origin] + VERIFIERS.index(verified_by)
    return ("low", "medium", "high")[min(2, level)]


def merge_channels(paper_id: str, seed, cites) -> dict:
    """``SeedResult`` + ``CitesResult`` → 图谱 dict（与语料库产物同形）。"""

    entities = list(seed.doc["entities"]) + list(cites.entities)
    if len({e["entity_id"] for e in entities}) != len(entities):
        raise ValueError(f"{paper_id} 实体编号冲突")
    relations = [
        {**relation, "relation_id": f"{paper_id}_R{seq:03d}"}
        for seq, relation in enumerate(
            list(seed.doc["relations"]) + list(cites.relations), start=1
        )
    ]
    for relation in relations:
        if "origin" in relation:
            relation["confidence"] = confidence(relation["origin"], relation["verified_by"])
    reviews = [
        {**item, "item_id": f"{paper_id}_REV{seq:03d}"}
        for seq, item in enumerate(
            list(seed.doc["review_items"]) + list(cites.reviews), start=1
        )
    ]

    return {
        "schema_version": seed.doc.get("schema_version") or "1.0",
        "paper_id": paper_id,
        "paper_title": seed.doc.get("paper_title") or "",
        "source_file": seed.doc.get("source_file") or {},
        "generation": {
            "channel": ["A", "C"],
            "seed_channel_version": 2 if seed.mode == "reviewed" else 1,
            "cites_channel_version": 2 if seed.mode == "reviewed" else 1,
            "alias_mode": seed.mode,
        },
        "scope_excluded": seed.doc.get("scope_excluded", []),
        "entities": entities,
        "relations": relations,
        "review_items": reviews,
        "extraction_summary": {
            "entity_count": len(entities),
            "relation_count": len(relations),
            "review_item_count": len(reviews),
            "entity_type_counts": _count(entities, "entity_type"),
            "relation_type_counts": _count(relations, "relation_type"),
            "seed": seed.stats.as_dict(),
            "cites_coverage": cites.coverage,
        },
    }


def cites_iou(doc: dict, baseline: dict) -> dict | None:
    """CITES 实体标题与基线的 Jaccard。

    按 **canonical_name 内容**比，不按 id：两者编号规则不同，按 id 比会假对齐。
    """

    mine = {
        normalize_for_match(str(entity.get("canonical_name") or ""))
        for entity in doc.get("entities") or []
        if "_CITED" in str(entity.get("entity_id") or "")
    }
    theirs = {
        normalize_for_match(str(entity.get("canonical_name") or ""))
        for entity in baseline.get("entities") or []
        if "_CITED" in str(entity.get("entity_id") or "")
    }
    if not mine or not theirs:
        return None
    intersection = mine & theirs
    return {
        "mine": len(mine),
        "baseline": len(theirs),
        "intersection": len(intersection),
        "iou": round(len(intersection) / len(mine | theirs), 4),
        "only_mine": sorted(mine - theirs)[:10],
        "only_baseline": sorted(theirs - mine)[:10],
    }
