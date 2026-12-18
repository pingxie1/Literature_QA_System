"""合并复核工作表的人工裁决与 AI 建议，输出 review_decisions_v1。

输入：
- storage/logs/review_worksheets/*.json（回填骨架，含 human_decision）
- storage/logs/review_suggestions/*.suggestions.jsonl（AI 建议，只读）
- storage/logs/review_worksheets/manifest.json

强校验：
- suggestion / human_decision 非法枚举报错；
- suggestion JSONL 出现 human_decision / reviewer / reviewed_at 报错；
- 工作表里 suggestion 相关字段非空报错（防止 AI 建议混入人工表）；
- human_decision 非空但 reviewer / reviewed_at 缺失或时间不可解析报错；
- 重复 review_key 且 human_decision（或人工字段）冲突报错；
- 同一 review_key 的 suggestion 重复且冲突报错；
- suggestion 为空 / 无 suggestion 文件允许，计入 missing_suggestion；
- 绝不把 suggestion 自动复制为 human_decision。

输出 JSON/Markdown 不含运行时间戳，重复运行结果逐字节一致（幂等）。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

try:
    from _bootstrap import ROOT  # noqa: F401
except ImportError:
    ROOT = Path(__file__).resolve().parents[1]

DECISIONS_SCHEMA = "review_decisions_v1"
WORKSHEET_SCHEMA = "review_worksheet_v1"

DEFAULT_WORKSHEETS_DIR = ROOT / "storage" / "logs" / "review_worksheets"
DEFAULT_SUGGESTIONS_DIR = ROOT / "storage" / "logs" / "review_suggestions"
DEFAULT_MANIFEST = DEFAULT_WORKSHEETS_DIR / "manifest.json"
DEFAULT_OUTPUT_JSON = ROOT / "storage" / "logs" / "review_decisions_v1.json"
DEFAULT_OUTPUT_MD = ROOT / "storage" / "logs" / "review_decisions_v1.md"

BATCH_TYPES = ("focus", "candidate", "review_item")
HUMAN_DECISIONS = ("CONFIRMED", "REJECTED", "HOLD")
RELATION_SUGGESTIONS = ("CONFIRM", "REJECT", "NEEDS_MORE_EVIDENCE", "UNSURE")
REVIEW_ITEM_SUGGESTIONS = (
    "CONFIRM_KEEP",
    "CONFIRM_FIX",
    "REJECT",
    "NEEDS_MORE_EVIDENCE",
    "UNSURE",
)
FORBIDDEN_SUGGESTION_FIELDS = ("human_decision", "reviewer", "reviewed_at")
FORBIDDEN_WORKSHEET_FIELDS = (
    "suggestion",
    "suggestion_reason",
    "suggestion_confidence",
    "target_should_be",
    "proposed_fix",
)


class ReviewValidationError(ValueError):
    """复核输入校验失败。"""


def _is_blank(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ReviewValidationError(f"JSON 解析失败: {path}: {exc}") from exc


def _parseable_timestamp(value) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def _load_manifest(manifest_path: Path) -> dict:
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        raise ReviewValidationError(f"缺少 manifest 文件: {manifest_path}")
    manifest = _read_json(manifest_path)
    if not isinstance(manifest, dict):
        raise ReviewValidationError(f"manifest 格式非法（应为对象）: {manifest_path}")
    batches = manifest.get("batches")
    if not isinstance(batches, list) or not batches:
        raise ReviewValidationError(f"manifest.batches 为空或格式非法: {manifest_path}")
    return manifest


def _load_worksheets(
    worksheets_dir: Path, manifest: dict, manifest_path: Path
) -> list[dict]:
    worksheets_dir = Path(worksheets_dir)
    referenced: set[Path] = set()
    ordered_batches: list[dict] = []
    for batch in manifest.get("batches") or []:
        if not isinstance(batch, dict):
            raise ReviewValidationError("manifest.batches 中存在非对象条目")
        batch_id = batch.get("batch_id")
        batch_type = batch.get("batch_type")
        if not batch_id:
            raise ReviewValidationError("manifest.batches 条目缺少 batch_id")
        if batch_type not in BATCH_TYPES:
            raise ReviewValidationError(
                f"manifest 批次 {batch_id} 的 batch_type 非法: {batch_type!r}"
            )
        json_file = batch.get("json_file") or f"{batch_id}.json"
        json_path = Path(json_file)
        if not json_path.is_absolute():
            json_path = worksheets_dir / json_path
        resolved = json_path.resolve()
        if resolved in referenced:
            raise ReviewValidationError(f"manifest 重复引用同一工作表: {json_file}")
        referenced.add(resolved)
        if not json_path.is_file():
            raise ReviewValidationError(f"缺少工作表文件: {json_path}")
        data = _read_json(json_path)
        if not isinstance(data, dict):
            raise ReviewValidationError(f"工作表格式非法: {json_path}")
        if data.get("schema") != WORKSHEET_SCHEMA:
            raise ReviewValidationError(
                f"工作表 schema 非法: {json_path}: {data.get('schema')!r}"
            )
        if data.get("batch_id") != batch_id:
            raise ReviewValidationError(
                f"工作表 batch_id 与 manifest 不一致: {json_path}: "
                f"{data.get('batch_id')!r} != {batch_id!r}"
            )
        if data.get("batch_type") != batch_type:
            raise ReviewValidationError(
                f"工作表 batch_type 与 manifest 不一致: {json_path}: "
                f"{data.get('batch_type')!r} != {batch_type!r}"
            )
        items = data.get("items")
        if not isinstance(items, list):
            raise ReviewValidationError(f"工作表 items 非列表: {json_path}")
        expected_count = batch.get("item_count")
        if expected_count is not None and len(items) != expected_count:
            raise ReviewValidationError(
                f"工作表条数与 manifest 不一致: {json_path}: "
                f"{len(items)} != {expected_count}"
            )
        ordered_batches.append(
            {"batch_id": batch_id, "batch_type": batch_type, "items": items}
        )

    if worksheets_dir.is_dir():
        manifest_resolved = Path(manifest_path).resolve()
        for path in sorted(worksheets_dir.glob("*.json")):
            resolved = path.resolve()
            if resolved == manifest_resolved or path.name == "manifest.json":
                continue
            if resolved not in referenced:
                raise ReviewValidationError(f"工作表未在 manifest 中登记: {path.name}")
    return ordered_batches


def _validate_worksheets(
    ordered_batches: list[dict],
) -> tuple[dict, dict, dict]:
    items_by_key: dict[str, dict] = {}
    human_fields_by_key: dict[str, tuple] = {}
    batch_for_key: dict[str, tuple[str, str]] = {}
    for batch in ordered_batches:
        batch_id = batch["batch_id"]
        batch_type = batch["batch_type"]
        for index, item in enumerate(batch["items"]):
            location = f"{batch_id}.items[{index}]"
            if not isinstance(item, dict):
                raise ReviewValidationError(f"工作表条目非对象: {location}")
            key = item.get("review_key")
            if not isinstance(key, str) or not key.strip():
                raise ReviewValidationError(f"工作表条目缺少 review_key: {location}")
            key = key.strip()
            prefix, sep, suffix = key.partition(":")
            if not sep or not suffix:
                raise ReviewValidationError(f"review_key 格式非法: {location}: {key!r}")
            expected_prefix = "review_item" if batch_type == "review_item" else "relation"
            if prefix != expected_prefix:
                raise ReviewValidationError(
                    f"review_key 前缀与 batch_type 不一致: {location}: {key!r}"
                )
            item_batch_type = item.get("batch_type")
            if item_batch_type is not None and item_batch_type != batch_type:
                raise ReviewValidationError(
                    f"条目 batch_type 与批次不一致: {location}: {item_batch_type!r}"
                )
            for field in FORBIDDEN_WORKSHEET_FIELDS:
                if field in item and not _is_blank(item[field]):
                    raise ReviewValidationError(
                        f"工作表不得包含 AI 建议字段 {field}: {key}: "
                        f"{item[field]!r}"
                    )

            raw_decision = item.get("human_decision")
            decision_value = (
                raw_decision.strip() if isinstance(raw_decision, str) else raw_decision
            )
            if decision_value in (None, ""):
                human_decision = None
            elif isinstance(decision_value, str) and decision_value in HUMAN_DECISIONS:
                human_decision = decision_value
            else:
                raise ReviewValidationError(
                    f"非法 human_decision 枚举: {key}: {raw_decision!r}"
                )

            reviewer = item.get("reviewer")
            reviewed_at = item.get("reviewed_at")
            human_note = item.get("human_note")
            if human_decision is not None:
                if not isinstance(reviewer, str) or not reviewer.strip():
                    raise ReviewValidationError(
                        f"human_decision 非空但 reviewer 为空/缺失: {key}"
                    )
                if not isinstance(reviewed_at, str) or not reviewed_at.strip():
                    raise ReviewValidationError(
                        f"human_decision 非空但 reviewed_at 为空/缺失: {key}"
                    )
                if not _parseable_timestamp(reviewed_at):
                    raise ReviewValidationError(
                        f"reviewed_at 时间不可解析: {key}: {reviewed_at!r}"
                    )

            human_tuple = (human_decision, human_note, reviewer, reviewed_at)
            if key in items_by_key:
                if human_tuple != human_fields_by_key[key]:
                    raise ReviewValidationError(
                        f"重复 review_key 且人工裁决/人工字段冲突: {key}: "
                        f"{human_fields_by_key[key]!r} != {human_tuple!r}"
                    )
                continue
            items_by_key[key] = item
            human_fields_by_key[key] = human_tuple
            batch_for_key[key] = (batch_id, batch_type)
    return items_by_key, human_fields_by_key, batch_for_key


def _resolve_suggestion_key(record: dict, path: Path, line_no: int) -> str:
    review_key = record.get("review_key")
    derived = None
    if not _is_blank(record.get("relation_id")):
        derived = f"relation:{record['relation_id']}"
    elif not _is_blank(record.get("item_id")):
        derived = f"review_item:{record['item_id']}"
    if _is_blank(review_key):
        key = derived
    else:
        key = str(review_key).strip()
        if derived and key != derived:
            raise ReviewValidationError(
                f"suggestion 的 review_key 与 id 字段不一致: {path.name}:{line_no}: "
                f"{key!r} != {derived!r}"
            )
    if not key:
        raise ReviewValidationError(
            f"suggestion 缺少 review_key / relation_id / item_id: {path.name}:{line_no}"
        )
    prefix, sep, suffix = key.partition(":")
    if not sep or not suffix or prefix not in ("relation", "review_item"):
        raise ReviewValidationError(
            f"suggestion review_key 格式非法: {path.name}:{line_no}: {key!r}"
        )
    return key


def _load_suggestions(
    suggestions_dir: Path,
    items_by_key: dict,
    batch_for_key: dict,
) -> dict[str, dict]:
    suggestions: dict[str, dict] = {}
    directory = Path(suggestions_dir)
    if not directory.is_dir():
        return suggestions
    for path in sorted(directory.glob("*.suggestions.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line_no, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ReviewValidationError(
                        f"suggestion JSONL 解析失败: {path.name}:{line_no}: {exc}"
                    ) from exc
                if not isinstance(record, dict):
                    raise ReviewValidationError(
                        f"suggestion 记录非对象: {path.name}:{line_no}"
                    )
                for field in FORBIDDEN_SUGGESTION_FIELDS:
                    if field in record:
                        raise ReviewValidationError(
                            f"suggestion 文件不得出现 {field} 字段: "
                            f"{path.name}:{line_no}"
                        )
                key = _resolve_suggestion_key(record, path, line_no)
                if key not in items_by_key:
                    raise ReviewValidationError(
                        f"suggestion 指向不存在于工作表的 review_key: "
                        f"{key!r}: {path.name}:{line_no}"
                    )
                batch_type = batch_for_key[key][1]
                allowed = (
                    REVIEW_ITEM_SUGGESTIONS
                    if batch_type == "review_item"
                    else RELATION_SUGGESTIONS
                )
                suggestion_value = record.get("suggestion")
                if not isinstance(suggestion_value, str) or suggestion_value not in allowed:
                    raise ReviewValidationError(
                        f"非法 suggestion 枚举: {key}: {suggestion_value!r} "
                        f"(允许: {', '.join(allowed)}; {path.name}:{line_no})"
                    )
                normalized = {
                    "suggestion": suggestion_value,
                    "suggestion_reason": record.get("reason"),
                    "suggestion_confidence": record.get("confidence"),
                    "target_should_be": record.get("target_should_be"),
                    "proposed_fix": record.get("proposed_fix"),
                }
                if key in suggestions and suggestions[key] != normalized:
                    raise ReviewValidationError(
                        f"同一 review_key 的 suggestion 重复且冲突: {key}: "
                        f"{path.name}:{line_no}"
                    )
                suggestions[key] = normalized
    return suggestions


def _build_decision_items(
    ordered_batches: list[dict],
    human_fields_by_key: dict,
    suggestions: dict[str, dict],
) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for batch in ordered_batches:
        for item in batch["items"]:
            key = str(item["review_key"]).strip()
            if key in seen:
                continue
            seen.add(key)
            human_decision, human_note, reviewer, reviewed_at = human_fields_by_key[key]
            suggestion = suggestions.get(key) or {}
            items.append(
                {
                    "review_key": key,
                    "batch_id": batch["batch_id"],
                    "batch_type": batch["batch_type"],
                    "paper_id": item.get("paper_id"),
                    "id": item.get("id") or key.partition(":")[2],
                    "id_field": item.get("id_field")
                    or (
                        "item_id"
                        if batch["batch_type"] == "review_item"
                        else "relation_id"
                    ),
                    "relation_type": item.get("relation_type"),
                    "join_status": item.get("join_status"),
                    "suggestion": suggestion.get("suggestion"),
                    "suggestion_reason": suggestion.get("suggestion_reason"),
                    "suggestion_confidence": suggestion.get("suggestion_confidence"),
                    "target_should_be": suggestion.get("target_should_be"),
                    "proposed_fix": suggestion.get("proposed_fix"),
                    "human_decision": human_decision,
                    "human_note": human_note,
                    "reviewer": reviewer,
                    "reviewed_at": reviewed_at,
                    "resolved_target": item.get("resolved_target"),
                    "final_action": item.get("final_action"),
                }
            )
    return items


def _build_stats(items: list[dict]) -> tuple[dict, dict]:
    by_type = {
        batch_type: {
            "total": 0,
            "CONFIRMED": 0,
            "REJECTED": 0,
            "HOLD": 0,
            "pending": 0,
        }
        for batch_type in BATCH_TYPES
    }
    suggestion_by_type = {
        batch_type: {"with_suggestion": 0, "missing_suggestion": 0}
        for batch_type in BATCH_TYPES
    }
    missing_keys: dict[str, list[str]] = {batch_type: [] for batch_type in BATCH_TYPES}
    for item in items:
        batch_type = item["batch_type"]
        decision_bucket = by_type[batch_type]
        decision_bucket["total"] += 1
        decision = item["human_decision"]
        if decision is None:
            decision_bucket["pending"] += 1
        else:
            decision_bucket[decision] += 1
        suggestion_bucket = suggestion_by_type[batch_type]
        if item["suggestion"] is None:
            suggestion_bucket["missing_suggestion"] += 1
            missing_keys[batch_type].append(item["review_key"])
        else:
            suggestion_bucket["with_suggestion"] += 1

    decision_totals = {
        key: sum(by_type[batch_type][key] for batch_type in BATCH_TYPES)
        for key in ("total", "CONFIRMED", "REJECTED", "HOLD", "pending")
    }
    suggestion_totals = {
        key: sum(suggestion_by_type[batch_type][key] for batch_type in BATCH_TYPES)
        for key in ("with_suggestion", "missing_suggestion")
    }
    stats = {
        "by_batch_type": by_type,
        "totals": decision_totals,
        "suggestion_coverage": {
            "by_batch_type": suggestion_by_type,
            "totals": suggestion_totals,
        },
    }
    return stats, missing_keys


def _md_cell(value) -> str:
    if value is None:
        return "—"
    text = str(value).replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")
    return text if text else "—"


def _render_markdown(payload: dict) -> str:
    stats = payload["stats"]
    by_type = stats["by_batch_type"]
    totals = stats["totals"]
    coverage = stats["suggestion_coverage"]
    missing_keys = payload["missing_suggestion_review_keys"]
    lines = [
        "# 人工复核决策汇总 v1",
        "",
        f"- schema: `{DECISIONS_SCHEMA}`",
        f"- 条目总数: {totals['total']}",
        "- 说明: `suggestion` 仅来自 `review_suggestions/*.suggestions.jsonl`，"
        "`human_decision` 仅来自工作表 JSON 的人工填写；两者分字段保存，"
        "不会互相覆盖，也不会自动转换。",
        "",
        "## 裁决统计（按 batch_type）",
        "",
        "| batch_type | total | CONFIRMED | REJECTED | HOLD | pending |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for batch_type in BATCH_TYPES:
        bucket = by_type[batch_type]
        lines.append(
            f"| {batch_type} | {bucket['total']} | {bucket['CONFIRMED']} | "
            f"{bucket['REJECTED']} | {bucket['HOLD']} | {bucket['pending']} |"
        )
    lines.append(
        f"| 合计 | {totals['total']} | {totals['CONFIRMED']} | "
        f"{totals['REJECTED']} | {totals['HOLD']} | {totals['pending']} |"
    )
    lines.extend(
        [
            "",
            "## Suggestion 覆盖（按 batch_type）",
            "",
            "| batch_type | with_suggestion | missing_suggestion |",
            "| --- | --- | --- |",
        ]
    )
    for batch_type in BATCH_TYPES:
        bucket = coverage["by_batch_type"][batch_type]
        lines.append(
            f"| {batch_type} | {bucket['with_suggestion']} | "
            f"{bucket['missing_suggestion']} |"
        )
    lines.append(
        f"| 合计 | {coverage['totals']['with_suggestion']} | "
        f"{coverage['totals']['missing_suggestion']} |"
    )
    lines.extend(["", "## 缺失 suggestion 的条目", ""])
    any_missing = False
    for batch_type in BATCH_TYPES:
        keys = missing_keys.get(batch_type) or []
        if not keys:
            continue
        any_missing = True
        lines.append(f"- `{batch_type}`（{len(keys)} 条）：")
        for key in keys:
            lines.append(f"  - `{key}`")
    if not any_missing:
        lines.append("- 无")
    lines.extend(
        [
            "",
            "## 条目明细",
            "",
            "| review_key | batch_type | paper_id | suggestion | human_decision | "
            "reviewer | reviewed_at | human_note |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for item in payload["items"]:
        lines.append(
            "| {key} | {batch_type} | {paper_id} | {suggestion} | {decision} | "
            "{reviewer} | {reviewed_at} | {note} |".format(
                key=_md_cell(item.get("review_key")),
                batch_type=_md_cell(item.get("batch_type")),
                paper_id=_md_cell(item.get("paper_id")),
                suggestion=_md_cell(item.get("suggestion")),
                decision=_md_cell(item.get("human_decision")),
                reviewer=_md_cell(item.get("reviewer")),
                reviewed_at=_md_cell(item.get("reviewed_at")),
                note=_md_cell(item.get("human_note")),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def merge_decisions(
    *,
    worksheets_dir: Path = DEFAULT_WORKSHEETS_DIR,
    suggestions_dir: Path = DEFAULT_SUGGESTIONS_DIR,
    manifest_path: Path | None = None,
    output_json: Path = DEFAULT_OUTPUT_JSON,
    output_md: Path = DEFAULT_OUTPUT_MD,
) -> dict:
    worksheets_dir = Path(worksheets_dir)
    suggestions_dir = Path(suggestions_dir)
    output_json = Path(output_json)
    output_md = Path(output_md)
    if manifest_path is None:
        manifest_path = worksheets_dir / "manifest.json"
    manifest_path = Path(manifest_path)

    manifest = _load_manifest(manifest_path)
    ordered_batches = _load_worksheets(worksheets_dir, manifest, manifest_path)
    items_by_key, human_fields_by_key, batch_for_key = _validate_worksheets(
        ordered_batches
    )
    suggestions = _load_suggestions(
        suggestions_dir, items_by_key, batch_for_key
    )
    items = _build_decision_items(ordered_batches, human_fields_by_key, suggestions)
    stats, missing_keys = _build_stats(items)
    payload = {
        "schema": DECISIONS_SCHEMA,
        "items": items,
        "stats": stats,
        "missing_suggestion_review_keys": missing_keys,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    output_md.write_text(_render_markdown(payload), encoding="utf-8")
    return {
        "output_json": output_json,
        "output_md": output_md,
        "item_count": len(items),
        "stats": stats,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="合并复核裁决与 AI 建议（分字段保留）")
    parser.add_argument("--worksheets-dir", type=Path, default=DEFAULT_WORKSHEETS_DIR)
    parser.add_argument("--suggestions-dir", type=Path, default=DEFAULT_SUGGESTIONS_DIR)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--output-json", type=Path, default=DEFAULT_OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=DEFAULT_OUTPUT_MD)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    try:
        result = merge_decisions(
            worksheets_dir=args.worksheets_dir,
            suggestions_dir=args.suggestions_dir,
            manifest_path=args.manifest,
            output_json=args.output_json,
            output_md=args.output_md,
        )
    except ReviewValidationError as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"output_json: {result['output_json']}")
    print(f"output_md: {result['output_md']}")
    print(f"items: {result['item_count']}")
    stats = result["stats"]
    for batch_type in BATCH_TYPES:
        bucket = stats["by_batch_type"][batch_type]
        coverage = stats["suggestion_coverage"]["by_batch_type"][batch_type]
        print(
            f"  {batch_type}: total={bucket['total']} "
            f"CONFIRMED={bucket['CONFIRMED']} REJECTED={bucket['REJECTED']} "
            f"HOLD={bucket['HOLD']} pending={bucket['pending']} "
            f"with_suggestion={coverage['with_suggestion']} "
            f"missing_suggestion={coverage['missing_suggestion']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
