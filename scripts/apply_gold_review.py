"""读取人工填写的 gold_review.csv，更新 eval/gold.json 的 verified 字段。

严格按人工 verdict 映射，不做自动推断：
- ok / yes / pass / true / 通过 → verified=true
- reject / no / fail / false / 不通过 / 否 → verified=false
- 留空 → 保持原值（未复核）
不修改题目与 gold chunk ID。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from _bootstrap import ROOT  # noqa: F401
except ImportError:
    ROOT = Path(__file__).resolve().parents[1]

EVAL_DIR = ROOT / "eval"
DEFAULT_INPUT = ROOT / "storage" / "logs" / "gold_review.csv"
TRUE_VERDICTS = {"ok", "yes", "pass", "true", "1", "通过", "是"}
FALSE_VERDICTS = {"reject", "no", "fail", "false", "0", "不通过", "否"}


def _gold_digest(gold_payload: dict) -> str:
    encoded = json.dumps(gold_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def apply_review(csv_path: Path, eval_dir: Path = EVAL_DIR) -> dict:
    gold_path = eval_dir / "gold.json"
    splits_path = eval_dir / "splits.json"
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    items = gold["items"]
    by_id = {item["id"]: item for item in items}
    updated_true = 0
    updated_false = 0
    unchanged = 0
    skipped = 0
    unknown_ids: list[str] = []
    invalid_verdicts: list[dict] = []
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for line_no, row in enumerate(reader, start=2):
            item_id = (row.get("id") or "").strip()
            verdict = (row.get("verdict") or "").strip().casefold()
            if not item_id:
                skipped += 1
                continue
            item = by_id.get(item_id)
            if item is None:
                unknown_ids.append(item_id)
                skipped += 1
                continue
            if not verdict:
                unchanged += 1
                continue
            if verdict in TRUE_VERDICTS:
                new_value = True
            elif verdict in FALSE_VERDICTS:
                new_value = False
            else:
                invalid_verdicts.append(
                    {"line": line_no, "id": item_id, "verdict": row.get("verdict")}
                )
                continue
            old_value = bool(item.get("verified"))
            if new_value != old_value:
                if new_value:
                    updated_true += 1
                else:
                    updated_false += 1
                item["verified"] = new_value
                note = (row.get("note") or "").strip()
                if note:
                    item["review_note"] = note
            else:
                unchanged += 1
    temp = gold_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(gold, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(gold_path)
    if splits_path.is_file():
        splits = json.loads(splits_path.read_text(encoding="utf-8"))
        splits["gold_sha256"] = _gold_digest(gold)
        splits["reviews_applied_at_utc"] = datetime.now(timezone.utc).isoformat()
        temp = splits_path.with_suffix(".json.tmp")
        temp.write_text(
            json.dumps(splits, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temp.replace(splits_path)
    return {
        "total_items": len(items),
        "verified_total": sum(1 for item in items if item.get("verified")),
        "updated_true": updated_true,
        "updated_false": updated_false,
        "unchanged": unchanged,
        "skipped": skipped,
        "unknown_ids": unknown_ids,
        "invalid_verdicts": invalid_verdicts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--eval-dir", default=str(EVAL_DIR))
    args = parser.parse_args()
    csv_path = Path(args.input)
    if not csv_path.is_absolute():
        csv_path = ROOT / csv_path
    if not csv_path.is_file():
        print(f"找不到复核表: {csv_path}", file=sys.stderr)
        return 1
    eval_dir = Path(args.eval_dir)
    if not eval_dir.is_absolute():
        eval_dir = ROOT / eval_dir
    result = apply_review(csv_path, eval_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["invalid_verdicts"]:
        print("存在无法识别的 verdict（仅允许 ok/reject 或留空）", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
