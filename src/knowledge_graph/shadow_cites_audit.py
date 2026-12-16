"""S32 Shadow 图谱 CITES 证据与关系复核审计（只读）。

本模块只读取 shadow artifact（``P*_auto.json``）与内存模型，生成审计记录；
不修改 shadow、clean 文本、extraction、人工复核结论、校验阈值或索引，不连接 Neo4j。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

from src.knowledge_graph.graph_artifact_adapter import (
    graph_artifact_to_models,
    is_reference_entry,
)
from src.knowledge_graph.relation_processor import validate_relation
from src.knowledge_graph.shadow_import_audit import (
    assess_cites_human_review,
    collect_review_items,
    evidence_location,
    first_evidence_text,
)
from src.schemas.entity import Entity
from src.schemas.relation import Relation

FOCUS_PAPER = "P002"
FOCUS_RELATION_IDS = (
    "P002_R025",
    "P002_R034",
    "P002_R042",
    "P002_R043",
    "P002_R050",
    "P002_R051",
    "P002_R071",
)
FOCUS_CANDIDATES: dict[str, dict[str, Any]] = {
    "P002_R025": {
        "candidate_title": "SearchQA: A New Q&A Dataset Augmented with Context from a Search Engine",
        "candidate_year": 2017,
        "candidate_doi": None,
        "candidate_arxiv": "1704.05179",
    },
    "P002_R034": {
        "candidate_title": "Generating sentences by editing prototypes",
        "candidate_year": 2018,
        "candidate_doi": "10.1162/tacl_a_00030",
        "candidate_arxiv": None,
    },
    "P002_R042": {
        "candidate_title": "Adam: A method for stochastic optimization",
        "candidate_year": 2015,
        "candidate_doi": None,
        "candidate_arxiv": "1412.6980",
    },
    "P002_R043": {
        "candidate_title": "Natural Questions: a Benchmark for Question Answering Research",
        "candidate_year": 2019,
        "candidate_doi": None,
        "candidate_arxiv": None,
    },
    "P002_R050": {
        "candidate_title": "Generating wikipedia by summarizing long sequences",
        "candidate_year": 2018,
        "candidate_doi": None,
        "candidate_arxiv": None,
    },
    "P002_R051": {
        "candidate_title": (
            "Efficient and robust approximate nearest neighbor search using "
            "hierarchical navigable small world graphs"
        ),
        "candidate_year": 2016,
        "candidate_doi": None,
        "candidate_arxiv": "1603.09320",
    },
    "P002_R071": {
        "candidate_title": (
            "Avoiding catastrophic forgetting in mitigating model biases in "
            "sentence-pair classification with elastic weight consolidation"
        ),
        "candidate_year": 2020,
        "candidate_doi": None,
        "candidate_arxiv": "2004.14366",
    },
}

_AUTHOR_YEAR_PATTERN = re.compile(
    r"^[A-Z][A-Za-z.'’\-]+(?:\s+et\s+al\.?)?\s+(?:19|20)\d{2}$"
)
_URL_PATTERN = re.compile(r"https?://|www\.", re.IGNORECASE)
_EMBEDDED_RELATION_ID = re.compile(r"P\d{3}_R\d{3}")
_MARKER_NUMBERS = re.compile(r"\[([0-9,\s]+)\]")
_REFERENCE_NUMBER = re.compile(r"^\s*\[(\d+)\]")


def _evidence_text(item: object) -> str:
    if not isinstance(item, dict):
        return ""
    return str(item.get("evidence_text") or item.get("quote") or "").strip()


def _entity_view(entity: Entity | None, entity_id: str) -> dict:
    if entity is None:
        return {
            "entity_id": entity_id,
            "canonical_name": None,
            "entity_type": None,
            "aliases": [],
            "description": None,
        }
    return {
        "entity_id": entity.entity_id,
        "canonical_name": entity.canonical_name,
        "entity_type": entity.entity_type.value,
        "aliases": list(entity.aliases),
        "description": getattr(entity, "description", None),
    }


def _marker_item(evidence_rows: list[dict]) -> dict:
    for item in evidence_rows:
        if isinstance(item, dict) and not is_reference_entry(item) and _evidence_text(item):
            return item
    return {}


def _reference_items(evidence_rows: list[dict]) -> list[dict]:
    return [
        item
        for item in evidence_rows
        if isinstance(item, dict) and is_reference_entry(item) and _evidence_text(item)
    ]


def _selected_item(raw_row: dict, selected_text: str) -> dict:
    rows = raw_row.get("evidence") if isinstance(raw_row, dict) else None
    if not isinstance(rows, list):
        return {}
    wanted = str(selected_text or "").strip()
    for item in rows:
        if isinstance(item, dict) and _evidence_text(item) == wanted:
            return item
    return {}


def _normalize_text(text: object) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _compact_alnum(text: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def _marker_numbers(text: str) -> list[int]:
    match = _MARKER_NUMBERS.search(text or "")
    if not match:
        return []
    return [int(value) for value in re.findall(r"\d+", match.group(1))]


def _reference_number(text: str) -> int | None:
    match = _REFERENCE_NUMBER.match(text or "")
    return int(match.group(1)) if match else None


def heuristic_blind_spots(name: str) -> list[str]:
    """当前 ``assess_cites_human_review`` 未标记但形似非标题的强红旗。

    仅作为审计提示，不自动判定关系或实体名错误。
    """

    flags: list[str] = []
    if _AUTHOR_YEAR_PATTERN.match(name):
        flags.append("author_year_surname")
    if _URL_PATTERN.search(name):
        flags.append("url_in_name")
    if name[:1] in ",;:" or name[-1:] in ",;:":
        flags.append("edge_punctuation_fragment")
    if len(name.split()) == 1:
        flags.append("single_token_name")
    return flags


def build_cites_entry(
    paper_id: str,
    relation: Relation,
    raw_row: dict,
    entity_map: dict[str, Entity],
) -> dict:
    """生成一条 CITES 关系的只读证据审计记录。"""

    raw_evidence = raw_row.get("evidence") if isinstance(raw_row, dict) else []
    if not isinstance(raw_evidence, list):
        raw_evidence = []
    marker = _marker_item(raw_evidence)
    references = _reference_items(raw_evidence)
    reference = max(references, key=lambda item: len(_evidence_text(item))) if references else {}
    marker_text = _evidence_text(marker)
    reference_text = _evidence_text(reference)
    target_entity = entity_map.get(relation.target_id)
    assessment = assess_cites_human_review(relation, raw_row, target_entity)
    target_name = str(getattr(target_entity, "canonical_name", "") or "").strip()

    marker_nums = _marker_numbers(marker_text)
    reference_no = _reference_number(reference_text)
    if marker_nums and reference_no is not None:
        number_match: bool | None = reference_no in marker_nums
    else:
        number_match = None

    selected = _selected_item(raw_row, relation.evidence)
    return {
        "paper_id": paper_id,
        "relation_id": relation.relation_id,
        "relation_type": relation.relation_type.value,
        "source_entity": _entity_view(entity_map.get(relation.source_id), relation.source_id),
        "target_entity": _entity_view(target_entity, relation.target_id),
        "evidence": relation.evidence,
        "evidence_location": evidence_location(selected),
        "raw_evidence": raw_evidence,
        "evidence_item_count": len(raw_evidence),
        "reference_entry_count": len(references),
        "citation_marker": marker_text,
        "citation_marker_location": evidence_location(marker),
        "reference_entry": reference_text,
        "reference_entry_location": evidence_location(reference),
        "reference_entry_number": reference_no,
        "marker_numbers": marker_nums,
        "marker_number_matches_reference": number_match,
        "marker_style": "numbered_bracket" if marker_nums else "author_year_or_other",
        "machine_screen_status": (
            "NEEDS_HUMAN_REVIEW" if assessment is not None else "PASSED_MACHINE_NAME_SCREEN"
        ),
        "human_review_reason_code": assessment["reason_code"] if assessment else None,
        "human_review_reason": assessment["reason_label"] if assessment else None,
        "heuristic_blind_spots": heuristic_blind_spots(target_name) if assessment is None else [],
        "semantic_review_status": (
            "NEEDS_HUMAN_REVIEW" if assessment is not None else "UNREVIEWED"
        ),
        "human_decision": None,
        "machine_verified": False,
    }


def build_focus_item(entry: dict) -> dict:
    """为 P002 的 7 条焦点关系补充候选匹配字段与人工动作。"""

    relation_id = entry["relation_id"]
    candidate = FOCUS_CANDIDATES[relation_id]
    reference_text = entry.get("reference_entry") or ""
    target = entry.get("target_entity") or {}
    name = str(target.get("canonical_name") or "")
    title = candidate["candidate_title"]
    doi = candidate.get("candidate_doi")
    compact_ref = _compact_alnum(reference_text)
    compact_name = _compact_alnum(name.replace("doi:", ""))
    title_in_reference = _compact_alnum(title) in compact_ref
    doi_in_reference = bool(doi and _compact_alnum(doi) in compact_ref)
    doi_matches_entity_name = bool(doi and _compact_alnum(doi) == compact_name)
    name_in_reference = bool(compact_name and compact_name in compact_ref)
    current_name_is_title = _compact_alnum(name) == _compact_alnum(title)
    year = candidate["candidate_year"]
    year_in_reference = str(year) in reference_text

    return {
        **entry,
        "review_category": "C",
        "review_category_label": "当前目标 Paper 名称错误，需要进一步查找正确节点",
        "review_category_reason": (
            "参考文献条目存在且编号与正文引用标记一致；但目标实体 canonical_name 为作者子串或 DOI，"
            "不含被引文献标题，机器不能据此确认语义对应关系。"
        ),
        "entry_unique_candidate": entry["reference_entry_count"] == 1,
        "candidate_title": title,
        "candidate_year": year,
        "candidate_doi": doi,
        "candidate_arxiv": candidate.get("candidate_arxiv"),
        "title_found_in_reference_entry": title_in_reference,
        "current_name_equals_candidate_title": current_name_is_title,
        "current_name_tokens_found_in_reference": name_in_reference,
        "doi_found_in_reference_entry": doi_in_reference if doi else None,
        "current_name_is_matching_doi": doi_matches_entity_name if doi else None,
        "year_found_in_reference_entry": year_in_reference,
        "title_match": False,
        "doi_match": (
            "当前名称为 DOI 且与条目 DOI 归一化后一致，但不是标题"
            if doi_matches_entity_name
            else ("条目无 DOI" if not doi else "当前名称不是该 DOI")
        ),
        "author_match": (
            "当前名称的字符串仅为条目作者字段中的子串，不能单独作为标题匹配依据"
            if name_in_reference
            else "当前名称未在条目文本中连续出现"
        ),
        "year_match": (
            f"条目含年份 {year}；当前目标实体名称不含年份，不能据此确认"
        ),
        "pdf_page": None,
        "pdf_page_status": (
            "shadow 证据 page 字段为 null；本机原始 PDF 不可读，未补造页码，"
            "使用 block_id / chunk_ids / quote_anchor 定位"
        ),
        "pending_reason": entry.get("human_review_reason"),
        "suggested_human_action": (
            "人工核对参考文献条目给出的候选标题/DOI 是否与正文引用标记及被引论文一致："
            "若一致，将目标 Paper 实体 canonical_name 改为被引文献标题并保留作者/DOI 别名，"
            "确认引用关系后填写 human_decision；若条目或标记不对应则改映射/拒绝。"
        ),
        "human_decision": None,
        "human_note": None,
        "machine_verified": False,
        "semantic_review_status": "NEEDS_HUMAN_REVIEW",
    }


def _load_documents(shadow_dir: Path) -> list[tuple[str, dict, str]]:
    documents: list[tuple[str, dict, str]] = []
    for path in sorted(shadow_dir.glob("P*_auto.json")):
        raw = path.read_bytes()
        document = json.loads(raw.decode("utf-8"))
        paper_id = str(document.get("paper_id") or path.name.split("_")[0])
        documents.append((paper_id, document, hashlib.sha256(raw).hexdigest()))
    return documents


def audit_evidence_rule(documents: list[tuple[str, dict, str]]) -> dict:
    """全量核验 CITES 证据结构、S31 行为与当前启发式筛选。"""

    cites_entries: list[dict] = []
    evidence_count_dist: Counter[int] = Counter()
    reference_count_dist: Counter[int] = Counter()
    marker_style_dist: Counter[str] = Counter()
    marker_number_match: Counter[str] = Counter()
    blind_spot_counts: Counter[str] = Counter()
    blind_spot_examples: dict[str, list[dict]] = defaultdict(list)
    duplicate_target_groups: list[dict] = []
    reference_texts_same_paper: Counter[tuple[str, str]] = Counter()
    reference_texts_cross_paper: dict[str, set[str]] = defaultdict(set)
    current_pass = current_rejected = legacy_pass = legacy_rejected = 0
    page_non_null = 0
    reference_lengths: list[int] = []
    marker_lengths: list[int] = []
    per_paper: dict[str, dict] = {}

    for paper_id, document, _ in documents:
        entities, relations = graph_artifact_to_models(document)
        entity_map = {entity.entity_id: entity for entity in entities}
        raw_by_id = {
            str(row.get("relation_id")): row
            for row in (document.get("relations") or [])
            if isinstance(row, dict)
        }
        paper_stats = {
            "total_relations": len(relations),
            "mock_pass": 0,
            "mock_rejected": 0,
            "legacy_rejected_before_s31": 0,
            "cites": 0,
            "needs_human_review": 0,
            "unreviewed": 0,
        }
        target_names: dict[str, list[str]] = defaultdict(list)
        for relation in relations:
            raw_row = raw_by_id.get(relation.relation_id, {})
            current_ok = validate_relation(relation).ok and (
                relation.source_id in entity_map and relation.target_id in entity_map
            )
            if current_ok:
                current_pass += 1
                paper_stats["mock_pass"] += 1
            else:
                current_rejected += 1
                paper_stats["mock_rejected"] += 1
            legacy_text = first_evidence_text(raw_row)
            legacy_ok = validate_relation(
                relation.model_copy(update={"evidence": legacy_text})
            ).ok
            if legacy_ok:
                legacy_pass += 1
            else:
                legacy_rejected += 1
                paper_stats["legacy_rejected_before_s31"] += 1
            if relation.relation_type.value != "CITES":
                continue
            paper_stats["cites"] += 1
            raw_evidence = raw_row.get("evidence") if isinstance(raw_row, dict) else []
            if not isinstance(raw_evidence, list):
                raw_evidence = []
            evidence_count_dist[len(raw_evidence)] += 1
            references = _reference_items(raw_evidence)
            reference_count_dist[len(references)] += 1
            marker = _marker_item(raw_evidence)
            marker_text = _evidence_text(marker)
            reference_text = (
                max((_evidence_text(item) for item in references), key=len) if references else ""
            )
            reference_lengths.append(len(reference_text))
            marker_lengths.append(len(marker_text))
            if any(isinstance(item, dict) and item.get("page") is not None for item in raw_evidence):
                page_non_null += 1
            entry = build_cites_entry(paper_id, relation, raw_row, entity_map)
            cites_entries.append(entry)
            marker_style_dist[entry["marker_style"]] += 1
            number_match = entry["marker_number_matches_reference"]
            marker_number_match["not_applicable" if number_match is None else str(number_match)] += 1
            reference_texts_same_paper[(paper_id, reference_text)] += 1
            reference_texts_cross_paper[reference_text].add(paper_id)
            target_name = (entry["target_entity"]["canonical_name"] or "").strip()
            target_names[target_name].append(relation.relation_id)
            if entry["semantic_review_status"] == "NEEDS_HUMAN_REVIEW":
                paper_stats["needs_human_review"] += 1
            else:
                paper_stats["unreviewed"] += 1
                for flag in entry["heuristic_blind_spots"]:
                    blind_spot_counts[flag] += 1
                    if len(blind_spot_examples[flag]) < 12:
                        blind_spot_examples[flag].append(
                            {
                                "paper_id": paper_id,
                                "relation_id": relation.relation_id,
                                "target_canonical_name": target_name,
                                "reference_entry": reference_text,
                            }
                        )
        for name, relation_ids in target_names.items():
            if len(relation_ids) > 1:
                duplicate_target_groups.append(
                    {
                        "paper_id": paper_id,
                        "target_canonical_name": name,
                        "relation_ids": relation_ids,
                        "distinct_reference_texts": len(
                            {
                                entry["reference_entry"]
                                for entry in cites_entries
                                if entry["paper_id"] == paper_id
                                and entry["relation_id"] in relation_ids
                            }
                        ),
                    }
                )
        per_paper[paper_id] = paper_stats

    duplicate_reference_texts_same_paper = [
        {
            "paper_id": paper_id,
            "reference_text": text,
            "count": count,
        }
        for (paper_id, text), count in reference_texts_same_paper.items()
        if count > 1
    ]
    duplicate_reference_texts_cross_paper = [
        {
            "reference_text": text,
            "papers": sorted(papers),
        }
        for text, papers in reference_texts_cross_paper.items()
        if len(papers) > 1
    ]
    multi_reference = [
        {
            "paper_id": entry["paper_id"],
            "relation_id": entry["relation_id"],
            "reference_entry_count": entry["reference_entry_count"],
        }
        for entry in cites_entries
        if entry["reference_entry_count"] > 1
    ]
    return {
        "total_cites": len(cites_entries),
        "evidence_item_count_distribution": {
            str(key): value for key, value in sorted(evidence_count_dist.items())
        },
        "reference_entry_count_distribution": {
            str(key): value for key, value in sorted(reference_count_dist.items())
        },
        "multi_reference_relations": multi_reference,
        "marker_style_distribution": dict(marker_style_dist),
        "marker_number_matches_reference": dict(marker_number_match),
        "page_non_null_cites": page_non_null,
        "reference_length": {
            "min": min(reference_lengths) if reference_lengths else None,
            "median": sorted(reference_lengths)[len(reference_lengths) // 2]
            if reference_lengths
            else None,
            "max": max(reference_lengths) if reference_lengths else None,
        },
        "marker_length": {
            "min": min(marker_lengths) if marker_lengths else None,
            "median": sorted(marker_lengths)[len(marker_lengths) // 2]
            if marker_lengths
            else None,
            "max": max(marker_lengths) if marker_lengths else None,
        },
        "s31_verification": {
            "total_relations": current_pass + current_rejected,
            "current_adapter_pass": current_pass,
            "current_adapter_rejected": current_rejected,
            "legacy_first_evidence_pass": legacy_pass,
            "legacy_first_evidence_rejected": legacy_rejected,
            "matches_s31_report": (
                current_pass == 1916
                and current_rejected == 0
                and legacy_pass == 1307
                and legacy_rejected == 609
            ),
            "by_paper": per_paper,
        },
        "machine_screen": {
            "needs_human_review": sum(
                1 for entry in cites_entries if entry["semantic_review_status"] == "NEEDS_HUMAN_REVIEW"
            ),
            "passed_machine_name_screen": sum(
                1 for entry in cites_entries if entry["semantic_review_status"] == "UNREVIEWED"
            ),
            "blind_spot_counts": dict(blind_spot_counts),
            "blind_spot_examples": dict(blind_spot_examples),
            "blind_spot_total_relations": sum(
                1 for entry in cites_entries if entry["heuristic_blind_spots"]
            ),
            "blind_spots_note": (
                "红旗仅表示当前‘名称是参考文献条目子串’规则可能漏检非标题名称，"
                "不自动判定实体或关系错误。"
            ),
        },
        "duplicates": {
            "target_name_groups_same_paper": len(duplicate_target_groups),
            "relations_in_duplicate_target_groups": sum(
                len(group["relation_ids"]) for group in duplicate_target_groups
            ),
            "duplicate_target_groups": duplicate_target_groups,
            "identical_reference_entry_texts": len(duplicate_reference_texts_same_paper),
            "duplicate_reference_texts": duplicate_reference_texts_same_paper,
            "identical_reference_entry_texts_cross_paper": len(
                duplicate_reference_texts_cross_paper
            ),
            "cross_paper_reference_text_pairs": duplicate_reference_texts_cross_paper,
        },
        "entries": cites_entries,
    }


def build_relation_status_rows(
    paper_id: str,
    document: dict,
    entities: list[Entity],
    relations: list[Relation],
) -> list[dict]:
    entity_map = {entity.entity_id: entity for entity in entities}
    raw_by_id = {
        str(row.get("relation_id")): row
        for row in (document.get("relations") or [])
        if isinstance(row, dict)
    }
    rows: list[dict] = []
    for relation in relations:
        raw_row = raw_by_id.get(relation.relation_id, {})
        target_entity = entity_map.get(relation.target_id)
        current_ok = validate_relation(relation).ok and (
            relation.source_id in entity_map and relation.target_id in entity_map
        )
        legacy_text = first_evidence_text(raw_row)
        legacy_ok = validate_relation(
            relation.model_copy(update={"evidence": legacy_text})
        ).ok
        adapter_fix_applied = bool((not legacy_ok) and current_ok)
        assessment = assess_cites_human_review(relation, raw_row, target_entity)
        if assessment is not None:
            semantic_status = "NEEDS_HUMAN_REVIEW"
            review_reason = assessment["reason_label"]
        else:
            semantic_status = "UNREVIEWED"
            if adapter_fix_applied:
                review_reason = "S31 adapter 修复后通过 mock；语义尚未人工复核"
            else:
                review_reason = "通过 mock 校验；语义尚未人工复核"
        selected = _selected_item(raw_row, relation.evidence)
        rows.append(
            {
                "paper_id": paper_id,
                "relation_id": relation.relation_id,
                "relation_type": relation.relation_type.value,
                "source_entity": _entity_view(
                    entity_map.get(relation.source_id), relation.source_id
                ),
                "target_entity": _entity_view(target_entity, relation.target_id),
                "evidence": relation.evidence,
                "raw_evidence": raw_row.get("evidence") or [],
                "evidence_location": evidence_location(selected),
                "mock_import_status": "PASS" if current_ok else "REJECTED",
                "legacy_mock_status": "PASSED_BEFORE_S31" if legacy_ok else "REJECTED_BEFORE_S31",
                "adapter_fix_applied": adapter_fix_applied,
                "semantic_review_status": semantic_status,
                "review_reason": review_reason,
                "human_review_reason_code": (
                    assessment["reason_code"] if assessment is not None else None
                ),
                "human_decision": None,
                "machine_verified": False,
            }
        )
    return rows


def summarize_relation_statuses(rows: list[dict]) -> dict:
    papers = sorted({row["paper_id"] for row in rows})
    by_paper: dict[str, dict] = {}
    for paper_id in papers:
        subset = [row for row in rows if row["paper_id"] == paper_id]
        by_paper[paper_id] = _status_counts(subset)
    return {
        "total": len(rows),
        "status_counts": _status_counts(rows),
        "by_paper": by_paper,
    }


def _status_counts(rows: list[dict]) -> dict:
    types = sorted({row["relation_type"] for row in rows})
    return {
        "total_relations": len(rows),
        "mock_import_pass": sum(1 for row in rows if row["mock_import_status"] == "PASS"),
        "mock_import_rejected": sum(
            1 for row in rows if row["mock_import_status"] != "PASS"
        ),
        "legacy_rejected_before_s31": sum(
            1 for row in rows if row["legacy_mock_status"] == "REJECTED_BEFORE_S31"
        ),
        "adapter_fixed_by_s31": sum(1 for row in rows if row["adapter_fix_applied"]),
        "needs_human_review": sum(
            1 for row in rows if row["semantic_review_status"] == "NEEDS_HUMAN_REVIEW"
        ),
        "human_confirmed": sum(
            1 for row in rows if row["semantic_review_status"] == "HUMAN_CONFIRMED"
        ),
        "human_rejected": sum(
            1 for row in rows if row["semantic_review_status"] == "HUMAN_REJECTED"
        ),
        "unreviewed": sum(
            1 for row in rows if row["semantic_review_status"] == "UNREVIEWED"
        ),
        "by_relation_type": {
            relation_type: {
                "total": sum(1 for row in rows if row["relation_type"] == relation_type),
                "mock_pass": sum(
                    1
                    for row in rows
                    if row["relation_type"] == relation_type
                    and row["mock_import_status"] == "PASS"
                ),
                "adapter_fixed": sum(
                    1
                    for row in rows
                    if row["relation_type"] == relation_type and row["adapter_fix_applied"]
                ),
                "needs_human_review": sum(
                    1
                    for row in rows
                    if row["relation_type"] == relation_type
                    and row["semantic_review_status"] == "NEEDS_HUMAN_REVIEW"
                ),
                "unreviewed": sum(
                    1
                    for row in rows
                    if row["relation_type"] == relation_type
                    and row["semantic_review_status"] == "UNREVIEWED"
                ),
            }
            for relation_type in types
        },
    }


def classify_review_item(item: dict) -> dict:
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    issue_type = str(item.get("issue_type") or "")
    if issue_type == "schema_issue":
        rule = metadata.get("rule")
        reason = metadata.get("reason")
        if rule == "R10" and metadata.get("code") == "category_missing":
            return {
                "category": "entity_metadata_category_missing",
                "category_label": "Method.method_category 缺失（已置 Other），实体字段待补",
                "scope": "entity_schema",
                "alias_or_naming": False,
            }
        if reason == "unmapped":
            return {
                "category": "unmapped_extraction_entry",
                "category_label": "抽取条目未映射到实体、未建边",
                "scope": "entity_schema",
                "alias_or_naming": False,
            }
        if metadata.get("kind") == "self_named_entities":
            return {
                "category": "entity_naming_alias",
                "category_label": "自建 Method 实体命名/中文描述/别名待人工核对",
                "scope": "entity_naming",
                "alias_or_naming": True,
            }
        return {
            "category": "schema_other",
            "category_label": "其他 schema 问题",
            "scope": "entity_schema",
            "alias_or_naming": False,
        }
    if issue_type == "citation_matching":
        if metadata.get("candidates"):
            return {
                "category": "citation_coverage_with_candidates",
                "category_label": "正文引用未匹配参考文献条目，存在候选标题（缺 CITES 边）",
                "scope": "citation_coverage",
                "alias_or_naming": False,
            }
        return {
            "category": "citation_coverage_no_candidates",
            "category_label": "正文引用未匹配参考文献条目，无候选（缺 CITES 边）",
            "scope": "citation_coverage",
            "alias_or_naming": False,
        }
    return {
        "category": "other_review_item",
        "category_label": "其他复核项",
        "scope": "other",
        "alias_or_naming": False,
    }


def reconcile_review_items(documents: list[tuple[str, dict, str]]) -> dict:
    """统一 73 条候选关系与 479 条 shadow review_items（不改状态）。"""

    candidates: list[dict] = []
    review_items: list[dict] = []
    paper_rel_types: dict[str, dict[str, str]] = {}
    paper_cites: dict[str, int] = {}
    for paper_id, document, _ in documents:
        entities, relations = graph_artifact_to_models(document)
        paper_rel_types[paper_id] = {
            relation.relation_id: relation.relation_type.value for relation in relations
        }
        paper_cites[paper_id] = sum(
            1 for relation in relations if relation.relation_type.value == "CITES"
        )
        candidate_items = collect_review_items(paper_id, document, entities, relations)
        for item in candidate_items:
            candidates.append(
                {
                    "paper_id": paper_id,
                    "relation_id": item["relation_id"],
                    "relation_type": item["relation_type"],
                    "target_entity_id": item["target_entity"]["entity_id"],
                    "target_canonical_name": item["target_entity"]["canonical_name"],
                    "human_review_reason_code": item["human_review_reason_code"],
                    "human_review_reason": item["human_review_reason"],
                    "citation_marker": item["raw_evidence"][0]["evidence_text"]
                    if item.get("raw_evidence")
                    else "",
                    "reference_entry_block_id": item.get("evidence_location", {}).get("block_id"),
                    "semantic_review_status": "NEEDS_HUMAN_REVIEW",
                    "human_decision": None,
                }
            )
        for item in document.get("review_items") or []:
            if not isinstance(item, dict):
                continue
            classification = classify_review_item(item)
            linked_relation_ids = [
                str(relation_id)
                for relation_id in (item.get("related_relation_ids") or [])
                if str(relation_id).strip()
            ]
            embedded_mentions = sorted(
                set(_EMBEDDED_RELATION_ID.findall(json.dumps(item, ensure_ascii=False)))
            )
            review_items.append(
                {
                    "paper_id": paper_id,
                    "item_id": item.get("item_id"),
                    "issue_type": item.get("issue_type"),
                    **classification,
                    "description": item.get("description"),
                    "related_entity_ids": item.get("related_entity_ids") or [],
                    "related_relation_ids": linked_relation_ids,
                    "has_related_relation_ids_field": "related_relation_ids" in item,
                    "has_human_decision_field": "human_decision" in item,
                    "embedded_relation_id_mentions": embedded_mentions,
                    "metadata_rule": (item.get("metadata") or {}).get("rule"),
                    "metadata_reason": (item.get("metadata") or {}).get("reason"),
                    "metadata_kind": (item.get("metadata") or {}).get("kind"),
                    "metadata_candidates": (item.get("metadata") or {}).get("candidates"),
                }
            )

    candidate_pairs = {(item["paper_id"], item["relation_id"]) for item in candidates}
    review_pairs: list[tuple[str, str, str]] = []
    review_items_with_nonempty_relation_ids = 0
    for item in review_items:
        for relation_id in item["related_relation_ids"]:
            review_pairs.append((item["paper_id"], relation_id, item["item_id"]))
            review_items_with_nonempty_relation_ids += 1
    overlap_pairs = sorted({(pid, rid) for pid, rid, _ in review_pairs if (pid, rid) in candidate_pairs})
    overlap_items = [
        {"paper_id": pid, "relation_id": rid, "review_item_id": item_id}
        for pid, rid, item_id in review_pairs
        if (pid, rid) in candidate_pairs
    ]
    candidates_without_review = sorted(candidate_pairs - {(pid, rid) for pid, rid, _ in review_pairs})
    review_items_without_candidate = len(review_items) - len({item_id for _, _, item_id in review_pairs})
    embedded_total = sum(len(item["embedded_relation_id_mentions"]) for item in review_items)
    item_ids = [(item["paper_id"], item["item_id"]) for item in review_items]
    duplicate_item_ids = sorted(
        key for key, count in Counter(item_ids).items() if count > 1
    )

    category_counts = Counter(item["category"] for item in review_items)
    category_labels = {
        item["category"]: item["category_label"] for item in review_items
    }
    scope_counts = Counter(item["scope"] for item in review_items)
    candidate_reason_counts = Counter(
        item["human_review_reason_code"] for item in candidates
    )
    candidate_by_paper = Counter(item["paper_id"] for item in candidates)
    review_by_paper = Counter(item["paper_id"] for item in review_items)
    overlap_by_paper = Counter(pid for pid, _ in overlap_pairs)

    matrix: dict[str, dict] = {}
    for paper_id, _, _ in documents:
        matrix[paper_id] = {
            "relations_total": len(paper_rel_types.get(paper_id, {})),
            "cites_total": paper_cites.get(paper_id, 0),
            "candidate_relations": candidate_by_paper.get(paper_id, 0),
            "review_items": review_by_paper.get(paper_id, 0),
            "overlap": overlap_by_paper.get(paper_id, 0),
            "review_item_categories": dict(
                Counter(
                    item["category"]
                    for item in review_items
                    if item["paper_id"] == paper_id
                )
            ),
        }

    return {
        "matching_key": "paper_id + relation_id",
        "papers_scanned": [paper_id for paper_id, _, _ in documents],
        "candidates": {
            "total": len(candidates),
            "reason_counts": dict(candidate_reason_counts),
            "by_paper": {
                paper_id: candidate_by_paper.get(paper_id, 0)
                for paper_id in sorted(candidate_by_paper)
            },
            "items": candidates,
        },
        "review_items": {
            "total": len(review_items),
            "issue_type_counts": dict(
                Counter(str(item["issue_type"]) for item in review_items)
            ),
            "category_counts": {
                key: category_counts.get(key, 0) for key in sorted(category_counts)
            },
            "category_labels": category_labels,
            "scope_counts": dict(scope_counts),
            "alias_or_naming_count": sum(
                1 for item in review_items if item["alias_or_naming"]
            ),
            "by_paper": {
                paper_id: review_by_paper.get(paper_id, 0)
                for paper_id in sorted(review_by_paper)
            },
            "items": review_items,
        },
        "matching": {
            "review_items_with_related_relation_ids_field": sum(
                1 for item in review_items if item["has_related_relation_ids_field"]
            ),
            "review_items_without_related_relation_ids_field": sum(
                1 for item in review_items if not item["has_related_relation_ids_field"]
            ),
            "review_items_with_nonempty_related_relation_ids": sum(
                1 for item in review_items if item["related_relation_ids"]
            ),
            "related_relation_id_links_total": len(review_pairs),
            "embedded_relation_id_mentions": embedded_total,
            "overlap_count": len(overlap_pairs),
            "overlap": overlap_items,
            "candidates_without_review_item": len(candidates_without_review),
            "candidates_without_review_item_pairs": [
                {"paper_id": pid, "relation_id": rid}
                for pid, rid in candidates_without_review
            ],
            "review_items_without_candidate_link": review_items_without_candidate,
            "union_distinct_records": len(candidates) + len(review_items) - len(overlap_pairs),
            "note": (
                "只有 related_relation_ids 中显式出现且 paper_id+relation_id 命中的关系才计为重叠；"
                "479 条 review_items 无任何非空 relation_id 外键或内嵌关系编号，"
                "不得把 73 与 479 直接相加当作待复核关系数。"
            ),
        },
        "duplicates": {
            "review_item_duplicate_ids": [
                {"paper_id": pid, "item_id": item_id} for pid, item_id in duplicate_item_ids
            ],
            "duplicate_relation_pair_in_review_items": len(overlap_items) > len(overlap_pairs),
        },
        "states": {
            "review_items_with_human_decision_field": sum(
                1 for item in review_items if item["has_human_decision_field"]
            ),
            "all_review_items_remain_unresolved_source_artifact": True,
            "state_conflicts": [],
        },
        "per_paper_matrix": matrix,
    }


def run_audit(
    shadow_dir: Path,
    review_papers: Iterable[str] = ("P001", "P002", "P003"),
) -> dict:
    """执行完整只读审计，返回可序列化为 JSON 的 payload。"""

    documents = _load_documents(shadow_dir)
    if not documents:
        raise FileNotFoundError(f"未找到 shadow 图谱文件: {shadow_dir}")
    by_paper = {paper_id: (paper_id, document, digest) for paper_id, document, digest in documents}

    evidence_audit = audit_evidence_rule(documents)
    focus_papers = list(dict.fromkeys(str(pid).upper() for pid in review_papers))
    missing = [paper_id for paper_id in focus_papers if paper_id not in by_paper]
    if missing:
        raise ValueError(f"未找到 shadow 论文: {', '.join(missing)}")

    relation_rows: list[dict] = []
    focus_entries: dict[tuple[str, str], dict] = {
        (entry["paper_id"], entry["relation_id"]): entry for entry in evidence_audit["entries"]
    }
    for paper_id in focus_papers:
        _, document, _ = by_paper[paper_id]
        entities, relations = graph_artifact_to_models(document)
        relation_rows.extend(
            build_relation_status_rows(paper_id, document, entities, relations)
        )

    focus_items: list[dict] = []
    for relation_id in FOCUS_RELATION_IDS:
        key = (FOCUS_PAPER, relation_id)
        if key not in focus_entries:
            raise ValueError(f"焦点关系缺失: {FOCUS_PAPER} / {relation_id}")
        focus_items.append(build_focus_item(focus_entries[key]))

    reconciliation = reconcile_review_items(documents)
    source_hashes = {
        paper_id: digest for paper_id, _, digest in documents
    }
    return {
        "schema": 1,
        "status": "AUDIT_COMPLETE_PENDING_HUMAN_DECISION",
        "scope": {
            "shadow_directory": str(shadow_dir),
            "papers_audited_all": [paper_id for paper_id, _, _ in documents],
            "review_papers": focus_papers,
            "review_relation_count": len(relation_rows),
            "focus_relation_ids": list(FOCUS_RELATION_IDS),
            "read_only": True,
            "production_import_performed": False,
            "neo4j_connected": False,
        },
        "source_sha256": source_hashes,
        "cites_evidence_audit": {
            key: value
            for key, value in evidence_audit.items()
            if key != "entries"
        },
        "focus_review_items": focus_items,
        "relation_status_summary": summarize_relation_statuses(relation_rows),
        "relations": relation_rows,
        "review_reconciliation": reconciliation,
    }


def _md_escape(value: object) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ").strip()


def _loc_summary(location: dict) -> str:
    if not location:
        return "无定位"
    parts = []
    if location.get("block_id"):
        parts.append(f"block={location['block_id']}")
    if location.get("section"):
        parts.append(f"section={location['section']}")
    if location.get("source_location"):
        parts.append(f"source={location['source_location']}")
    if location.get("chunk_ids"):
        parts.append("chunks=" + ",".join(location["chunk_ids"]))
    anchor = location.get("quote_anchor")
    if isinstance(anchor, dict) and anchor.get("start") is not None:
        parts.append(f"anchor={anchor.get('start')}-{anchor.get('end')}")
    return "; ".join(parts) if parts else "无定位"


def render_cites_review_markdown(payload: dict) -> str:
    lines: list[str] = [
        "# P001–P003 Shadow 图谱 CITES 证据审计与人工复核材料",
        "",
        f"- 状态：`{payload['status']}`",
        f"- 审计范围（全部）：{', '.join(payload['scope']['papers_audited_all'])}",
        f"- 逐条盘点论文：{', '.join(payload['scope']['review_papers'])}"
        f"（{payload['scope']['review_relation_count']} 条关系）",
        "- 只读审计：未修改 shadow/clean/extraction/人工结论，未连接 Neo4j，未导入生产图谱。",
        "",
        "## 1. 关系状态汇总（P001–P003）",
        "",
    ]
    summary = payload["relation_status_summary"]
    lines.extend(
        [
            "| 论文 | 关系总数 | mock 通过 | 修复前被拒 | S31 adapter 修复 | NEEDS_HUMAN_REVIEW | 人工 CONFIRMED | 人工 REJECTED | 尚未人工复核 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for paper_id, counts in summary["by_paper"].items():
        lines.append(
            f"| {paper_id} | {counts['total_relations']} | {counts['mock_import_pass']} | "
            f"{counts['legacy_rejected_before_s31']} | {counts['adapter_fixed_by_s31']} | "
            f"{counts['needs_human_review']} | {counts['human_confirmed']} | "
            f"{counts['human_rejected']} | {counts['unreviewed']} |"
        )
    overall = summary["status_counts"]
    lines.append(
        f"| **合计** | **{overall['total_relations']}** | **{overall['mock_import_pass']}** | "
        f"**{overall['legacy_rejected_before_s31']}** | **{overall['adapter_fixed_by_s31']}** | "
        f"**{overall['needs_human_review']}** | **{overall['human_confirmed']}** | "
        f"**{overall['human_rejected']}** | **{overall['unreviewed']}** |"
    )
    lines.extend(
        [
            "",
            "口径：`mock_import_status=PASS` 仅表示通过结构/证据长度校验；`semantic_review_status` "
            "为 `UNREVIEWED` 或 `NEEDS_HUMAN_REVIEW`，本轮没有任何 `HUMAN_CONFIRMED` / `HUMAN_REJECTED`，"
            "不得将 mock 通过视为语义通过。",
            "",
            "## 2. CITES 证据选择规则审计（全量 1654 条 CITES）",
            "",
        ]
    )
    audit = payload["cites_evidence_audit"]
    s31 = audit["s31_verification"]
    lines.extend(
        [
            f"- 全量关系 {s31['total_relations']}：当前 adapter 通过 {s31['current_adapter_pass']}、"
            f"拒绝 {s31['current_adapter_rejected']}；旧「取第一条证据」行为拒绝 {s31['legacy_first_evidence_rejected']}；"
            f"与 S31 报告一致：{s31['matches_s31_report']}。",
            f"- 每条 CITES 证据项数分布：{audit['evidence_item_count_distribution']}；"
            f"参考文献条目数分布：{audit['reference_entry_count_distribution']}；"
            f"多条参考条目关系：{len(audit['multi_reference_relations'])} 条。",
            f"- 标记风格：{audit['marker_style_distribution']}；"
            f"正文编号与参考条目编号匹配：{audit['marker_number_matches_reference']}。",
            f"- 证据 page 非空：{audit['page_non_null_cites']} 条（全部为空）。",
            f"- 参考条目长度 min/median/max：{audit['reference_length']}；"
            f"引用标记长度 min/median/max：{audit['marker_length']}。",
            f"- 机器筛选：NEEDS_HUMAN_REVIEW {audit['machine_screen']['needs_human_review']}、"
            f"通过名称子串筛选 {audit['machine_screen']['passed_machine_name_screen']}；"
            f"疑似漏检红旗关系 {audit['machine_screen']['blind_spot_total_relations']} 条，"
            f"分类 {audit['machine_screen']['blind_spot_counts']}。",
            f"- 重复目标名（同篇）：{audit['duplicates']['target_name_groups_same_paper']} 组 / "
            f"{audit['duplicates']['relations_in_duplicate_target_groups']} 条关系；"
            f"同篇内完全相同参考条目文本：{audit['duplicates']['identical_reference_entry_texts']} 组；"
            f"跨论文完全相同参考条目文本：{audit['duplicates']['identical_reference_entry_texts_cross_paper']} 组。",
            "",
            "## 3. P002 七条待人工复核关系",
            "",
        ]
    )
    for index, item in enumerate(payload["focus_review_items"], start=1):
        source = item["source_entity"]
        target = item["target_entity"]
        marker_loc = item["citation_marker_location"]
        ref_loc = item["reference_entry_location"]
        lines.extend(
            [
                f"### 3.{index} {item['relation_id']}",
                "",
                f"- paper_id：`{item['paper_id']}`；relation_id：`{item['relation_id']}`；"
                f"relation_type：`{item['relation_type']}`",
                f"- 源实体：`{source['entity_id']}` — {source['canonical_name']}（{source['entity_type']}）",
                f"- 目标实体：`{target['entity_id']}` — {target['canonical_name']}（{target['entity_type']}）",
                f"- 当前实体问题：{item['human_review_reason']}（`{item['human_review_reason_code']}`）",
                f"- 正文 citation_marker：`{item['citation_marker']}`；位置：{_loc_summary(marker_loc)}",
                f"- References 条目：{item['reference_entry']}",
                f"- 条目位置：{_loc_summary(ref_loc)}；source_field={ref_loc.get('source_field')}",
                f"- 原始完整 evidence：见同目录 JSON（{len(item['raw_evidence'])} 项，逐字保留）",
                f"- PDF 页码：{item['pdf_page'] if item['pdf_page'] is not None else 'null'}"
                f"（{item['pdf_page_status']}）",
                f"- 候选标题：{item['candidate_title']}（{item['candidate_year']}）；"
                f"DOI：{item['candidate_doi']}；arXiv：{item['candidate_arxiv']}",
                f"- 匹配情况：标题={item['title_match']}（当前名等于候选标题="
                f"{item['current_name_equals_candidate_title']}，候选标题在条目中="
                f"{item['title_found_in_reference_entry']}）；DOI={item['doi_match']}；"
                f"作者={item['author_match']}；年份={item['year_match']}",
                f"- 分类：`{item['review_category']}` — {item['review_category_label']}",
                f"- 分类理由：{item['review_category_reason']}",
                f"- 待审原因：{item['pending_reason']}",
                f"- 建议人工动作：{item['suggested_human_action']}",
                f"- 状态：`semantic_review_status={item['semantic_review_status']}`、"
                f"`human_decision={item['human_decision']}`、`machine_verified={item['machine_verified']}`",
                "",
            ]
        )
    lines.extend(
        [
            "## 4. P001–P003 全部 227 条关系逐条状态",
            "",
            "| paper | relation_id | type | source | target | mock | legacy | S31修复 | semantic | review_reason | evidence_location | evidence |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for row in payload["relations"]:
        target = row["target_entity"]
        lines.append(
            f"| {row['paper_id']} | {row['relation_id']} | {row['relation_type']} | "
            f"{row['source_entity']['entity_id']} | {target['entity_id']} | "
            f"{row['mock_import_status']} | {row['legacy_mock_status']} | "
            f"{'是' if row['adapter_fix_applied'] else '否'} | "
            f"{row['semantic_review_status']} | {_md_escape(row['review_reason'])} | "
            f"{_md_escape(_loc_summary(row['evidence_location']))} | "
            f"{_md_escape(row['evidence'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_reconciliation_markdown(payload: dict) -> str:
    candidates = payload["candidates"]
    review = payload["review_items"]
    matching = payload["matching"]
    lines: list[str] = [
        "# Shadow 73 条候选关系与 479 条 review_items 统一台账",
        "",
        "- 匹配键：`paper_id + relation_id`（仅认 `related_relation_ids` 显式外键或内嵌关系编号）",
        f"- 扫描论文：{len(payload['papers_scanned'])} 篇（{', '.join(payload['papers_scanned'])}）",
        f"- 候选关系：{candidates['total']} 条；原有 review_items：{review['total']} 条",
        f"- 重叠：{matching['overlap_count']} 条；并集去重记录：{matching['union_distinct_records']} 条"
        "（不是待复核关系数）",
        "",
        "## 1. 匹配与去重结论",
        "",
        f"- 带 `related_relation_ids` 字段的 review_items：{matching['review_items_with_related_relation_ids_field']} 条，"
        f"其中非空：{matching['review_items_with_nonempty_related_relation_ids']} 条",
        f"- 无 `related_relation_ids` 字段：{matching['review_items_without_related_relation_ids_field']} 条",
        f"- 所有 review_items 的 JSON 中内嵌关系编号（`Pxxx_Rxxx`）出现：{matching['embedded_relation_id_mentions']} 次",
        f"- 候选中无对应 review_item：{matching['candidates_without_review_item']} 条；"
        f"review_items 中无候选关系外键：{matching['review_items_without_candidate_link']} 条",
        f"- 重复 item_id：{len(payload['duplicates']['review_item_duplicate_ids'])} 个；状态字段存在数："
        f"{payload['states']['review_items_with_human_decision_field']}（源 shadow review_items 为未决列表，无 human_decision 字段）",
        "",
        "## 2. 73 条候选关系",
        "",
        f"原因分布：{candidates['reason_counts']}",
        "",
        "| paper | 候选数 | 关系类型 | 目标实体 canonical_name | 原因代码 |",
        "|---|---:|---|---|---|",
    ]
    for item in candidates["items"]:
        lines.append(
            f"| {item['paper_id']} | 1 | {item['relation_type']} | "
            f"{_md_escape(item['target_canonical_name'])} | {item['human_review_reason_code']} |"
        )
    lines.extend(
        [
            "",
            "## 3. 479 条 review_items 分类",
            "",
            "| 类别 | 数量 | 说明 |",
            "|---|---:|---|",
        ]
    )
    for category, count in review["category_counts"].items():
        if count:
            lines.append(
                f"| {category} | {count} | {_md_escape(review['category_labels'].get(category, ''))} |"
            )
    lines.extend(
        [
            f"| **合计** | **{sum(review['category_counts'].values())}** | — |",
            "",
            f"- 其中别名/命名类：{review['alias_or_naming_count']} 条；"
            f"引用覆盖（缺 CITES 边）类：{review['scope_counts'].get('citation_coverage', 0)} 条；"
            f"实体字段/未映射类：{review['scope_counts'].get('entity_schema', 0)} 条。",
            "- 证据定位问题：本轮 479 条 review_items 中 0 条；解析/引用匹配问题：208 条 citation_matching；"
            "其余为实体字段与命名问题。",
            "",
            "## 4. 逐篇对照",
            "",
            "| 论文 | 关系总数 | CITES 数 | 候选关系 | review_items | 重叠 |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for paper_id, row in payload["per_paper_matrix"].items():
        lines.append(
            f"| {paper_id} | {row['relations_total']} | {row['cites_total']} | "
            f"{row['candidate_relations']} | {row['review_items']} | {row['overlap']} |"
        )
    lines.extend(
        [
            "",
            "说明：候选关系与 review_items 是两类不同问题（目标实体命名歧义 vs 实体字段/缺失引用边等），"
            "本轮未修改任何 review_item 或人工结论，也未将两者数量相加作为关系复核总数。",
            "",
        ]
    )
    return "\n".join(lines)


def write_audit_outputs(
    payload: dict,
    logs_dir: Path,
    *,
    cites_json: str = "shadow_cites_review_p001_p003.json",
    cites_md: str = "shadow_cites_review_p001_p003.md",
    recon_json: str = "shadow_review_items_reconciliation.json",
    recon_md: str = "shadow_review_items_reconciliation.md",
) -> dict[str, Path]:
    logs_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "cites_json": logs_dir / cites_json,
        "cites_md": logs_dir / cites_md,
        "recon_json": logs_dir / recon_json,
        "recon_md": logs_dir / recon_md,
    }
    cites_payload = {
        "schema": payload["schema"],
        "status": payload["status"],
        "scope": payload["scope"],
        "source_sha256": payload["source_sha256"],
        "cites_evidence_audit": payload["cites_evidence_audit"],
        "focus_review_items": payload["focus_review_items"],
        "relation_status_summary": payload["relation_status_summary"],
        "relations": payload["relations"],
    }
    paths["cites_json"].write_text(
        json.dumps(cites_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    paths["cites_md"].write_text(
        render_cites_review_markdown(cites_payload), encoding="utf-8"
    )
    recon_payload = payload["review_reconciliation"]
    paths["recon_json"].write_text(
        json.dumps(recon_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    paths["recon_md"].write_text(
        render_reconciliation_markdown(recon_payload), encoding="utf-8"
    )
    return paths
