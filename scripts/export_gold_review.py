"""导出本地人工复核表 storage/logs/gold_review.csv（不入库）。

本脚本只生成表格，不修改 eval/gold.json，也不会自动把任何题标为 verified。
人工填写 verdict 列（ok=通过 / reject=不通过；留空=未复核）与 note 后，
再运行 scripts/apply_gold_review.py。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

try:
    from _bootstrap import ROOT  # noqa: F401
except ImportError:
    ROOT = Path(__file__).resolve().parents[1]

from src.chunking.store import load_artifacts

EVAL_DIR = ROOT / "eval"
DEFAULT_OUTPUT = ROOT / "storage" / "logs" / "gold_review.csv"
SNIPPET_CHARS = 240
COLUMNS = (
    "id",
    "paper_id",
    "split",
    "origin",
    "question",
    "gold_chunk_ids",
    "gold_chunk_snippets",
    "verified",
    "verdict",
    "note",
)
VERDICT_HINT = "verdict 填 ok=通过 / reject=不通过；留空=未复核"


def _chunk_map() -> dict[str, str]:
    try:
        children, _parents, _report = load_artifacts()
    except Exception:  # noqa: BLE001 — 缺切块产物时仍可导出题目，片段留空
        return {}
    return {chunk.chunk_id: chunk.content for chunk in children}


def export(output: Path, *, force: bool = False) -> dict:
    gold_path = EVAL_DIR / "gold.json"
    if not gold_path.is_file():
        raise FileNotFoundError(f"缺少 {gold_path}，请先运行 scripts/convert_gold_to_eval.py")
    if output.is_file() and not force:
        raise FileExistsError(
            f"{output} 已存在；为避免覆盖已填写的人工复核结果，请先备份/移走，或加 --force"
        )
    items = json.loads(gold_path.read_text(encoding="utf-8"))["items"]
    contents = _chunk_map()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS))
        writer.writeheader()
        missing = 0
        for item in items:
            snippets: list[str] = []
            for chunk_id in item["gold_chunk_ids"]:
                text = contents.get(chunk_id)
                if text is None:
                    missing += 1
                    snippets.append("[MISSING_CHUNK]")
                else:
                    clean = " ".join(text.split())
                    snippets.append(clean[:SNIPPET_CHARS] + ("…" if len(clean) > SNIPPET_CHARS else ""))
            writer.writerow(
                {
                    "id": item["id"],
                    "paper_id": item["paper_id"],
                    "split": item["split"],
                    "origin": item.get("origin", ""),
                    "question": item["question"],
                    "gold_chunk_ids": "|".join(item["gold_chunk_ids"]),
                    "gold_chunk_snippets": " || ".join(snippets),
                    "verified": bool(item.get("verified")),
                    "verdict": "",
                    "note": "",
                }
            )
    return {
        "output": str(output),
        "rows": len(items),
        "missing_chunk_snippets": missing,
        "hint": VERDICT_HINT,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--force", action="store_true", help="覆盖已存在的复核表")
    args = parser.parse_args()
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    try:
        result = export(output, force=args.force)
    except (FileExistsError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
