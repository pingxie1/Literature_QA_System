"""按规范名和别名做实体匹配。不会因为名称相近就合并实体。"""

from __future__ import annotations

import re

from src.schemas.entity import Entity


class EntityMatcher:
    """字面匹配。别名长度小于 2 的条目被忽略，避免单字母误命中。"""

    def __init__(self, entities: list[Entity]) -> None:
        self.entities = list(entities)

    def match(self, query: str) -> list[Entity]:
        if not query.strip():
            return []
        haystack = query.lower()
        matched: list[Entity] = []
        seen: set[str] = set()
        for entity in self.entities:
            names = [entity.canonical_name, *entity.aliases]
            if _name_in_text(names, haystack) and entity.entity_id not in seen:
                matched.append(entity)
                seen.add(entity.entity_id)
        return matched


def name_spans(names: list[str], haystack: str):
    """返回规范名和别名在小写文本中的匹配区间，统一英文单词边界。"""
    for name in names:
        cleaned = name.strip().lower()
        if len(cleaned) < 2:
            continue
        pattern = re.escape(cleaned)
        if re.search(r"[a-z0-9]", cleaned):
            pattern = r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])"
        for match in re.finditer(pattern, haystack):
            yield match.span()


def _name_in_text(names: list[str], haystack: str) -> bool:
    return next(name_spans(names, haystack), None) is not None


_default_matcher: EntityMatcher | None = None


def configure_entity_matcher(matcher: EntityMatcher | None) -> None:
    global _default_matcher
    _default_matcher = matcher


def match_entities(query: str, matcher: EntityMatcher | None = None) -> list[Entity]:
    """从问题中匹配已知实体。没有词典时返回空列表，不调用模型编造实体。"""

    active = matcher or _default_matcher
    if active is None:
        return []
    return active.match(query)
