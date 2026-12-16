"""阶段 C 离线审计：208 条 citation_matching 分类、10 条名称红旗、重复组归因与人工复核包。

只读 shadow artifact 与切块产物；不修改 shadow/clean/extraction/人工结论，不连接 Neo4j。
``build_cites`` 仅在内存中复跑用于对比解析修复前后的机器结果，不回写任何图谱产物。
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from src.extraction.cites_channel import build_cites
from src.extraction.references_parser import (
    build_number_index,
    parse_reference,
)
from src.knowledge_graph.shadow_cites_audit import (
    _load_documents,
    audit_evidence_rule,
    heuristic_blind_spots,
    reconcile_review_items,
    run_audit,
)

CITATION_CATEGORY_LABELS: dict[str, str] = {
    "resolvable_parser_or_normalization": "有明确对应但解析/规范化问题（可由可复现解析规则修复）",
    "reference_exists_body_match_failed": "参考条目存在但正文引用匹配失败（不硬补）",
    "unresolvable_external_missing_or_noise": "外部引用/缺编号/PDF 缺条/非引用噪声等无法补齐",
    "needs_human_semantic_judgment": "需人工语义判断（同姓同年歧义或候选需核对）",
}

MONTHS = frozenset(
    {
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
    }
)
NON_CITATION_TOKENS = frozenset(
    {
        "bm25",
        "bidaf",
        "louvain",
        "leiden",
        "ragas",
        "llm-as-a-judge",
        "hotpotqa",
        "mpt-7b-instruct",
        "turbo",
        "shrew",
        "pq",
    }
)

_PUNCT_GROUP_CLASSIFICATION: dict[tuple[str, str], tuple[str, str]] = {
    ("P002_R032", "P002_R033"): (
        "source_data_duplicate",
        "同一作者/标题/年份（AAAI 2018）在 References 中出现两条，仅会议写法与页码信息不同。",
    ),
    ("P008_R134", "P008_R135"): (
        "source_data_duplicate",
        "同一作者/标题/年份（2024）出现两条，仅页码信息不同（7063–7076 vs 1–14）。",
    ),
    ("P008_R205", "P008_R206"): (
        "identity_unclear",
        "同标题同作者但年份/出处不同（2016 arXiv preprint vs 2017 ICLR），需人工确认保留为两个版本还是同一作品。",
    ),
    ("P008_R222", "P008_R223"): (
        "source_data_duplicate",
        "去除条目编号后参考文本逐字相同（DALK，arXiv:2405.04819, 2024）。",
    ),
    ("P008_R444", "P008_R445"): (
        "source_data_duplicate",
        "同一作品（Retrieve-rewrite-answer，arXiv:2309.11206, 2023），仅作者顺序不同。",
    ),
    ("P008_R455", "P008_R456"): (
        "identity_unclear",
        "同标题同作者但 arXiv 标识与年份不同（2312.10997/2023 vs 2402.13178/2024），机器不能判定是否同一版本。",
    ),
    ("P008_R471", "P008_R472"): (
        "source_data_duplicate",
        "去除条目编号后参考文本逐字相同（KG-Rank，arXiv:2403.05881, 2024）。",
    ),
    ("P011_R038", "P011_R039"): (
        "source_data_duplicate",
        "去除条目编号后参考文本逐字相同（RoG，arXiv:2310.01061, 2023）。",
    ),
    ("P012_R030", "P012_R031"): (
        "identity_unclear",
        "同标题同作者但年份/出处不同（2020 NeurIPS vs 2021 arXiv:2005.00687），需人工确认版本/年份。",
    ),
    ("P012_R037", "P012_R038"): (
        "source_data_duplicate",
        "去除条目编号后参考文本逐字相同（Dense Passage Retrieval，2020 EMNLP）。",
    ),
    ("P012_R058", "P012_R059"): (
        "source_data_duplicate",
        "同一作者/标题/年份（2018）出现两条，仅出版信息写法不同（NAACL-HLT vs ACL 地点）。",
    ),
    ("P015_R013", "P015_R014"): (
        "identity_unclear",
        "同作者/标题/会议/页码但年份后缀分别为 2006a 与 2006b；机器不能判定是两篇还是重复条目。",
    ),
    ("P016_R040", "P016_R041"): (
        "identity_unclear",
        "同作者/标题/年份后缀 a/b 但会议写法不同（ICLR vs The Twelfth ICLR），需人工确认是否同一会议记录重复。",
    ),
    ("P017_R040", "P017_R193"): (
        "parser_duplicate_or_misattribution",
        "两条参考文献实为不同作品（Das 2018 与 Yu 2023），旧解析器把目标名都截成 ', OpenReview.net'；属解析/名称误归，非数据源同篇重复。",
    ),
}

_TARGET_GROUP_FALLBACK = (
    "identity_unclear",
    "未在人工归因表中的同篇重复目标名，需人工核对参考条目与作品身份。",
)


def _block_type(chunk: object) -> str:
    value = getattr(chunk, "block_type", "")
    return getattr(value, "value", value)


def _paper_reference_identities(paper_chunks: list) -> list:
    references = [chunk for chunk in paper_chunks if _block_type(chunk) == "reference_entry"]
    identities = []
    for position, chunk in enumerate(references, start=1):
        text = getattr(chunk, "content", "")
        identities.append(parse_reference(text, position=position) if isinstance(text, str) else None)
    return [identity for identity in identities if identity is not None]


def _normalized_ref(text: str) -> str:
    stripped = re.sub(r"^\s*\[\d+\]\s*", "", str(text or ""))
    return re.sub(r"\s+", " ", stripped.strip().lower())


def _is_noise_surname(surname: str) -> bool:
    lowered = str(surname or "").casefold()
    if lowered in MONTHS or lowered in NON_CITATION_TOKENS:
        return True
    if any(char.isdigit() for char in lowered):
        return True
    return False


def _citation_item_question(category: str) -> str:
    if category == "resolvable_parser_or_normalization":
        return (
            "请核对解析修复前后的身份键与文献条目证据是否一致；若确认规则可复现，"
            "在重新生成 shadow 图谱时才会建立该 CITES 边（本轮未修改原 shadow）。"
        )
    if category == "reference_exists_body_match_failed":
        return "请人工核对正文是否以其他姓名/缩写/编号写法引用该条目，或确认该条目确未被引用、需补引用标记。"
    if category == "needs_human_semantic_judgment":
        return "存在同姓同年多个候选，请人工比对正文引用上下文与候选标题/作者，确认对应条目后再决定是否建边。"
    return "请确认该引用是否为外部文献、参考文献缺条/编号缺失/PDF 切块遗漏或日期/方法名等非引用噪声；不得硬补边。"


def _relation_by_target(result) -> dict[str, dict]:
    return {relation["target_entity_id"]: relation for relation in result.relations}


def build_citation_classification(
    documents: list[tuple[str, dict, str]],
    chunks_by_paper: dict[str, list] | None = None,
    rebuilt_by_paper: dict[str, Any] | None = None,
) -> dict:
    """把 shadow 现有 208 条 citation_matching review_items 按可复现规则分类。"""

    if chunks_by_paper is None:
        chunks_by_paper = {}
    if rebuilt_by_paper is None:
        rebuilt_by_paper = {
            paper_id: build_cites(paper_id, chunks_by_paper.get(paper_id, []))
            for paper_id, _, _ in documents
        }

    identities_by_paper: dict[str, list] = {}
    number_maps: dict[str, dict[int, int]] = {}
    number_problems: dict[str, list[str]] = {}
    for paper_id, _, _ in documents:
        identities = _paper_reference_identities(chunks_by_paper.get(paper_id, []))
        identities_by_paper[paper_id] = identities
        number_maps[paper_id], number_problems[paper_id] = build_number_index(identities)

    items: list[dict] = []
    category_counts: Counter[str] = Counter()
    subtype_counts: Counter[str] = Counter()
    for paper_id, document, _ in documents:
        document_entities = {
            str(entity.get("entity_id")): entity
            for entity in (document.get("entities") or [])
            if isinstance(entity, dict)
        }
        result = rebuilt_by_paper.get(paper_id)
        if result is None:
            continue
        rel_by_target = _relation_by_target(result)
        new_unresolved: dict[tuple[str, int, str | None], dict] = {}
        for review in result.reviews:
            metadata = review.get("metadata") or {}
            if "surname" in metadata and "year" in metadata:
                new_unresolved[
                    (
                        str(metadata.get("surname") or "").casefold(),
                        int(metadata.get("year") or 0),
                        metadata.get("suffix"),
                    )
                ] = review
        identities = identities_by_paper.get(paper_id, [])
        for review_item in document.get("review_items") or []:
            if not isinstance(review_item, dict) or review_item.get("issue_type") != "citation_matching":
                continue
            metadata = review_item.get("metadata") or {}
            description = str(review_item.get("description") or "")
            related_entity_ids = [
                str(entity_id)
                for entity_id in (review_item.get("related_entity_ids") or [])
                if str(entity_id).strip()
            ]
            target_entity_id = related_entity_ids[0] if related_entity_ids else None
            target_entity = document_entities.get(target_entity_id or "", {})
            classification = {
                "paper_id": paper_id,
                "item_id": review_item.get("item_id"),
                "issue_type": review_item.get("issue_type"),
                "description": description,
                "related_entity_ids": related_entity_ids,
                "target_entity_id": target_entity_id,
                "target_canonical_name": target_entity.get("canonical_name"),
                "metadata": metadata,
                "suggested_human_question": "",
                "human_decision": None,
                "machine_verified": False,
                "resolved_in_source_artifact": False,
                "new_machine_check": {},
            }

            if "未找到对应引用标记" in description:
                position = int(metadata.get("position") or 0)
                target_id = f"{paper_id}_CITED{position:03d}"
                relation = rel_by_target.get(target_id)
                if relation is not None:
                    category = "resolvable_parser_or_normalization"
                    subtype = "reference_entry_now_matched"
                    reason = (
                        f"旧 shadow 中参考文献第{position}条未匹配正文引用；解析修复后内存复跑 "
                        "build_cites 可匹配并建立 CITES 边。"
                    )
                    classification["new_machine_check"] = {
                        "rebuilt_relation_id": relation["relation_id"],
                        "target_entity_id": target_id,
                        "evidence_text": relation["evidence"][0]["evidence_text"],
                    }
                else:
                    category = "reference_exists_body_match_failed"
                    subtype = "reference_entry_still_not_cited_or_unmatched"
                    reason = (
                        f"参考文献第{position}条存在实体，但正文仍无对应引用标记或规则无法确认；"
                        "不硬补 CITES。"
                    )
                    classification["new_machine_check"] = {
                        "still_unmatched_position": position,
                        "target_entity_id": target_id,
                    }
            elif "找不到对应条目" in description or "多个同姓同年候选" in description:
                old_key = (
                    str(metadata.get("surname") or "").casefold(),
                    int(metadata.get("year") or 0),
                    metadata.get("suffix"),
                )
                old_candidates = list(metadata.get("candidates") or [])
                normalization_matches = []
                exact_matches = []
                for identity in identities:
                    new_key = (
                        identity.surname.casefold(),
                        identity.year,
                        identity.suffix,
                    )
                    if new_key == old_key:
                        exact_matches.append(identity)
                    elif (
                        identity.year == old_key[1]
                        and identity.suffix == old_key[2]
                        and old_key[0]
                        and (
                            identity.surname.casefold().startswith(old_key[0] + " ")
                            or identity.surname.casefold().endswith(" " + old_key[0])
                        )
                    ):
                        normalization_matches.append(identity)
                candidate_identities = exact_matches or normalization_matches
                matched_identity = None
                matched_relation = None
                for identity in candidate_identities:
                    relation = rel_by_target.get(f"{paper_id}_CITED{identity.position:03d}")
                    if relation is not None:
                        matched_identity = identity
                        matched_relation = relation
                        break
                if matched_identity is not None and matched_relation is not None:
                    category = "resolvable_parser_or_normalization"
                    subtype = (
                        "identity_key_corrected"
                        if exact_matches
                        else "surname_normalized_with_particles_or_org"
                    )
                    reason = (
                        f"旧引用键 {old_key[0]} {old_key[1]}{old_key[2] or ''} 未匹配；"
                        f"解析/规范化修复后对应参考文献第{matched_identity.position}条"
                        f"（{matched_identity.surname} {matched_identity.year_text}）并可建边。"
                    )
                    classification["new_machine_check"] = {
                        "rebuilt_relation_id": matched_relation["relation_id"],
                        "new_surname": matched_identity.surname,
                        "new_year": matched_identity.year,
                        "new_suffix": matched_identity.suffix,
                        "reference_position": matched_identity.position,
                        "reference_title": matched_identity.title,
                        "evidence_text": matched_relation["evidence"][0]["evidence_text"],
                    }
                else:
                    new_review = new_unresolved.get(old_key)
                    new_candidates = list((new_review or {}).get("metadata", {}).get("candidates") or [])
                    candidates = old_candidates or new_candidates
                    has_ambiguity = bool(candidates) or (
                        sum(
                            1
                            for identity in identities
                            if identity.surname.casefold() == old_key[0]
                            and identity.year == old_key[1]
                        )
                        > 1
                    )
                    if has_ambiguity:
                        category = "needs_human_semantic_judgment"
                        subtype = "same_surname_year_multiple_candidates"
                        reason = (
                            f"正文引用 {old_key[0]} {old_key[1]}{old_key[2] or ''} 在参考文献中"
                            f"有多个同姓同年候选或候选标题：{candidates}"
                        )
                    else:
                        category = "unresolvable_external_missing_or_noise"
                        if _is_noise_surname(old_key[0]):
                            subtype = "non_citation_or_date_artifact"
                            reason = (
                                f"引用键 {old_key[0]} {old_key[1]} 形似日期/方法名/模型名等非文献引用，"
                                "或无对应参考文献条目；不得硬补 CITES。"
                            )
                        else:
                            subtype = "reference_entry_missing_or_external"
                            reason = (
                                f"参考文献中找不到 {old_key[0]} {old_key[1]}{old_key[2] or ''} 的条目，"
                                "可能为外部引用、缺编号、参考文献缺条或 PDF 切块遗漏。"
                            )
                    classification["new_machine_check"] = {
                        "still_unresolved_key": [
                            old_key[0],
                            old_key[1],
                            old_key[2],
                        ],
                        "candidate_titles": candidates,
                    }
            elif "参考文献编号无法建立映射" in description:
                numbers = list(metadata.get("numbers") or [])
                new_map = number_maps.get(paper_id, {})
                matched_numbers = [
                    number
                    for number in numbers
                    if number in new_map
                    and f"{paper_id}_CITED{new_map[number]:03d}" in rel_by_target
                ]
                if new_map and len(matched_numbers) == len(numbers) and numbers:
                    category = "resolvable_parser_or_normalization"
                    subtype = "number_map_recovered"
                    reason = "解析修复后参考文献 [n] 编号映射恢复，原数字引用可定位并建边。"
                else:
                    category = "unresolvable_external_missing_or_noise"
                    subtype = "reference_numbering_unavailable"
                    reason = (
                        "该篇参考文献无可用 [n] 编号映射（或编号条目无法解析），数字引用无法确认；"
                        "核对是否为非编号引用噪声或参考文献切块缺编号。"
                    )
                classification["new_machine_check"] = {
                    "old_numbers": numbers,
                    "new_number_map_size": len(new_map),
                    "new_number_problems": number_problems.get(paper_id, []),
                    "recovered_matched_numbers": matched_numbers,
                }
            elif "参考文献中没有该编号" in description:
                number = int(metadata.get("number") or 0)
                new_map = number_maps.get(paper_id, {})
                position = new_map.get(number)
                relation = (
                    rel_by_target.get(f"{paper_id}_CITED{position:03d}")
                    if position is not None
                    else None
                )
                if relation is not None:
                    category = "resolvable_parser_or_normalization"
                    subtype = "missing_number_entry_recovered"
                    reason = (
                        f"旧 shadow 缺少编号 [{number}] 对应参考文献条目；解析修复后映射到第{position}条并建边。"
                    )
                    classification["new_machine_check"] = {
                        "rebuilt_relation_id": relation["relation_id"],
                        "reference_position": position,
                    }
                elif position is not None:
                    category = "reference_exists_body_match_failed"
                    subtype = "numbered_entry_exists_not_matched"
                    reason = f"编号 [{number}] 对应参考文献第{position}条存在，但正文引用仍未匹配。"
                    classification["new_machine_check"] = {"reference_position": position}
                else:
                    category = "unresolvable_external_missing_or_noise"
                    subtype = "missing_numbered_reference_entry"
                    reason = (
                        f"正文数字引用 [{number}] 在参考文献中仍无对应编号条目（缺条/编号超出/PDF 切块遗漏）。"
                    )
                    classification["new_machine_check"] = {"old_number": number}
            else:
                category = "unresolvable_external_missing_or_noise"
                subtype = "unclassified_citation_matching"
                reason = "未命中已知 citation_matching 描述的兜底分类，需人工确认。"

            classification["category"] = category
            classification["category_label"] = CITATION_CATEGORY_LABELS[category]
            classification["subtype"] = subtype
            classification["reason"] = reason
            classification["suggested_human_question"] = _citation_item_question(category)
            items.append(classification)
            category_counts[category] += 1
            subtype_counts[subtype] += 1

    by_paper: dict[str, Counter] = defaultdict(Counter)
    for item in items:
        by_paper[item["paper_id"]][item["category"]] += 1
    return {
        "total": len(items),
        "category_labels": CITATION_CATEGORY_LABELS,
        "category_counts": {
            key: category_counts.get(key, 0) for key in CITATION_CATEGORY_LABELS
        },
        "subtype_counts": dict(subtype_counts),
        "by_paper": {
            paper_id: dict(sorted(counts.items())) for paper_id, counts in sorted(by_paper.items())
        },
        "note": (
            "分类只读 shadow 原 review_items 与内存复跑 build_cites 的对照结果；"
            "标记为 resolvable 的条目仅证明规则修复，不修改原 shadow、不视为人工确认。"
        ),
        "items": items,
    }


def _flag_question(flags: list[str]) -> str:
    if "author_year_surname" in flags:
        return "目标名称形如作者+年份（如 'Das 2017'）；请对照参考文献条目核对正确论文标题，再决定修改 canonical_name/别名或隔离/拒绝该关系。"
    if "url_in_name" in flags:
        return "目标名称包含 URL/链接片段而非论文标题；请核对参考文献条目并确认正确标题或隔离/拒绝该关系。"
    if "single_token_name" in flags:
        return "目标名称只有单个词，疑似作者姓或残缺标题；请核对参考文献条目确认完整标题后决定修正或隔离/拒绝。"
    if "edge_punctuation_fragment" in flags:
        return "目标名称为首尾标点片段（如 ', OpenReview.net'），疑似解析截断；请核对参考文献条目确认正确标题后决定修正或隔离/拒绝。"
    return "目标名称存在形状红旗；请人工核对参考文献与目标实体身份。"


def build_name_red_flag_register(entries: list[dict]) -> dict:
    """统一 10 条机器名称红旗清单（仅隔离/待审标记，不改图谱、不自动拒绝）。

    复用现有 ``heuristic_blind_spots`` 对通过名称子串筛查的 CITES 目标名做红旗扫描，
    并输出逐条可核对记录；这些关系在机器筛选状态上仍保持 ``PASSED_MACHINE_NAME_SCREEN``，
    红旗不是人工拒绝结论。
    """

    items: list[dict] = []
    flag_counts: Counter[str] = Counter()
    flag_ids: dict[str, list[str]] = defaultdict(list)
    for entry in entries:
        target_name = str((entry.get("target_entity") or {}).get("canonical_name") or "").strip()
        if entry.get("semantic_review_status") == "NEEDS_HUMAN_REVIEW":
            continue
        flags = heuristic_blind_spots(target_name)
        if not flags:
            continue
        relation_id = entry["relation_id"]
        for flag in flags:
            flag_counts[flag] += 1
            flag_ids[flag].append(relation_id)
        items.append(
            {
                "paper_id": entry["paper_id"],
                "relation_id": relation_id,
                "entity_id": (entry.get("target_entity") or {}).get("entity_id"),
                "source_entity": entry.get("source_entity"),
                "target_entity": entry.get("target_entity"),
                "target_canonical_name": target_name,
                "flags": flags,
                "citation_marker": entry.get("citation_marker"),
                "citation_marker_location": entry.get("citation_marker_location"),
                "reference_entry": entry.get("reference_entry"),
                "reference_entry_location": entry.get("reference_entry_location"),
                "reference_entry_number": entry.get("reference_entry_number"),
                "evidence": entry.get("evidence"),
                "machine_screen_status": entry.get("machine_screen_status"),
                "semantic_review_status": entry.get("semantic_review_status"),
                "review_flag_status": "ISOLATED_PENDING_HUMAN_REVIEW",
                "current_machine_judgment": (
                    "通过名称子串机器筛查；红旗提示目标名疑似非标题，"
                    "仅作隔离/待审标记，不是人工拒绝或语义通过结论。"
                ),
                "suggested_human_question": _flag_question(flags),
                "human_decision": None,
                "human_note": None,
                "machine_verified": False,
                "auto_rejected": False,
                "auto_merged": False,
            }
        )
    return {
        "total_relations": len(items),
        "flag_counts": dict(flag_counts),
        "flag_relation_ids": {flag: sorted(ids) for flag, ids in sorted(flag_ids.items())},
        "note": (
            "10 条红旗关系来自现有的 4 类形状启发式；它们此前位于 PASSED_MACHINE_NAME_SCREEN，"
            "本轮只登记为隔离/待审线索，不改变 machine_screen 73 条 NEEDS_HUMAN_REVIEW 统计，"
            "不自动拒绝、不自动改实体名。"
        ),
        "items": items,
    }


def build_duplicate_analysis(entries: list[dict]) -> dict:
    """复核 14 组同篇重复目标名与 12 组跨论文相同参考条目文本。"""

    by_relation = {entry["relation_id"]: entry for entry in entries}
    target_groups_map: dict[tuple[str, str], list[str]] = defaultdict(list)
    for entry in entries:
        name = str((entry.get("target_entity") or {}).get("canonical_name") or "").strip()
        target_groups_map[(entry["paper_id"], name)].append(entry["relation_id"])

    target_name_groups: list[dict] = []
    for (paper_id, target_name), relation_ids in sorted(target_groups_map.items()):
        if len(relation_ids) <= 1:
            continue
        group_entries = [by_relation[relation_id] for relation_id in relation_ids]
        key = tuple(sorted(relation_ids))
        if key in _PUNCT_GROUP_CLASSIFICATION:
            category, rationale = _PUNCT_GROUP_CLASSIFICATION[key]
        else:
            category, rationale = _TARGET_GROUP_FALLBACK
        reference_texts = [entry.get("reference_entry") or "" for entry in group_entries]
        normalized_texts = [_normalized_ref(text) for text in reference_texts]
        target_name_groups.append(
            {
                "paper_id": paper_id,
                "target_canonical_name": target_name,
                "relation_ids": relation_ids,
                "relation_count": len(relation_ids),
                "target_entity_ids": [
                    (entry.get("target_entity") or {}).get("entity_id")
                    for entry in group_entries
                ],
                "distinct_reference_texts": len(set(reference_texts)),
                "normalized_equal_after_number_strip": len(set(normalized_texts)) == 1,
                "category": category,
                "category_label": {
                    "source_data_duplicate": "数据源重复（同一作品在 References 中重复出现或仅格式/版本差异）",
                    "parser_duplicate_or_misattribution": "解析重复/名称误归（不同文献被旧解析器解析成同一目标名）",
                    "identity_unclear": "实体身份不清（同标题同作者但年份/版本/标识冲突，需人工判断）",
                }[category],
                "rationale": rationale,
                "handling": "REGISTER_ONLY_PENDING_HUMAN_REVIEW",
                "auto_merged": False,
                "auto_deleted": False,
                "suggested_human_question": (
                    "请对照上述参考文献原文与正文引用标记确认两条是否为同一作品/同一版本，"
                    "再决定是否保留两条目标实体、统一命名或标记重复；机器不自动合并/删除。"
                ),
                "human_decision": None,
                "machine_verified": False,
                "entries": [
                    {
                        "relation_id": entry["relation_id"],
                        "target_entity_id": (entry.get("target_entity") or {}).get("entity_id"),
                        "target_canonical_name": target_name,
                        "citation_marker": entry.get("citation_marker"),
                        "reference_entry_number": entry.get("reference_entry_number"),
                        "reference_entry_location": entry.get("reference_entry_location"),
                        "reference_entry": entry.get("reference_entry"),
                    }
                    for entry in group_entries
                ],
            }
        )

    cross_groups_map: dict[str, list[dict]] = defaultdict(list)
    for entry in entries:
        text = entry.get("reference_entry") or ""
        cross_groups_map[text].append(entry)
    cross_paper_groups: list[dict] = []
    for text, group_entries in sorted(cross_groups_map.items()):
        papers = sorted({entry["paper_id"] for entry in group_entries})
        if len(papers) <= 1:
            continue
        cross_paper_groups.append(
            {
                "papers": papers,
                "reference_text": text,
                "relation_count": len(group_entries),
                "category": "cross_paper_source_data_duplicate",
                "category_label": "跨论文参考条目文本完全相同的共享来源重复",
                "rationale": (
                    "同一参考文献条目文本逐字出现在多个论文的 References 中；"
                    "更可能是共享参考文献来源/模板或数据准备重复，不代表跨论文实体应自动合并。"
                ),
                "handling": "REGISTER_ONLY_PENDING_HUMAN_REVIEW",
                "auto_merged": False,
                "auto_deleted": False,
                "suggested_human_question": (
                    "请确认跨论文完全相同的 References 条目是否来自共享参考文献数据源；"
                    "各论文内部 CITED 实体保持独立，不自动跨论文合并。"
                ),
                "human_decision": None,
                "machine_verified": False,
                "entries": [
                    {
                        "paper_id": entry["paper_id"],
                        "relation_id": entry["relation_id"],
                        "target_entity_id": (entry.get("target_entity") or {}).get("entity_id"),
                        "target_canonical_name": (entry.get("target_entity") or {}).get("canonical_name"),
                        "citation_marker": entry.get("citation_marker"),
                        "reference_entry_location": entry.get("reference_entry_location"),
                    }
                    for entry in sorted(group_entries, key=lambda item: (item["paper_id"], item["relation_id"]))
                ],
            }
        )

    target_category_counts = Counter(group["category"] for group in target_name_groups)
    paper_pair_counts = Counter(
        "+".join(group["papers"]) for group in cross_paper_groups
    )
    return {
        "target_name_duplicate_groups": {
            "total_groups": len(target_name_groups),
            "relations_in_groups": sum(group["relation_count"] for group in target_name_groups),
            "category_counts": dict(target_category_counts),
            "items": target_name_groups,
        },
        "cross_paper_identical_reference_groups": {
            "total_groups": len(cross_paper_groups),
            "paper_pair_counts": dict(paper_pair_counts),
            "items": cross_paper_groups,
        },
        "note": (
            "所有重复组仅登记归因与人工核对问题，无确定性依据不合并/删除实体或关系；"
            "跨论文完全相同参考条目按共享数据来源重复登记，保留各论文独立 CITED 实体。"
        ),
    }


def _enrich_candidate(candidate: dict, entries_by_relation: dict[str, dict], docs_by_paper: dict[str, dict]) -> dict:
    paper_id = candidate["paper_id"]
    relation_id = candidate["relation_id"]
    entry = entries_by_relation.get(relation_id)
    reason_code = candidate.get("human_review_reason_code")
    question = (
        "目标实体名称是 DOI 字符串而非被引文献标题；请核对条目 DOI 与标题后决定是否修正实体名/别名或拒绝关系。"
        if reason_code == "target_name_is_doi"
        else "目标实体名称形似作者列表而非被引文献标题；请对照参考文献条目与正文引用，决定修正实体名/别名或拒绝关系。"
    )
    reference_text = (entry or {}).get("reference_entry") or candidate.get("citation_marker") or ""
    return {
        "paper_id": paper_id,
        "relation_id": relation_id,
        "relation_type": candidate.get("relation_type"),
        "source_entity_id": f"{paper_id}_PAPER",
        "source_paper_title": (docs_by_paper.get(paper_id) or {}).get("paper_title"),
        "target_entity_id": candidate.get("target_entity_id"),
        "target_entity": (entry or {}).get("target_entity")
        or {
            "entity_id": candidate.get("target_entity_id"),
            "canonical_name": candidate.get("target_canonical_name"),
            "entity_type": "Paper",
        },
        "target_canonical_name": candidate.get("target_canonical_name"),
        "citation_marker": candidate.get("citation_marker") or (entry or {}).get("citation_marker"),
        "citation_marker_location": (entry or {}).get("citation_marker_location"),
        "reference_entry": reference_text,
        "reference_entry_location": (entry or {}).get("reference_entry_location"),
        "evidence_page": ((entry or {}).get("reference_entry_location") or {}).get("page")
        if entry
        else None,
        "pdf_page_status": "shadow 证据 page 字段为 null；未补造 PDF 页码，使用 block_id/chunk_ids/quote_anchor 定位。",
        "human_review_reason_code": reason_code,
        "human_review_reason": candidate.get("human_review_reason"),
        "current_machine_judgment": "NEEDS_HUMAN_REVIEW（名称子串规则无法确认语义对应）",
        "semantic_review_status": "NEEDS_HUMAN_REVIEW",
        "suggested_human_question": question,
        "suggested_human_action": candidate.get("suggested_human_action"),
        "human_decision": None,
        "human_note": None,
        "machine_verified": False,
    }


def _enrich_focus_item(item: dict) -> dict:
    return {
        **item,
        "suggested_human_question": item.get("suggested_human_action"),
        "evidence_page": item.get("pdf_page"),
        "pdf_page_status": item.get("pdf_page_status"),
        "human_decision": None,
        "human_note": None,
        "machine_verified": False,
    }


def _other_review_question(category: str) -> str:
    if category == "entity_metadata_category_missing":
        return "该 Method 的 method_category 缺失并暂置 Other；请核对原文确认应补/修正的分类。"
    if category == "entity_naming_alias":
        return "该自建 Method 实体命名/中文描述/别名待核对；请对照原文确认 canonical_name、描述与别名。"
    if category == "unmapped_extraction_entry":
        return "该抽取条目未映射到实体、未建边；请核对原文条目确认应映射、补建或忽略。"
    return "请人工核对复核项描述与原文证据后给出处理决定。"


def build_review_package(
    audit_payload: dict,
    citation_classification: dict,
    red_flag_register: dict,
    duplicate_analysis: dict,
    documents: list[tuple[str, dict, str]],
    entries: list[dict],
    reconciliation: dict,
) -> dict:
    """汇总全部待人工决定事项，统一 human_decision=null，不替人判定。"""

    entries_by_relation = {entry["relation_id"]: entry for entry in entries}
    docs_by_paper = {paper_id: document for paper_id, document, _ in documents}
    focus_items = [
        _enrich_focus_item(item) for item in audit_payload.get("focus_review_items") or []
    ]
    candidates = [
        _enrich_candidate(item, entries_by_relation, docs_by_paper)
        for item in (reconciliation.get("candidates") or {}).get("items") or []
    ]
    review_items = (reconciliation.get("review_items") or {}).get("items") or []
    other_items: list[dict] = []
    for item in review_items:
        if item.get("issue_type") == "citation_matching":
            continue
        other_items.append(
            {
                **item,
                "current_machine_judgment": f"未决（{item.get('issue_type')} / {item.get('category')}）",
                "suggested_human_question": _other_review_question(str(item.get("category") or "")),
                "human_decision": None,
                "machine_verified": False,
            }
        )
    summary = {
        "needs_human_review_relations": len(focus_items),
        "candidate_relations": len(candidates),
        "name_red_flag_relations": red_flag_register["total_relations"],
        "duplicate_target_name_groups": duplicate_analysis["target_name_duplicate_groups"]["total_groups"],
        "cross_paper_identical_reference_groups": duplicate_analysis[
            "cross_paper_identical_reference_groups"
        ]["total_groups"],
        "citation_matching_review_items": citation_classification["total"],
        "other_review_items": len(other_items),
        "review_items_total": len(review_items),
        "review_items_reconciled_total": (reconciliation.get("review_items") or {}).get("total", 0),
        "human_decisions_recorded": 0,
    }
    return {
        "status": "PHASE_C_REVIEW_PACKAGE_PENDING_HUMAN_DECISION",
        "read_only": True,
        "production_import_performed": False,
        "neo4j_connected": False,
        "source_artifacts_modified": False,
        "summary": summary,
        "items": {
            "needs_human_review_relations": focus_items,
            "candidate_relations": candidates,
            "name_red_flag_relations": red_flag_register["items"],
            "duplicate_target_name_groups": duplicate_analysis["target_name_duplicate_groups"]["items"],
            "cross_paper_identical_reference_groups": duplicate_analysis[
                "cross_paper_identical_reference_groups"
            ]["items"],
            "citation_matching_review_items": citation_classification["items"],
            "other_review_items": other_items,
        },
        "note": (
            "所有项目保持 human_decision=null、machine_verified=false；机器完成的是结构/规则筛查与归因，"
            "不是语义通过或人工拒绝。shadow 原 artifact 未修改。"
        ),
    }


def run_phase_c_audit(
    shadow_dir: Path,
    papers: tuple[str, ...] = ("P001", "P002", "P003"),
    *,
    chunks: list | None = None,
    audit_payload: dict | None = None,
) -> dict:
    """执行阶段 C 只读审计，返回含 C1/C2/C3 全部记录的 payload。"""

    if audit_payload is None:
        audit_payload = run_audit(shadow_dir, papers)
    documents = _load_documents(shadow_dir)
    entries = audit_evidence_rule(documents)["entries"]
    if chunks is None:
        from src.chunking.store import load_artifacts

        chunks, _parents, _report = load_artifacts()
    chunks_by_paper: dict[str, list] = defaultdict(list)
    for chunk in chunks:
        chunks_by_paper[getattr(chunk, "paper_id", "")].append(chunk)
    rebuilt_by_paper = {
        paper_id: build_cites(paper_id, chunks_by_paper.get(paper_id, []))
        for paper_id in docs_paper_ids(documents)
    }
    citation_classification = build_citation_classification(
        documents, chunks_by_paper, rebuilt_by_paper
    )
    red_flags = build_name_red_flag_register(entries)
    duplicates = build_duplicate_analysis(entries)
    reconciliation = reconcile_review_items(documents)
    review_package = build_review_package(
        audit_payload,
        citation_classification,
        red_flags,
        duplicates,
        documents,
        entries,
        reconciliation,
    )
    return {
        "schema": 1,
        "status": "PHASE_C_AUDIT_COMPLETE_PENDING_HUMAN_DECISION",
        "scope": {
            "shadow_directory": str(shadow_dir),
            "papers_audited_all": [paper_id for paper_id, _, _ in documents],
            "review_papers": list(papers),
            "read_only": True,
            "production_import_performed": False,
            "neo4j_connected": False,
            "source_artifacts_modified": False,
        },
        "source_sha256": audit_payload.get("source_sha256", {}),
        "machine_rebuild_comparison": {
            paper_id: {
                "matched": rebuilt_by_paper[paper_id].coverage["matched"],
                "reference_entries": rebuilt_by_paper[paper_id].coverage["reference_entries"],
                "review_items": len(rebuilt_by_paper[paper_id].reviews),
                "unparseable": rebuilt_by_paper[paper_id].coverage["unparseable"],
            }
            for paper_id in docs_paper_ids(documents)
        },
        "citation_classification": citation_classification,
        "name_red_flag_register": red_flags,
        "duplicate_analysis": duplicates,
        "review_package": review_package,
    }


def docs_paper_ids(documents: list[tuple[str, dict, str]]) -> list[str]:
    return [paper_id for paper_id, _, _ in documents]


def _md_escape(value: object) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ").strip()


def render_citation_classification_markdown(payload: dict) -> str:
    classification = payload["citation_classification"]
    lines = [
        "# 阶段 C1：208 条 citation_matching 只读分类",
        "",
        f"- 状态：`{payload['status']}`",
        f"- 待分类总数：{classification['total']}",
        "- 只读：未修改 shadow/clean/extraction/人工结论，未连接 Neo4j；解析修复仅在内存复跑验证。",
        "",
        "## 类别计数",
        "",
        "| 类别代码 | 数量 | 说明 |",
        "|---|---:|---|",
    ]
    for category, label in classification["category_labels"].items():
        lines.append(
            f"| {category} | {classification['category_counts'].get(category, 0)} | {_md_escape(label)} |"
        )
    lines.extend(
        [
            "| **合计** | **{}** | — |".format(classification["total"]),
            "",
            f"- 子类型计数：`{classification['subtype_counts']}`",
            "",
            "## 逐篇类别分布",
            "",
            "| 论文 | 类别计数 |",
            "|---|---|",
        ]
    )
    for paper_id, counts in classification["by_paper"].items():
        lines.append(f"| {paper_id} | {_md_escape(counts)} |")
    lines.extend(
        [
            "",
            "## 逐条分类清单",
            "",
            "| paper | item_id | category | subtype | 相关实体 | 机器判断/修复证明 | 建议人工核对问题 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for item in classification["items"]:
        entity_text = item.get("target_canonical_name") or ",".join(item.get("related_entity_ids") or []) or "—"
        machine_check = item.get("new_machine_check") or {}
        proof = f"{item.get('reason', '')} {machine_check if machine_check else ''}"
        lines.append(
            f"| {item['paper_id']} | {item['item_id']} | {item['category']} | {item['subtype']} | "
            f"{_md_escape(entity_text)} | {_md_escape(proof)[:420]} | "
            f"{_md_escape(item['suggested_human_question'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_red_flags_markdown(payload: dict) -> str:
    register = payload["name_red_flag_register"]
    lines = [
        "# 阶段 C2：10 条机器名称红旗统一清单",
        "",
        f"- 状态：`{payload['status']}`",
        f"- 红旗关系数：{register['total_relations']}",
        f"- 分类计数：`{register['flag_counts']}`",
        "- 处理口径：仅作隔离/待审标记（ISOLATED_PENDING_HUMAN_REVIEW），不自动拒绝、不改名、不合并。",
        "",
        "| relation_id | entity_id | paper | 目标 canonical_name | 红旗 | 引用标记/条目编号 | 建议核对问题 |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in register["items"]:
        lines.append(
            f"| {item['relation_id']} | {item['entity_id']} | {item['paper_id']} | "
            f"{_md_escape(item['target_canonical_name'])} | "
            f"{','.join(item['flags'])} | "
            f"{_md_escape(item['citation_marker'])} / "
            f"{item['reference_entry_number'] if item['reference_entry_number'] is not None else '—'} | "
            f"{_md_escape(item['suggested_human_question'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_duplicates_markdown(payload: dict) -> str:
    duplicates = payload["duplicate_analysis"]
    target = duplicates["target_name_duplicate_groups"]
    cross = duplicates["cross_paper_identical_reference_groups"]
    lines = [
        "# 阶段 C2：同篇重复目标名与跨论文相同参考条目复核",
        "",
        f"- 状态：`{payload['status']}`",
        f"- 同篇重复目标名：{target['total_groups']} 组 / {target['relations_in_groups']} 条关系；"
        f"分类：`{target['category_counts']}`",
        f"- 跨论文完全相同参考条目文本：{cross['total_groups']} 组；论文对：`{cross['paper_pair_counts']}`",
        "- 处理口径：仅登记与待审，不自动合并/删除实体或关系。",
        "",
        "## 1. 同篇重复目标名（14 组）",
        "",
        "| paper | 目标名 | relations | 归因类别 | 依据 | 人工核对问题 |",
        "|---|---|---|---|---|---|",
    ]
    for group in target["items"]:
        lines.append(
            f"| {group['paper_id']} | {_md_escape(group['target_canonical_name'])} | "
            f"{','.join(group['relation_ids'])} | {group['category']}（{_md_escape(group['category_label'])}） | "
            f"{_md_escape(group['rationale'])} | {_md_escape(group['suggested_human_question'])} |"
        )
    lines.extend(
        [
            "",
            "## 2. 跨论文相同参考条目（12 组）",
            "",
            "| 论文对 | 关系/实体 | 条目文本摘要 | 处理 |",
            "|---|---|---|---|",
        ]
    )
    for group in cross["items"]:
        relations = "; ".join(
            f"{entry['paper_id']}:{entry['relation_id']}->{entry['target_entity_id']}"
            for entry in group["entries"]
        )
        lines.append(
            f"| {','.join(group['papers'])} | {_md_escape(relations)} | "
            f"{_md_escape(group['reference_text'])[:160]} | {group['category']}（仅待审，不跨论文合并） |"
        )
    lines.append("")
    return "\n".join(lines)


def render_review_package_markdown(payload: dict) -> str:
    package = payload["review_package"]
    summary = package["summary"]
    lines = [
        "# 阶段 C3：Shadow 图谱人工复核包（全量待人工决定事项）",
        "",
        f"- 状态：`{package['status']}`",
        f"- 只读：{package['read_only']}；未修改原 shadow artifact：{not package['source_artifacts_modified']}",
        f"- 已记录人工决定：{summary['human_decisions_recorded']}（全部 human_decision=null, machine_verified=false）",
        "",
        "## 汇总",
        "",
        "| 项目 | 数量 |",
        "|---|---:|",
        f"| P002 焦点 NEEDS_HUMAN_REVIEW 关系 | {summary['needs_human_review_relations']} |",
        f"| 候选关系 | {summary['candidate_relations']} |",
        f"| 10 条名称红旗关系 | {summary['name_red_flag_relations']} |",
        f"| 同篇重复目标名组 | {summary['duplicate_target_name_groups']} |",
        f"| 跨论文相同参考条目组 | {summary['cross_paper_identical_reference_groups']} |",
        f"| citation_matching review_items 分类 | {summary['citation_matching_review_items']} |",
        f"| 其他 review_items（元数据/命名/未映射） | {summary['other_review_items']} |",
        f"| review_items 合计 | {summary['review_items_total']} |",
        "",
        "## 1. P002 焦点 7 条（NEEDS_HUMAN_REVIEW）",
        "",
        "| relation_id | 目标实体 | 当前名称 | 原因 | 建议核对问题 |",
        "|---|---|---|---|---|",
    ]
    for item in package["items"]["needs_human_review_relations"]:
        lines.append(
            f"| {item['relation_id']} | {(item.get('target_entity') or {}).get('entity_id')} | "
            f"{_md_escape((item.get('target_entity') or {}).get('canonical_name'))} | "
            f"{_md_escape(item.get('human_review_reason'))} | "
            f"{_md_escape(item.get('suggested_human_question'))} |"
        )
    lines.extend(
        [
            "",
            "## 2. 73 条候选关系",
            "",
            "| paper | relation_id | 目标实体 | 当前名称 | 原因代码 | 引用标记 | 建议核对问题 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for item in package["items"]["candidate_relations"]:
        lines.append(
            f"| {item['paper_id']} | {item['relation_id']} | {item['target_entity_id']} | "
            f"{_md_escape(item.get('target_canonical_name'))} | {item.get('human_review_reason_code')} | "
            f"{_md_escape(item.get('citation_marker'))} | {_md_escape(item.get('suggested_human_question'))} |"
        )
    lines.extend(
        [
            "",
            "## 3. 10 条名称红旗（隔离/待审）",
            "",
            "| relation_id | 目标实体 | 目标名 | 红旗 | 建议核对问题 |",
            "|---|---|---|---|---|",
        ]
    )
    for item in package["items"]["name_red_flag_relations"]:
        lines.append(
            f"| {item['relation_id']} | {item['entity_id']} | "
            f"{_md_escape(item['target_canonical_name'])} | {','.join(item['flags'])} | "
            f"{_md_escape(item['suggested_human_question'])} |"
        )
    lines.extend(
        [
            "",
            "## 4. 重复目标名与跨论文相同参考条目",
            "",
            f"- 同篇重复目标名 {summary['duplicate_target_name_groups']} 组；"
            f"跨论文相同参考条目 {summary['cross_paper_identical_reference_groups']} 组。详见 "
            "`shadow_phase_c_duplicates.md`；不自动合并/删除。",
            "",
            "## 5. 208 条 citation_matching 分类摘要",
            "",
            f"- 类别计数：`{payload['citation_classification']['category_counts']}`。详见 "
            "`shadow_phase_c_citation_classification.md`。",
            "",
            "## 6. 其他 review_items（271 条：实体字段/命名/未映射）",
            "",
            "| paper | item_id | 类别 | related_entity_ids | 当前机器判断 | 建议核对问题 |",
            "|---|---|---|---|---|---|",
        ]
    )
    for item in package["items"]["other_review_items"]:
        lines.append(
            f"| {item['paper_id']} | {item['item_id']} | {item['category']} | "
            f"{','.join(item.get('related_entity_ids') or []) or '—'} | "
            f"{_md_escape(item.get('description'))[:160]} | "
            f"{_md_escape(item.get('suggested_human_question'))} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_phase_c_outputs(payload: dict, logs_dir: Path) -> dict[str, Path]:
    logs_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "citation_json": logs_dir / "shadow_phase_c_citation_classification.json",
        "citation_md": logs_dir / "shadow_phase_c_citation_classification.md",
        "red_flags_json": logs_dir / "shadow_phase_c_name_red_flags.json",
        "red_flags_md": logs_dir / "shadow_phase_c_name_red_flags.md",
        "duplicates_json": logs_dir / "shadow_phase_c_duplicates.json",
        "duplicates_md": logs_dir / "shadow_phase_c_duplicates.md",
        "package_json": logs_dir / "shadow_phase_c_review_package.json",
        "package_md": logs_dir / "shadow_phase_c_review_package.md",
    }
    paths["citation_json"].write_text(
        json.dumps(
            {
                "schema": payload["schema"],
                "status": payload["status"],
                "scope": payload["scope"],
                "source_sha256": payload["source_sha256"],
                "citation_classification": payload["citation_classification"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    paths["citation_md"].write_text(
        render_citation_classification_markdown(payload), encoding="utf-8"
    )
    paths["red_flags_json"].write_text(
        json.dumps(
            {
                "schema": payload["schema"],
                "status": payload["status"],
                "scope": payload["scope"],
                "source_sha256": payload["source_sha256"],
                "name_red_flag_register": payload["name_red_flag_register"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    paths["red_flags_md"].write_text(render_red_flags_markdown(payload), encoding="utf-8")
    paths["duplicates_json"].write_text(
        json.dumps(
            {
                "schema": payload["schema"],
                "status": payload["status"],
                "scope": payload["scope"],
                "source_sha256": payload["source_sha256"],
                "duplicate_analysis": payload["duplicate_analysis"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    paths["duplicates_md"].write_text(render_duplicates_markdown(payload), encoding="utf-8")
    paths["package_json"].write_text(
        json.dumps(
            {
                "schema": payload["schema"],
                "status": payload["status"],
                "scope": payload["scope"],
                "source_sha256": payload["source_sha256"],
                "machine_rebuild_comparison": payload["machine_rebuild_comparison"],
                "review_package": payload["review_package"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    paths["package_md"].write_text(render_review_package_markdown(payload), encoding="utf-8")
    return paths
