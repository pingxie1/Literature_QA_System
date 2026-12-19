"""导出图谱关系与 review_items 的人工复核工作表。

只读：
- storage/logs/shadow_cites_review_p001_p003.json
- storage/logs/shadow_graph_pilot_review_checklist.json
- storage/logs/shadow_review_items_reconciliation.json
- data/graph/v2/_shadow/P*_auto.json
- storage/logs/s32_shadow_md5_before.txt

绝不修改 shadow、eval/gold.json、cache、.env 或模型权重；输出只写入
storage/logs/review_worksheets/（或 --output-dir 指定目录）。
导出时所有建议/人工字段一律为 null，不填充任何 AI 或人工裁决。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

try:
    from _bootstrap import ROOT  # noqa: F401
except ImportError:
    ROOT = Path(__file__).resolve().parents[1]

WORKSHEET_SCHEMA = "review_worksheet_v1"
MANIFEST_SCHEMA = "review_worksheet_manifest_v1"

DEFAULT_CITES = ROOT / "storage" / "logs" / "shadow_cites_review_p001_p003.json"
DEFAULT_CHECKLIST = ROOT / "storage" / "logs" / "shadow_graph_pilot_review_checklist.json"
DEFAULT_RECONCILIATION = ROOT / "storage" / "logs" / "shadow_review_items_reconciliation.json"
DEFAULT_SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"
DEFAULT_MD5_BASELINE = ROOT / "storage" / "logs" / "s32_shadow_md5_before.txt"
DEFAULT_OUTPUT_DIR = ROOT / "storage" / "logs" / "review_worksheets"

FOCUS_BATCH_ID = "P002_focus"
FOCUS_BATCH_TYPE = "focus"
CANDIDATE_BATCH_TYPE = "candidate"
REVIEW_ITEM_BATCH_TYPE = "review_item"
MAX_CANDIDATE_BATCH = 15
MAX_REVIEW_ITEM_BATCH = 20
EVIDENCE_LIMIT = 600
REFERENCE_ENTRY_LIMIT = 4000

NULL_DECISION_FIELDS = (
    "suggestion",
    "suggestion_reason",
    "suggestion_confidence",
    "target_should_be",
    "proposed_fix",
    "resolved_target",
    "final_action",
    "human_decision",
    "human_note",
    "reviewer",
    "reviewed_at",
)

_MD5_LINE_RE = re.compile(r"^([0-9a-fA-F]{32})\s+\*?(.+)$")
_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\]\)\"']+", re.IGNORECASE)
_ARXIV_RE = re.compile(r"arXiv:\d{4}\.\d{4,5}(?:v\d+)?", re.IGNORECASE)
_REF_NUMBER_RE = re.compile(r"^\s*\[\d+\]")


def _path_text(path: Path) -> str:
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _md5_file(path: Path) -> str:
    digest = hashlib.md5()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _entity_view(entity) -> dict | None:
    if not isinstance(entity, dict):
        return None
    entity_id = entity.get("entity_id")
    canonical_name = entity.get("canonical_name")
    if entity_id is None and canonical_name is None:
        return None
    aliases = entity.get("aliases")
    if not isinstance(aliases, list):
        aliases = [] if aliases is None else [aliases]
    return {
        "entity_id": entity_id,
        "canonical_name": canonical_name,
        "aliases": list(aliases),
    }


def _truncate_text(text, limit: int) -> tuple[str | None, bool]:
    if text is None:
        return None, False
    if not isinstance(text, str):
        text = str(text)
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def _truncate_reference_entry(text, block_id) -> tuple[str | None, bool]:
    """reference_entry 默认完整保留；仅异常超长时才截断并保留关键标识。"""
    if text is None:
        return None, False
    if not isinstance(text, str):
        text = str(text)
    if len(text) <= REFERENCE_ENTRY_LIMIT:
        return text, False
    head = text[:2000].rstrip()
    parts = [head]
    number_match = _REF_NUMBER_RE.match(text)
    if number_match:
        parts.append(f"reference_no: {number_match.group(0).strip()}")
    doi_match = _DOI_RE.search(text)
    if doi_match:
        parts.append(f"DOI: {doi_match.group(0).rstrip('.,;')}")
    arxiv_match = _ARXIV_RE.search(text)
    if arxiv_match:
        parts.append(f"arXiv: {arxiv_match.group(0)}")
    if block_id:
        parts.append(f"block_id: {block_id}")
    parts.append("...[reference_entry truncated]")
    return "\n".join(parts), True


def _is_reference_evidence(entry: dict) -> bool:
    section = str(entry.get("section") or "").strip().lower()
    source_location = str(entry.get("source_location") or "")
    source_field = str(entry.get("source_field") or "").strip().lower()
    return (
        section == "references"
        or section.startswith("reference")
        or "参考文献" in source_location
        or source_field == "references"
        or source_field.startswith("reference")
    )


def _relation_evidence_bundle(relation, evidence_location=None) -> dict:
    entries = relation.get("evidence") if isinstance(relation, dict) else None
    if not isinstance(entries, list):
        entries = []
    entries = [entry for entry in entries if isinstance(entry, dict)]
    marker = next(
        (
            entry
            for entry in entries
            if entry.get("evidence_text") and not _is_reference_evidence(entry)
        ),
        None,
    )
    reference = next(
        (
            entry
            for entry in entries
            if entry.get("evidence_text") and _is_reference_evidence(entry)
        ),
        None,
    )
    location = evidence_location if isinstance(evidence_location, dict) else {}
    primary = marker or reference or {}
    return {
        "evidence": (marker or reference or {}).get("evidence_text")
        or location.get("evidence_text"),
        "reference_entry": (reference or {}).get("evidence_text"),
        "block_id": primary.get("block_id") or location.get("block_id"),
        "section": primary.get("section") or location.get("section"),
    }


def _checklist_evidence_text(checklist_item: dict | None):
    if not isinstance(checklist_item, dict):
        return None
    raw = checklist_item.get("raw_evidence")
    if not isinstance(raw, list):
        return None
    texts = [
        entry.get("evidence_text")
        for entry in raw
        if isinstance(entry, dict) and entry.get("evidence_text")
    ]
    if not texts:
        return None
    return "\n\n".join(texts)


def _load_shadow_index(shadow_dir: Path) -> dict:
    index: dict[str, dict] = {}
    for path in sorted(Path(shadow_dir).glob("P*_auto.json")):
        data = _load_json(path)
        paper_id = data.get("paper_id") or path.stem.split("_")[0]
        relations = {}
        for rel in data.get("relations") or []:
            if isinstance(rel, dict) and rel.get("relation_id"):
                relations[rel["relation_id"]] = rel
        entities = {}
        for ent in data.get("entities") or []:
            if isinstance(ent, dict) and ent.get("entity_id"):
                entities[ent["entity_id"]] = ent
        review_items = {}
        review_item_order = {}
        for idx, item in enumerate(data.get("review_items") or []):
            if isinstance(item, dict) and item.get("item_id"):
                review_items[item["item_id"]] = item
                review_item_order[item["item_id"]] = idx
        index[paper_id] = {
            "path": path,
            "path_text": _path_text(path),
            "relations": relations,
            "entities": entities,
            "review_items": review_items,
            "review_item_order": review_item_order,
            "review_items_list": [
                item for item in (data.get("review_items") or []) if isinstance(item, dict)
            ],
        }
    return index


def _base_item(**kwargs) -> dict:
    item = {
        "review_key": kwargs["review_key"],
        "id": kwargs["id"],
        "id_field": kwargs["id_field"],
        "paper_id": kwargs.get("paper_id"),
        "batch_type": kwargs["batch_type"],
        "relation_type": kwargs.get("relation_type"),
        "source_entity": kwargs.get("source_entity"),
        "target_entity": kwargs.get("target_entity"),
        "evidence": None,
        "evidence_truncated": False,
        "block_id": kwargs.get("block_id"),
        "section": kwargs.get("section"),
        "reference_entry": None,
        "reference_entry_truncated": False,
        "machine_screen_status": kwargs.get("machine_screen_status"),
        "join_status": kwargs.get("join_status", "ok"),
        "raw_ref": kwargs.get("raw_ref"),
    }
    for field in NULL_DECISION_FIELDS:
        item[field] = None
    return item


def _relation_join_status(
    *,
    identity_ok: bool,
    source_entity,
    target_entity,
    evidence,
    reference_entry,
    block_id,
    section,
    relation_type,
) -> str:
    if not identity_ok or source_entity is None or target_entity is None:
        return "failed"
    if (
        not evidence
        or not block_id
        or not section
        or (relation_type == "CITES" and not reference_entry)
    ):
        return "partial"
    return "ok"


def _build_focus_item(
    focus: dict,
    focus_index: int,
    *,
    checklist_by_relation: dict,
    shadow_index: dict,
    cites_path: Path,
) -> dict:
    paper_id = focus.get("paper_id")
    relation_id = focus.get("relation_id")
    checklist_item = checklist_by_relation.get(relation_id)
    paper = shadow_index.get(paper_id) or {}
    shadow_rel = (paper.get("relations") or {}).get(relation_id)
    shadow_bundle = _relation_evidence_bundle(shadow_rel) if shadow_rel else {}

    identity_ok = bool(paper_id and relation_id)
    relation_type = (
        focus.get("relation_type")
        or (checklist_item or {}).get("relation_type")
        or (shadow_rel or {}).get("relation_type")
    )
    source_entity = _entity_view(focus.get("source_entity"))
    if source_entity is None and isinstance(checklist_item, dict):
        source_entity = _entity_view(checklist_item.get("source_entity"))
    if source_entity is None and shadow_rel:
        source_entity = _entity_view(
            (paper.get("entities") or {}).get(shadow_rel.get("source_entity_id"))
        )
    target_entity = _entity_view(focus.get("target_entity"))
    if target_entity is None and isinstance(checklist_item, dict):
        target_entity = _entity_view(checklist_item.get("target_entity"))
    if target_entity is None and shadow_rel:
        target_entity = _entity_view(
            (paper.get("entities") or {}).get(shadow_rel.get("target_entity_id"))
        )

    evidence = focus.get("evidence")
    if not evidence:
        evidence = _checklist_evidence_text(checklist_item) or shadow_bundle.get("evidence")
    reference_entry = focus.get("reference_entry")
    if not reference_entry and isinstance(checklist_item, dict):
        reference_entry = checklist_item.get("reference_text")
    if not reference_entry:
        reference_entry = shadow_bundle.get("reference_entry")

    location = focus.get("evidence_location")
    if not isinstance(location, dict):
        location = {}
    block_id = location.get("block_id")
    section = location.get("section")
    if not block_id and isinstance(checklist_item, dict):
        ck_location = checklist_item.get("evidence_location")
        if isinstance(ck_location, dict):
            block_id = ck_location.get("block_id")
            section = section or ck_location.get("section")
    if not block_id:
        block_id = shadow_bundle.get("block_id")
    if not section:
        section = shadow_bundle.get("section")

    machine_screen_status = focus.get("machine_screen_status")
    if not machine_screen_status and isinstance(checklist_item, dict):
        machine_screen_status = checklist_item.get("status")

    evidence_text, evidence_truncated = _truncate_text(evidence, EVIDENCE_LIMIT)
    reference_text, reference_truncated = _truncate_reference_entry(
        reference_entry, block_id
    )
    join_status = _relation_join_status(
        identity_ok=identity_ok,
        source_entity=source_entity,
        target_entity=target_entity,
        evidence=evidence_text,
        reference_entry=reference_text,
        block_id=block_id,
        section=section,
        relation_type=relation_type,
    )
    item = _base_item(
        review_key=f"relation:{relation_id}",
        id=relation_id,
        id_field="relation_id",
        paper_id=paper_id,
        batch_type=FOCUS_BATCH_TYPE,
        relation_type=relation_type,
        source_entity=source_entity,
        target_entity=target_entity,
        block_id=block_id,
        section=section,
        machine_screen_status=machine_screen_status,
        join_status=join_status,
        raw_ref={
            "source_file": _path_text(cites_path),
            "source_path": f"focus_review_items[{focus_index}]",
        },
    )
    item["relation_id"] = relation_id
    item["evidence"] = evidence_text
    item["evidence_truncated"] = evidence_truncated
    item["reference_entry"] = reference_text
    item["reference_entry_truncated"] = reference_truncated
    return item


def _build_candidate_item(
    candidate: dict,
    candidate_index: int,
    *,
    shadow_index: dict,
    reconciliation_path: Path,
) -> dict:
    paper_id = candidate.get("paper_id")
    relation_id = candidate.get("relation_id")
    paper = shadow_index.get(paper_id) or {}
    shadow_rel = (paper.get("relations") or {}).get(relation_id)
    entities = paper.get("entities") or {}

    relation_type = candidate.get("relation_type") or (
        (shadow_rel or {}).get("relation_type")
    )
    identity_ok = bool(paper_id and relation_id)
    source_entity = None
    target_entity = None
    if shadow_rel:
        source_entity = _entity_view(entities.get(shadow_rel.get("source_entity_id")))
        target_entity = _entity_view(entities.get(shadow_rel.get("target_entity_id")))
    if target_entity is None and candidate.get("target_entity_id"):
        target_entity = _entity_view(entities.get(candidate.get("target_entity_id")))

    bundle = _relation_evidence_bundle(shadow_rel) if shadow_rel else {}
    evidence = bundle.get("evidence")
    reference_entry = bundle.get("reference_entry")
    block_id = bundle.get("block_id") or candidate.get("reference_entry_block_id")
    section = bundle.get("section")
    evidence_text, evidence_truncated = _truncate_text(evidence, EVIDENCE_LIMIT)
    reference_text, reference_truncated = _truncate_reference_entry(
        reference_entry, block_id
    )

    if shadow_rel is None:
        join_status = "failed"
    else:
        join_status = _relation_join_status(
            identity_ok=identity_ok,
            source_entity=source_entity,
            target_entity=target_entity,
            evidence=evidence_text,
            reference_entry=reference_text,
            block_id=block_id,
            section=section,
            relation_type=relation_type,
        )
    item = _base_item(
        review_key=f"relation:{relation_id}",
        id=relation_id,
        id_field="relation_id",
        paper_id=paper_id,
        batch_type=CANDIDATE_BATCH_TYPE,
        relation_type=relation_type,
        source_entity=source_entity,
        target_entity=target_entity,
        block_id=block_id,
        section=section,
        machine_screen_status=candidate.get("semantic_review_status"),
        join_status=join_status,
        raw_ref={
            "source_file": _path_text(reconciliation_path),
            "source_path": f"candidates.items[{candidate_index}]",
        },
    )
    item["relation_id"] = relation_id
    item["evidence"] = evidence_text
    item["evidence_truncated"] = evidence_truncated
    item["reference_entry"] = reference_text
    item["reference_entry_truncated"] = reference_truncated
    return item


def _build_review_item(
    shadow_item: dict | None,
    reconciliation_item: dict | None,
    *,
    paper_id,
    shadow_index_entry: dict | None,
    paper_index: int,
) -> dict:
    shadow_item = shadow_item if isinstance(shadow_item, dict) else {}
    reconciliation_item = (
        reconciliation_item if isinstance(reconciliation_item, dict) else {}
    )
    item_id = shadow_item.get("item_id") or reconciliation_item.get("item_id")

    def _pick_list(field: str):
        if field in shadow_item:
            return shadow_item[field]
        if field in reconciliation_item:
            return reconciliation_item[field]
        return None

    related_entity_ids = _pick_list("related_entity_ids")
    # 保留 shadow 原值：字段存在（即使为空列表）写原值，字段缺失写 null。
    related_relation_ids = (
        shadow_item["related_relation_ids"]
        if "related_relation_ids" in shadow_item
        else None
    )

    if "evidence" in shadow_item:
        raw_evidence = shadow_item["evidence"]
    elif "evidence" in reconciliation_item:
        raw_evidence = reconciliation_item["evidence"]
    else:
        raw_evidence = None
    evidence_available = bool(raw_evidence)

    issue_type = shadow_item.get("issue_type")
    description = shadow_item.get("description")
    metadata = shadow_item.get("metadata") if "metadata" in shadow_item else None
    review_suggestion = (
        shadow_item.get("review_suggestion")
        if "review_suggestion" in shadow_item
        else None
    )

    if not shadow_item:
        join_status = "failed"
    elif not item_id:
        join_status = "failed"
    elif not issue_type or not description:
        join_status = "partial"
    else:
        join_status = "ok"

    shadow_path_text = (shadow_index_entry or {}).get("path_text")
    if not shadow_path_text and (shadow_index_entry or {}).get("path"):
        shadow_path_text = _path_text(Path(shadow_index_entry["path"]))
    source_path = (
        f"review_items[{paper_index}]" if item_id else "review_items"
    )
    item = _base_item(
        review_key=f"review_item:{item_id}",
        id=item_id,
        id_field="item_id",
        paper_id=paper_id,
        batch_type=REVIEW_ITEM_BATCH_TYPE,
        relation_type=None,
        source_entity=None,
        target_entity=None,
        block_id=None,
        section=None,
        machine_screen_status=None,
        join_status=join_status,
        raw_ref={
            "source_file": shadow_path_text,
            "source_path": source_path,
        },
    )
    item["item_id"] = item_id
    item["issue_type"] = issue_type
    item["description"] = description
    item["metadata"] = metadata
    item["review_suggestion"] = review_suggestion
    item["related_entity_ids"] = related_entity_ids
    item["related_relation_ids"] = related_relation_ids
    item["evidence"] = raw_evidence
    item["evidence_truncated"] = False
    item["evidence_available"] = evidence_available
    item["reference_entry"] = None
    item["reference_entry_truncated"] = False
    return item


def _snapshot_shadow(shadow_dir: Path) -> dict:
    snapshot = {}
    for path in sorted(Path(shadow_dir).rglob("*")):
        if path.is_file():
            resolved = path.resolve()
            snapshot[resolved] = {
                "path": _path_text(path),
                "sha256": _sha256_file(path),
                "md5": _md5_file(path),
            }
    return snapshot


def _parse_md5_baseline(baseline_path: Path) -> dict:
    mapping: dict[Path, str] = {}
    text = Path(baseline_path).read_text(encoding="utf-8")
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        match = _MD5_LINE_RE.match(line)
        if not match:
            raise ValueError(
                f"MD5 基线第 {line_no} 行格式无法解析: {baseline_path}: {raw_line!r}"
            )
        md5_value = match.group(1).lower()
        target = Path(match.group(2).strip())
        if not target.is_absolute():
            target = ROOT / target
        mapping[target.resolve()] = md5_value
    return mapping


def _verify_shadow_snapshots(
    before: dict, after: dict, baseline_map: dict
) -> dict:
    if set(before) != set(after):
        added = sorted(_path_text(path) for path in set(after) - set(before))
        removed = sorted(_path_text(path) for path in set(before) - set(after))
        raise RuntimeError(
            f"导出前后 shadow 文件集合发生变化: added={added}, removed={removed}"
        )
    shadow_files = []
    baseline_checked = 0
    baseline_matched = 0
    baseline_mismatches = []
    not_in_baseline = []
    for resolved in sorted(before, key=_path_text):
        b = before[resolved]
        a = after[resolved]
        unchanged = (
            b["sha256"] == a["sha256"]
            and b["md5"] == a["md5"]
        )
        if not unchanged:
            raise RuntimeError(
                f"导出前后 shadow 文件发生变化: {b['path']} "
                f"sha256 {b['sha256']}->{a['sha256']} md5 {b['md5']}->{a['md5']}"
            )
        baseline_md5 = baseline_map.get(resolved)
        if baseline_md5 is None:
            baseline_status = "not_in_baseline"
            baseline_match = None
            not_in_baseline.append(b["path"])
        else:
            baseline_checked += 1
            baseline_match = b["md5"] == baseline_md5 and a["md5"] == baseline_md5
            baseline_status = "match" if baseline_match else "mismatch"
            if baseline_match:
                baseline_matched += 1
            else:
                baseline_mismatches.append(
                    {
                        "path": b["path"],
                        "expected_md5": baseline_md5,
                        "before_md5": b["md5"],
                        "after_md5": a["md5"],
                    }
                )
        shadow_files.append(
            {
                "path": b["path"],
                "sha256_before": b["sha256"],
                "sha256_after": a["sha256"],
                "md5_before": b["md5"],
                "md5_after": a["md5"],
                "unchanged": unchanged,
                "baseline_md5": baseline_md5,
                "baseline_match": baseline_match,
                "baseline_status": baseline_status,
            }
        )
    baseline_missing_files = sorted(
        _path_text(path)
        for path in baseline_map
        if path not in before
    )
    all_unchanged = all(entry["unchanged"] for entry in shadow_files)
    all_ok = (
        all_unchanged
        and not baseline_mismatches
        and not baseline_missing_files
    )
    return {
        "shadow_files": shadow_files,
        "shadow_verification": {
            "baseline_lines": len(baseline_map),
            "baseline_checked": baseline_checked,
            "baseline_matched": baseline_matched,
            "baseline_mismatches": baseline_mismatches,
            "baseline_not_in_baseline": not_in_baseline,
            "baseline_missing_files": baseline_missing_files,
            "all_shadow_unchanged": all_unchanged,
            "all_ok": all_ok,
        },
    }


def _cell(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")


def _quote_block(value) -> list[str]:
    if value is None:
        return ["（无）"]
    if isinstance(value, (list, dict)):
        if isinstance(value, list) and not value:
            return ["（空列表 []）"]
        if isinstance(value, dict) and not value:
            return ["（空对象 {}）"]
        text = json.dumps(value, ensure_ascii=False, indent=2)
    else:
        text = str(value)
    if not text:
        return ["（空字符串）"]
    return [f"> {line}" if line else ">" for line in text.splitlines()]


def _render_markdown(batch: dict) -> str:
    lines = [
        f"# 复核工作表：{batch['batch_id']}",
        "",
        f"- schema: `{WORKSHEET_SCHEMA}`",
        f"- batch_id: `{batch['batch_id']}`",
        f"- batch_type: `{batch['batch_type']}`",
        f"- 条数: {len(batch['items'])}",
        "- 说明: 本 Markdown 仅供人工阅读；回填请编辑同名 JSON，仅填写 "
        "`human_decision` / `human_note` / `reviewer` / `reviewed_at`，"
        "不要填写 AI 建议字段。",
        "",
    ]
    for order, item in enumerate(batch["items"], start=1):
        lines.append(f"## {order}. `{item['review_key']}`")
        lines.append("")
        rows = [
            ("review_key", item.get("review_key")),
            ("id", item.get("id")),
            ("id_field", item.get("id_field")),
            ("paper_id", item.get("paper_id")),
            ("batch_type", item.get("batch_type")),
            ("relation_type", item.get("relation_type")),
            ("source_entity", item.get("source_entity")),
            ("target_entity", item.get("target_entity")),
            ("block_id", item.get("block_id")),
            ("section", item.get("section")),
            ("machine_screen_status", item.get("machine_screen_status")),
            ("join_status", item.get("join_status")),
            ("evidence_truncated", item.get("evidence_truncated")),
            ("reference_entry_truncated", item.get("reference_entry_truncated")),
        ]
        if item.get("batch_type") == REVIEW_ITEM_BATCH_TYPE:
            rows.extend(
                [
                    ("issue_type", item.get("issue_type")),
                    ("description", item.get("description")),
                    ("related_entity_ids", item.get("related_entity_ids")),
                    ("related_relation_ids", item.get("related_relation_ids")),
                    ("evidence_available", item.get("evidence_available")),
                    ("metadata", item.get("metadata")),
                    ("review_suggestion", item.get("review_suggestion")),
                ]
            )
        rows.extend(
            [
                ("raw_ref", item.get("raw_ref")),
                ("suggestion", item.get("suggestion")),
                ("suggestion_reason", item.get("suggestion_reason")),
                ("suggestion_confidence", item.get("suggestion_confidence")),
                ("target_should_be", item.get("target_should_be")),
                ("proposed_fix", item.get("proposed_fix")),
                ("resolved_target", item.get("resolved_target")),
                ("final_action", item.get("final_action")),
                ("human_decision", item.get("human_decision")),
                ("human_note", item.get("human_note")),
                ("reviewer", item.get("reviewer")),
                ("reviewed_at", item.get("reviewed_at")),
            ]
        )
        lines.append("| 字段 | 值 |")
        lines.append("| --- | --- |")
        for key, value in rows:
            lines.append(f"| {key} | {_cell(value)} |")
        lines.append("")
        lines.append("### 证据（evidence）")
        lines.append("")
        lines.extend(_quote_block(item.get("evidence")))
        lines.append("")
        lines.append("### 参考文献条目（reference_entry）")
        lines.append("")
        lines.extend(_quote_block(item.get("reference_entry")))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _build_batches(
    cites: dict,
    checklist: dict,
    reconciliation: dict,
    shadow_index: dict,
    *,
    cites_path: Path,
    reconciliation_path: Path,
) -> list[dict]:
    focus_items = [
        item for item in (cites.get("focus_review_items") or []) if isinstance(item, dict)
    ]
    checklist_by_relation = {}
    for ck_item in checklist.get("items") or []:
        if isinstance(ck_item, dict) and ck_item.get("relation_id"):
            checklist_by_relation[ck_item["relation_id"]] = ck_item

    focus_batch_items = []
    focus_order = []
    seen_focus = set()
    for idx, focus in enumerate(focus_items):
        relation_id = focus.get("relation_id")
        if relation_id in seen_focus:
            continue
        seen_focus.add(relation_id)
        focus_order.append(focus)
        focus_batch_items.append(
            _build_focus_item(
                focus,
                idx,
                checklist_by_relation=checklist_by_relation,
                shadow_index=shadow_index,
                cites_path=cites_path,
            )
        )
    batches = [
        {
            "batch_id": FOCUS_BATCH_ID,
            "batch_type": FOCUS_BATCH_TYPE,
            "items": focus_batch_items,
        }
    ]

    candidates = [
        (idx, cand)
        for idx, cand in enumerate(reconciliation.get("candidates", {}).get("items") or [])
        if isinstance(cand, dict)
    ]
    candidates_by_paper: dict[str, list[tuple[int, dict]]] = {}
    for idx, cand in candidates:
        relation_id = cand.get("relation_id")
        if relation_id in seen_focus:
            continue
        paper_id = cand.get("paper_id")
        if not paper_id:
            continue
        candidates_by_paper.setdefault(paper_id, []).append((idx, cand))
    for paper_id in sorted(candidates_by_paper):
        entries = sorted(
            candidates_by_paper[paper_id],
            key=lambda pair: str(pair[1].get("relation_id") or ""),
        )
        for part_no, start in enumerate(
            range(0, len(entries), MAX_CANDIDATE_BATCH), start=1
        ):
            chunk = entries[start : start + MAX_CANDIDATE_BATCH]
            items = [
                _build_candidate_item(
                    cand,
                    idx,
                    shadow_index=shadow_index,
                    reconciliation_path=reconciliation_path,
                )
                for idx, cand in chunk
            ]
            batches.append(
                {
                    "batch_id": f"candidates_{paper_id}_part{part_no:02d}",
                    "batch_type": CANDIDATE_BATCH_TYPE,
                    "items": items,
                }
            )

    reconciliation_items = {
        (item.get("paper_id"), item.get("item_id")): item
        for item in (reconciliation.get("review_items", {}).get("items") or [])
        if isinstance(item, dict)
    }
    paper_ids = sorted(shadow_index)
    for paper_id in paper_ids:
        entry = shadow_index[paper_id]
        shadow_items = sorted(
            (item for item in entry.get("review_items_list") or [] if item.get("item_id")),
            key=lambda item: str(item["item_id"]),
        )
        for part_no, start in enumerate(
            range(0, len(shadow_items), MAX_REVIEW_ITEM_BATCH), start=1
        ):
            chunk = shadow_items[start : start + MAX_REVIEW_ITEM_BATCH]
            items = []
            for shadow_item in chunk:
                item_id = shadow_item.get("item_id")
                rec_item = reconciliation_items.get((paper_id, item_id))
                items.append(
                    _build_review_item(
                        shadow_item,
                        rec_item,
                        paper_id=paper_id,
                        shadow_index_entry=entry,
                        paper_index=entry["review_item_order"].get(item_id, -1),
                    )
                )
            batches.append(
                {
                    "batch_id": f"reviewitems_{paper_id}_part{part_no:02d}",
                    "batch_type": REVIEW_ITEM_BATCH_TYPE,
                    "items": items,
                }
            )
    return batches


def _assert_safe_output(output_dir: Path, shadow_dir: Path) -> None:
    out_resolved = Path(output_dir).resolve()
    shadow_resolved = Path(shadow_dir).resolve()
    if out_resolved == shadow_resolved or shadow_resolved in out_resolved.parents:
        raise ValueError("输出目录不得位于 shadow 目录内")


def export_worksheets(
    *,
    cites_path: Path = DEFAULT_CITES,
    checklist_path: Path = DEFAULT_CHECKLIST,
    reconciliation_path: Path = DEFAULT_RECONCILIATION,
    shadow_dir: Path = DEFAULT_SHADOW_DIR,
    md5_baseline_path: Path = DEFAULT_MD5_BASELINE,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    force: bool = False,
) -> dict:
    cites_path = Path(cites_path)
    checklist_path = Path(checklist_path)
    reconciliation_path = Path(reconciliation_path)
    shadow_dir = Path(shadow_dir)
    md5_baseline_path = Path(md5_baseline_path)
    output_dir = Path(output_dir)

    _assert_safe_output(output_dir, shadow_dir)
    if output_dir.exists() and any(output_dir.iterdir()) and not force:
        raise FileExistsError(
            f"{output_dir} 已存在内容；为避免覆盖已有真实工作表/清单，"
            "请先备份或移走，或加 --force"
        )

    shadow_before = _snapshot_shadow(shadow_dir)
    baseline_map = _parse_md5_baseline(md5_baseline_path)

    cites = _load_json(cites_path)
    checklist = _load_json(checklist_path)
    reconciliation = _load_json(reconciliation_path)
    shadow_index = _load_shadow_index(shadow_dir)

    batches = _build_batches(
        cites,
        checklist,
        reconciliation,
        shadow_index,
        cites_path=cites_path,
        reconciliation_path=reconciliation_path,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    batch_manifest = []
    for batch in batches:
        json_name = f"{batch['batch_id']}.json"
        md_name = f"{batch['batch_id']}.md"
        payload = {
            "schema": WORKSHEET_SCHEMA,
            "batch_id": batch["batch_id"],
            "batch_type": batch["batch_type"],
            "items": batch["items"],
        }
        (output_dir / json_name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (output_dir / md_name).write_text(
            _render_markdown(batch), encoding="utf-8"
        )
        batch_manifest.append(
            {
                "batch_id": batch["batch_id"],
                "batch_type": batch["batch_type"],
                "item_count": len(batch["items"]),
                "json_file": json_name,
                "md_file": md_name,
            }
        )

    shadow_after = _snapshot_shadow(shadow_dir)
    verification = _verify_shadow_snapshots(shadow_before, shadow_after, baseline_map)

    input_files = [
        ("cites", cites_path),
        ("checklist", checklist_path),
        ("reconciliation", reconciliation_path),
        ("md5_baseline", md5_baseline_path),
    ]
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inputs": [
            {"role": role, "path": _path_text(path), "sha256": _sha256_file(path)}
            for role, path in input_files
        ],
        "shadow_files": verification["shadow_files"],
        "shadow_verification": verification["shadow_verification"],
        "batches": batch_manifest,
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if not verification["shadow_verification"]["all_ok"]:
        raise RuntimeError(
            "shadow 校验未全部通过，详见 manifest.json 的 shadow_verification"
        )
    return {
        "manifest_path": manifest_path,
        "batches": batch_manifest,
        "shadow_verification": verification["shadow_verification"],
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="导出图谱人工复核工作表（只读 shadow）")
    parser.add_argument("--cites", type=Path, default=DEFAULT_CITES)
    parser.add_argument("--checklist", type=Path, default=DEFAULT_CHECKLIST)
    parser.add_argument("--reconciliation", type=Path, default=DEFAULT_RECONCILIATION)
    parser.add_argument("--shadow-dir", type=Path, default=DEFAULT_SHADOW_DIR)
    parser.add_argument("--md5-baseline", type=Path, default=DEFAULT_MD5_BASELINE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--force",
        action="store_true",
        help="允许覆盖输出目录中的已有文件（默认拒绝以保护人工填写结果）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    try:
        result = export_worksheets(
            cites_path=args.cites,
            checklist_path=args.checklist,
            reconciliation_path=args.reconciliation,
            shadow_dir=args.shadow_dir,
            md5_baseline_path=args.md5_baseline,
            output_dir=args.output_dir,
            force=args.force,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}")
        return 2
    print(f"manifest: {result['manifest_path']}")
    print(f"batches: {len(result['batches'])}")
    for batch in result["batches"]:
        print(f"  {batch['batch_id']} [{batch['batch_type']}] {batch['item_count']}")
    verification = result["shadow_verification"]
    print(
        "shadow_all_unchanged="
        f"{verification['all_shadow_unchanged']} "
        f"baseline_matched={verification['baseline_matched']}/{verification['baseline_checked']} "
        f"not_in_baseline={len(verification['baseline_not_in_baseline'])} "
        f"all_ok={verification['all_ok']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
