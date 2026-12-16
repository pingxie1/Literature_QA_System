"""Shadow 图谱 mock 导入的论文筛选、拒绝原因分类与人工复核清单。

只读 shadow 文档与内存模型；不写 shadow/抽取产物、不改复核状态、不连接 Neo4j。
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from src.knowledge_graph.graph_artifact_adapter import is_reference_entry
from src.knowledge_graph.relation_processor import validate_relation
from src.schemas.entity import Entity
from src.schemas.relation import Relation

CATEGORY_LABELS: dict[str, str] = {
    "evidence_missing_or_too_short": "证据过短或缺失",
    "evidence_not_locatable_or_insufficient_source": "证据无法定位或来源信息不足",
    "cites_constraint": "CITES 证据不满足专门约束",
    "endpoint_missing": "关系端点不存在",
    "other_validation_or_mapping": "其他校验或映射问题",
}

# 分类优先级：端点 > 证据过短/缺失 > CITES 专门约束 > 定位不足 > 其他。
# 主要分类按此顺序取第一个命中项，保证每条被拒关系只计一次。
CATEGORY_PRIORITY: tuple[str, ...] = (
    "endpoint_missing",
    "evidence_missing_or_too_short",
    "cites_constraint",
    "evidence_not_locatable_or_insufficient_source",
    "other_validation_or_mapping",
)

COUNTING_RULE = (
    "每条被拒关系在 primary_categories 中只计 1 次：按 relation_processor 校验错误顺序，"
    "并叠加关系端点存在性与证据定位检查，取 CATEGORY_PRIORITY 中首个命中的类别。"
    "同一关系命中多个原因时另在 overlap_categories 分别累计，因此 overlap_categories "
    "各项之和可以大于被拒关系总数，但 primary_categories 各项之和必须等于 rejected_total。"
)

HUMAN_REVIEW_LABELS: dict[str, str] = {
    "target_name_is_doi": "目标 Paper 实体的 canonical_name 是 DOI 字符串，不是被引文献标题",
    "target_name_looks_like_author_list": "目标 Paper 实体的 canonical_name 形似作者列表，不是被引文献标题",
    "target_title_not_found_in_reference_entry": "目标实体名称未能与参考文献条目的标题文本对应",
}

_PAPER_ID_PATTERN = re.compile(r"^P\d{3}$")
_YEAR_SUFFIX_PATTERN = re.compile(r",?\s*(?:19|20)\d{2}\s*$")


def parse_paper_selection(paper: str | None = None, papers: str | None = None) -> list[str] | None:
    """解析 ``--paper`` / ``--papers``；都为空返回 ``None``（全量）。"""

    if paper and papers:
        raise ValueError("--paper 与 --papers 不能同时使用")
    raw = [paper] if paper else []
    if papers:
        raw.extend(part for part in (item.strip() for item in papers.split(",")) if part)
    if not raw:
        return None
    selected: list[str] = []
    for value in raw:
        paper_id = value.strip().upper()
        if not _PAPER_ID_PATTERN.match(paper_id):
            raise ValueError(f"论文编号格式非法: {value!r}（应形如 P001）")
        if paper_id not in selected:
            selected.append(paper_id)
    return sorted(selected)


def select_shadow_files(directory: str | Path, paper_ids: Iterable[str] | None = None) -> list[Path]:
    """按论文筛选 shadow 文件；未指定论文返回全部 ``P*_auto.json``。"""

    files = sorted(Path(directory).glob("P*_auto.json"))
    if not paper_ids:
        return files
    by_id = {path.name.split("_")[0].upper(): path for path in files}
    wanted = list(dict.fromkeys(str(paper_id).upper() for paper_id in paper_ids))
    missing = [paper_id for paper_id in wanted if paper_id not in by_id]
    if missing:
        raise ValueError(f"未找到论文 shadow 文件: {', '.join(missing)}")
    return [by_id[paper_id] for paper_id in wanted]


def evidence_location(item: object) -> dict:
    """提取证据定位信息，保持原始字段，不做补造。"""

    if not isinstance(item, dict):
        return {}
    return {
        "section": item.get("section"),
        "page": item.get("page"),
        "source_location": item.get("source_location"),
        "source_field": item.get("source_field"),
        "block_id": item.get("block_id"),
        "parent_id": item.get("parent_id"),
        "chunk_ids": list(item.get("chunk_ids") or []),
        "quote_anchor": item.get("quote_anchor"),
        "representation": item.get("representation"),
    }


def evidence_has_location(item: object) -> bool:
    if not isinstance(item, dict):
        return False
    if any(
        item.get(key)
        for key in (
            "block_id",
            "chunk_ids",
            "source_location",
            "source_field",
            "quote_anchor",
            "parent_id",
        )
    ):
        return True
    return bool(str(item.get("section") or "").strip())


def first_evidence_text(raw_row: dict) -> str:
    """复现旧适配器 first-evidence 选择逻辑，只用于修复前诊断对照。"""

    items = raw_row.get("evidence") if isinstance(raw_row, dict) else None
    if not isinstance(items, list):
        return ""
    for item in items:
        if isinstance(item, dict):
            text = str(item.get("evidence_text") or item.get("quote") or "").strip()
            if text:
                return text
    return ""


def relation_with_legacy_first_evidence(relation: Relation, raw_row: dict) -> Relation:
    """构造旧证据选择下的只读诊断副本，不修改原 Relation。"""

    return relation.model_copy(update={"evidence": first_evidence_text(raw_row)})


def _find_selected_evidence(raw_row: dict, selected_text: str) -> dict:
    items = raw_row.get("evidence") if isinstance(raw_row, dict) else None
    if not isinstance(items, list):
        return {}
    wanted = str(selected_text or "").strip()
    for item in items:
        if not isinstance(item, dict):
            continue
        text = str(item.get("evidence_text") or item.get("quote") or "").strip()
        if text == wanted:
            return item
    return {}


def classify_rejection(
    reasons: Iterable[str],
    *,
    endpoint_missing: bool = False,
    locator_ok: bool = True,
) -> dict:
    """把一条被拒关系的运行时原因归入约定的原因类别。"""

    reason_list = [str(reason) for reason in reasons if str(reason).strip()]
    joined = "; ".join(reason_list)
    categories: set[str] = set()
    if endpoint_missing:
        categories.add("endpoint_missing")
    evidence_short = "证据是占位文本" in joined or "证据过短" in joined
    cites_issue = "CITES" in joined
    if evidence_short:
        categories.add("evidence_missing_or_too_short")
    if cites_issue:
        categories.add("cites_constraint")
    if not locator_ok:
        categories.add("evidence_not_locatable_or_insufficient_source")
    other_reasons = [
        reason
        for reason in reason_list
        if not reason.startswith("关系端点不存在")
    ]
    if not (evidence_short or cites_issue) and (other_reasons or not categories):
        categories.add("other_validation_or_mapping")
    ordered = [category for category in CATEGORY_PRIORITY if category in categories]
    primary = ordered[0]
    return {
        "primary_category": primary,
        "primary_label": CATEGORY_LABELS[primary],
        "categories": ordered,
        "labels": [CATEGORY_LABELS[category] for category in ordered],
    }


def _normalize_for_match(text: object) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(text or "").lower())).strip()


def _looks_like_author_list(name: str) -> bool:
    segments = [part.strip() for part in re.split(r"\s*(?:,|\band\b)\s*", name) if part.strip()]
    if len(segments) < 2:
        return False
    # 作者列表的每段通常只有 1–3 个词（姓名/首字母）；带长短语的多半是标题。
    return all(0 < len(segment.split()) <= 3 for segment in segments)


def _reference_text_for_row(raw_row: dict) -> str:
    items = raw_row.get("evidence") if isinstance(raw_row, dict) else None
    if not isinstance(items, list):
        return ""
    references = []
    for item in items:
        if isinstance(item, dict) and is_reference_entry(item):
            text = str(item.get("evidence_text") or item.get("quote") or "").strip()
            if text:
                references.append(text)
    if references:
        return max(references, key=len)
    # 无显式 References 标记时退到最长证据项，仅用于名称对照，不写入关系。
    all_texts = [
        str(item.get("evidence_text") or item.get("quote") or "").strip()
        for item in items
        if isinstance(item, dict)
    ]
    all_texts = [text for text in all_texts if text]
    return max(all_texts, key=len) if all_texts else ""


def assess_cites_human_review(
    relation: Relation,
    raw_row: dict,
    target_entity: Entity | None,
) -> dict | None:
    """仅对机器无法确认的 CITES 目标实体命名/语义给出人工复核标记。

    规则只做「目标 Paper 实体名是否能由参考文献条目文本核对」的文本检查：
    作者串/DOI 形似名称，或规范化后的目标名称（去除末尾年份）不在参考条目中，
    均返回 NEEDS_HUMAN_REVIEW 评估结果；不会自动改实体名或删关系。
    """

    if relation.relation_type.value != "CITES" or target_entity is None:
        return None
    name = str(target_entity.canonical_name or "").strip()
    if not name:
        return None
    reason_code: str | None = None
    if name.lower().startswith("doi:"):
        reason_code = "target_name_is_doi"
    elif _looks_like_author_list(name):
        reason_code = "target_name_looks_like_author_list"
    else:
        reference_text = _reference_text_for_row(raw_row)
        normalized_name = _normalize_for_match(_YEAR_SUFFIX_PATTERN.sub("", name))
        # 参考文献里可能有 LaTeX（如 R$^{3}$），去掉空白后做紧凑子串检查。
        if normalized_name and normalized_name.replace(" ", "") not in _normalize_for_match(
            reference_text
        ).replace(" ", ""):
            reason_code = "target_title_not_found_in_reference_entry"
    if reason_code is None:
        return None
    if reason_code in {"target_name_is_doi", "target_name_looks_like_author_list"}:
        suggested_action = (
            "人工核对目标 Paper 实体名是否为被引文献标题：当前更像作者串或 DOI；"
            "确认它对应参考文献中的哪篇文献后，修正 canonical_name/aliases 或关系端点，再重跑 mock 导入。"
        )
    else:
        suggested_action = (
            "人工核对目标实体与参考文献条目是否为同一文献；确认后修正实体名称或关系端点映射，"
            "再重跑 mock 导入。"
        )
    return {
        "reason_code": reason_code,
        "reason_label": HUMAN_REVIEW_LABELS[reason_code],
        "target_entity_name": name,
        "reference_text": _reference_text_for_row(raw_row),
        "suggested_action": suggested_action,
    }


def _entity_view(entity: Entity | None, entity_id: str) -> dict:
    if entity is None:
        return {"entity_id": entity_id, "canonical_name": None, "entity_type": None}
    return {
        "entity_id": entity.entity_id,
        "canonical_name": entity.canonical_name,
        "entity_type": entity.entity_type.value,
    }


def build_rejection_record(
    paper_id: str,
    relation: Relation,
    raw_row: dict,
    entity_map: dict[str, Entity],
) -> dict | None:
    """若关系会被 mock 运行时拒绝，返回完整逐条记录；否则返回 ``None``。"""

    checked = validate_relation(relation)
    source_entity = entity_map.get(relation.source_id)
    target_entity = entity_map.get(relation.target_id)
    endpoint_missing = source_entity is None or target_entity is None
    reasons = list(checked.errors)
    if endpoint_missing:
        reasons.append(f"关系端点不存在: {relation.source_id} -> {relation.target_id}")
    if checked.ok and not endpoint_missing:
        return None
    raw_evidence = raw_row.get("evidence") if isinstance(raw_row, dict) else []
    if not isinstance(raw_evidence, list):
        raw_evidence = []
    selected_item = _find_selected_evidence(raw_row, relation.evidence)
    locator_ok = evidence_has_location(selected_item)
    classification = classify_rejection(
        reasons,
        endpoint_missing=endpoint_missing,
        locator_ok=locator_ok,
    )
    review = assess_cites_human_review(relation, raw_row, target_entity)
    return {
        "paper_id": paper_id,
        "relation_id": relation.relation_id,
        "relation_type": relation.relation_type.value,
        "source_entity": _entity_view(source_entity, relation.source_id),
        "target_entity": _entity_view(target_entity, relation.target_id),
        "selected_evidence_text": relation.evidence,
        "evidence_location": evidence_location(selected_item),
        "evidence_item_count": len(raw_evidence),
        "raw_evidence": raw_evidence,
        "rejection_reasons": reasons,
        "classification": classification,
        "primary_category": classification["primary_category"],
        "primary_category_label": classification["primary_label"],
        "categories": classification["categories"],
        "category_labels": classification["labels"],
        "requires_human_review": review is not None,
        "human_review_reason": review["reason_label"] if review else None,
    }


def audit_document(
    paper_id: str,
    document: dict,
    entities: list[Entity],
    relations: list[Relation],
) -> list[dict]:
    """对一份 shadow 文档的已映射关系逐条分类；只返回会被拒绝的记录。"""

    raw_rows = {
        str(row.get("relation_id")): row
        for row in (document.get("relations") or [])
        if isinstance(row, dict) and row.get("relation_id") is not None
    }
    entity_map = {entity.entity_id: entity for entity in entities}
    records: list[dict] = []
    for relation in relations:
        record = build_rejection_record(
            paper_id,
            relation,
            raw_rows.get(relation.relation_id, {}),
            entity_map,
        )
        if record is not None:
            records.append(record)
    return records


def summarize_rejections(
    records: list[dict],
    *,
    total_relations_by_paper: dict[str, int] | None = None,
    total_relations_by_type: dict[str, int] | None = None,
) -> dict:
    """汇总拒绝记录；保证 primary_categories 之和等于 rejected_total。"""

    primary = Counter(record["primary_category"] for record in records)
    overlap = Counter(
        category for record in records for category in record.get("categories", [])
    )
    by_paper: dict[str, dict] = {}
    for paper_id, total in sorted((total_relations_by_paper or {}).items()):
        rows = [record for record in records if record["paper_id"] == paper_id]
        paper_primary = Counter(record["primary_category"] for record in rows)
        by_paper[paper_id] = {
            "total_relations": total,
            "rejected": len(rows),
            "accepted_or_not_rejected": total - len(rows),
            "primary_categories": {
                key: paper_primary.get(key, 0) for key in CATEGORY_PRIORITY
            },
        }
    by_type: dict[str, dict] = {}
    for relation_type, total in sorted((total_relations_by_type or {}).items()):
        rows = [record for record in records if record["relation_type"] == relation_type]
        type_primary = Counter(record["primary_category"] for record in rows)
        by_type[relation_type] = {
            "total_relations": total,
            "rejected": len(rows),
            "primary_categories": {
                key: type_primary.get(key, 0) for key in CATEGORY_PRIORITY
            },
        }
    return {
        "counting_rule": COUNTING_RULE,
        "rejected_total": len(records),
        "primary_categories": {key: primary.get(key, 0) for key in CATEGORY_PRIORITY},
        "primary_category_labels": {
            key: CATEGORY_LABELS[key] for key in CATEGORY_PRIORITY
        },
        "primary_categories_sum": sum(primary.values()),
        "overlap_categories": {key: overlap.get(key, 0) for key in CATEGORY_PRIORITY},
        "relations_with_multiple_reasons": sum(
            1 for record in records if len(record.get("categories", [])) > 1
        ),
        "by_paper": by_paper,
        "by_relation_type": by_type,
        "requires_human_review": sum(
            1 for record in records if record.get("requires_human_review")
        ),
    }


def build_review_item(paper_id: str, relation: Relation, raw_row: dict, entity_map: dict[str, Entity]) -> dict | None:
    """为当前已映射关系生成 NEEDS_HUMAN_REVIEW 审查项（若机器无法核对）。"""

    target_entity = entity_map.get(relation.target_id)
    assessment = assess_cites_human_review(relation, raw_row, target_entity)
    if assessment is None:
        return None
    legacy_text = first_evidence_text(raw_row)
    legacy_reasons: list[str] = []
    legacy_classification: dict | None = None
    if legacy_text != relation.evidence:
        legacy_relation = relation.model_copy(update={"evidence": legacy_text})
        legacy_checked = validate_relation(legacy_relation)
        legacy_reasons = list(legacy_checked.errors)
        legacy_classification = classify_rejection(
            legacy_reasons,
            endpoint_missing=False,
            locator_ok=evidence_has_location(_find_selected_evidence(raw_row, legacy_text)),
        )
    raw_evidence = raw_row.get("evidence") if isinstance(raw_row, dict) else []
    if not isinstance(raw_evidence, list):
        raw_evidence = []
    selected_item = _find_selected_evidence(raw_row, relation.evidence)
    current_checked = validate_relation(relation)
    return {
        "status": "NEEDS_HUMAN_REVIEW",
        "paper_id": paper_id,
        "relation_id": relation.relation_id,
        "relation_type": relation.relation_type.value,
        "source_entity": _entity_view(entity_map.get(relation.source_id), relation.source_id),
        "target_entity": _entity_view(target_entity, relation.target_id),
        "raw_evidence": raw_evidence,
        "evidence_location": evidence_location(selected_item),
        "rejection_reasons": legacy_reasons,
        "rejection_category": legacy_classification["primary_label"] if legacy_classification else None,
        "human_review_reason": assessment["reason_label"],
        "human_review_reason_code": assessment["reason_code"],
        "reference_text": assessment["reference_text"],
        "adapter_after_fix_accepted": current_checked.ok,
        "suggested_action": assessment["suggested_action"],
        "machine_verified": False,
        "human_decision": None,
        "human_note": None,
    }


def collect_review_items(
    paper_id: str,
    document: dict,
    entities: list[Entity],
    relations: list[Relation],
) -> list[dict]:
    raw_rows = {
        str(row.get("relation_id")): row
        for row in (document.get("relations") or [])
        if isinstance(row, dict) and row.get("relation_id") is not None
    }
    entity_map = {entity.entity_id: entity for entity in entities}
    items: list[dict] = []
    for relation in relations:
        item = build_review_item(
            paper_id,
            relation,
            raw_rows.get(relation.relation_id, {}),
            entity_map,
        )
        if item is not None:
            items.append(item)
    return items


def _md_escape(value: object) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ").strip()


def render_review_checklist_markdown(payload: dict) -> str:
    """把人工复核清单 JSON 渲染成可读 Markdown；不替人做判定。"""

    lines = [
        "# Shadow 图谱人工复核清单（NEEDS_HUMAN_REVIEW）",
        "",
        f"- 生成时间：{payload.get('generated_at')}",
        f"- 论文范围：{', '.join(payload.get('papers', []))}",
        f"- 待人工复核：{len(payload.get('items', []))} 条",
        "- 说明：以下项目均未判定为通过；机器仅完成结构/证据长度检查，语义与实体命名请人工裁决后填写 human_decision。",
        "",
    ]
    if not payload.get("items"):
        lines.append("（无 NEEDS_HUMAN_REVIEW 项）")
        return "\n".join(lines) + "\n"
    for index, item in enumerate(payload["items"], start=1):
        source = item.get("source_entity") or {}
        target = item.get("target_entity") or {}
        loc = item.get("evidence_location") or {}
        lines.extend(
            [
                f"## {index}. {item['paper_id']} / {item['relation_id']}（{item['relation_type']}）",
                "",
                f"- 状态：`{item['status']}`",
                f"- 源实体：{source.get('entity_id')} — {source.get('canonical_name')}（{source.get('entity_type')}）",
                f"- 目标实体：{target.get('entity_id')} — {target.get('canonical_name')}（{target.get('entity_type')}）",
                f"- 拒绝原因（旧证据选择）：{'；'.join(item.get('rejection_reasons') or []) or '无'}",
                f"- 拒绝分类：{item.get('rejection_category') or '无'}",
                f"- 人工复核原因：{item.get('human_review_reason')}",
                f"- 证据定位：block_id={loc.get('block_id')}；section={loc.get('section')}；"
                f"source_location={loc.get('source_location')}；page={loc.get('page')}；"
                f"quote_anchor={loc.get('quote_anchor')}",
                f"- 参考条目：{item.get('reference_text')}",
                f"- 建议人工动作：{item.get('suggested_action')}",
                f"- 适配器修复后结构校验：{'通过（仅结构，不等于人工通过）' if item.get('adapter_after_fix_accepted') else '仍被拒绝'}",
                "",
                "原始证据：",
                "",
            ]
        )
        for ev_index, evidence in enumerate(item.get("raw_evidence") or [], start=1):
            lines.append(
                f"{ev_index}. [{_md_escape(evidence.get('source_field') or '未标注')}] "
                f"{_md_escape(evidence.get('evidence_text'))}"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def build_rejections_report(
    *,
    mode: str,
    papers: list[str],
    records: list[dict],
    summary: dict,
    generated_at: str,
    legacy_evidence_first: bool,
) -> dict:
    return {
        "schema": 1,
        "generated_at": generated_at,
        "mode": mode,
        "legacy_evidence_first": legacy_evidence_first,
        "papers": papers,
        "rejected_total": len(records),
        "summary": summary,
        "records": records,
    }
