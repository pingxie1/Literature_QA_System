"""实体规范化。只整理空白和别名，不按名称相似度合并。"""

from __future__ import annotations

from src.schemas.entity import Entity


def normalize_entity(entity: Entity) -> Entity:
    """返回新对象。``entity_id`` 保持不变，避免把两个实体收成一个。"""

    aliases: list[str] = []
    seen = {entity.canonical_name.strip().casefold()}
    for alias in entity.aliases:
        cleaned = alias.strip()
        key = cleaned.casefold()
        if not cleaned or key in seen:
            continue
        aliases.append(cleaned)
        seen.add(key)
    return entity.model_copy(
        update={
            "canonical_name": entity.canonical_name.strip(),
            "aliases": aliases,
        }
    )
