"""关系校验。没有证据的关系一律拒绝，CITES 还要求证据足够具体。"""

from __future__ import annotations

from src.schemas.relation import METHOD_ROLE_TYPES, Relation, RelationType
from src.schemas.validation import ValidationResult

_PLACEHOLDER_EVIDENCE = {"unknown", "n/a", "na", "none", "null", "tbd", "待补充", "无"}


def validate_relation(relation: Relation) -> ValidationResult:
    """检查一条关系能否进入图谱。不修改原对象。"""

    errors: list[str] = []
    evidence = relation.evidence.strip()
    if evidence.casefold() in _PLACEHOLDER_EVIDENCE:
        errors.append("证据是占位文本，不能建边")
    if len(evidence) < 8:
        errors.append("证据过短，无法追溯到文献")
    if relation.source_id == relation.target_id and relation.relation_type in METHOD_ROLE_TYPES:
        errors.append("PROPOSES 与 USES 的两端不能是同一节点")
    if relation.relation_type is RelationType.CITES and len(evidence) < 12:
        errors.append("CITES 必须带有明确引用证据，不能只写见原文")
    if relation.relation_type is RelationType.PROPOSES and relation.metadata.get("role") == "used":
        errors.append("元数据标明这是使用关系，不能写成 PROPOSES")
    if relation.relation_type is RelationType.USES and relation.metadata.get("role") == "proposed":
        errors.append("元数据标明这是提出关系，不能写成 USES")
    return ValidationResult(
        ok=not errors,
        errors=errors,
        details={"relation_id": relation.relation_id, "relation_type": relation.relation_type.value},
    )
