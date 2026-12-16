"""把历史 gold 文件转换为统一的受版本控制评测集（eval/gold.json + eval/splits.json）。

只保存问题、论文 ID、gold chunk ID 与哈希，不保存论文正文，不修改原文件。
划分规则：
- P001–P010 → dev，P011–P019 → heldout；
- P002 的专有探针题全部归 dev；
- 题目 ID 或 gold chunk ID 在 docs/ 与 scripts/ 诊断/调参记录里出现过的题归 dev（见 splits.json 证据）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from _bootstrap import ROOT  # noqa: F401
except ImportError:
    ROOT = Path(__file__).resolve().parents[1]

GOLD_DIR = ROOT / "data" / "evaluation"
EVAL_DIR = ROOT / "eval"
DEV_PAPERS = {f"P{i:03d}" for i in range(1, 11)}
HELDOUT_PAPERS = {f"P{i:03d}" for i in range(11, 20)}
TARGET_HELDOUT_QUESTIONS = 30

SOURCES = (
    ("s24", "s24_gold.json", "probes"),
    ("s29_heldout", "s29_heldout.json", "probes"),
    ("s29_eval19", "s29_eval19_v2.json", "tasks"),
)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def file_sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _scan_corpus() -> dict[str, str]:
    files: dict[str, str] = {}
    for pattern, base in (("*.md", ROOT / "docs"), ("*.py", ROOT / "scripts")):
        for path in sorted(base.rglob(pattern)):
            if not path.is_file():
                continue
            try:
                files[path.relative_to(ROOT).as_posix()] = path.read_text(
                    encoding="utf-8", errors="ignore"
                )
            except OSError:
                continue
    return files


def _find_hits(
    token: str,
    corpus: dict[str, str],
    *,
    regex: bool,
) -> list[str]:
    if not token:
        return []
    if regex:
        pattern = re.compile(
            rf"(?<![A-Za-z0-9_:-]){re.escape(token)}(?![A-Za-z0-9_:-])"
        )
    else:
        pattern = re.compile(re.escape(token))
    hits: list[str] = []
    for rel, text in corpus.items():
        match = pattern.search(text)
        if match is None:
            continue
        line = text.count("\n", 0, match.start()) + 1
        hits.append(f"{rel}:{line}")
    return hits


def convert(*, skip_leakage_scan: bool = False) -> tuple[dict, dict]:
    sources_meta: dict[str, str] = {}
    items: list[dict] = []
    corpus = {} if skip_leakage_scan else _scan_corpus()
    moved: list[dict] = []

    for origin, filename, key in SOURCES:
        path = GOLD_DIR / filename
        raw = path.read_bytes()
        sources_meta[filename] = sha256_bytes(raw)
        payload = json.loads(raw.decode("utf-8"))
        paper_default = payload.get("paper_id")
        for row in payload.get(key) or []:
            paper_id = str(row.get("paper_id") or paper_default or "").strip()
            raw_id = str(
                row.get("probe_id")
                or (
                    f"{row.get('paper_id')}:{row.get('field')}"
                    if row.get("field")
                    else row.get("id")
                )
                or ""
            )
            question = str(row["question"]).strip()
            gold = [str(item) for item in row.get("gold_chunk_ids") or []]
            if not paper_id or not raw_id or not question or not gold:
                raise ValueError(f"原始题目字段不完整: {origin} {raw_id!r}")
            item_id = f"{origin}:{raw_id}"
            if any(existing["id"] == item_id for existing in items):
                raise ValueError(f"统一 ID 冲突: {item_id}")
            # 先按论文规则，再叠加 P002 特例与诊断泄漏证据。
            if paper_id in DEV_PAPERS:
                split, reason = "dev", "paper_rule"
            elif paper_id in HELDOUT_PAPERS:
                split, reason = "heldout", "paper_rule"
            else:
                raise ValueError(f"未知论文 ID: {paper_id}")
            if paper_id == "P002":
                split, reason = "dev", "p002_all_dev"
            if not skip_leakage_scan:
                matched: list[str] = []
                evidence: list[str] = []
                for chunk_id in gold:
                    hits = _find_hits(chunk_id, corpus, regex=False)
                    if hits:
                        matched.append(f"gold_chunk:{chunk_id}")
                        evidence.extend(hits)
                qid_hits = _find_hits(raw_id, corpus, regex=True)
                if qid_hits:
                    matched.append(f"question_id:{raw_id}")
                    evidence.extend(qid_hits)
                if matched:
                    evidence = sorted(set(evidence))
                    moved.append(
                        {
                            "id": item_id,
                            "paper_id": paper_id,
                            "matched": matched,
                            "evidence": evidence,
                            "previous_split": split,
                        }
                    )
                    if split != "dev" or reason != "p002_all_dev":
                        split, reason = "dev", "seen_in_diagnostics"
                    else:
                        reason = "p002_all_dev_and_seen_in_diagnostics"
            items.append(
                {
                    "id": item_id,
                    "paper_id": paper_id,
                    "question": question,
                    "gold_chunk_ids": gold,
                    "verified": False,
                    "split": split,
                    "origin": origin,
                    "source_id": raw_id,
                    "question_sha256": sha256_text(question),
                    "gold_chunk_ids_sha256": sha256_text("\n".join(gold)),
                }
            )

    counts = {
        "all": len(items),
        "dev": sum(1 for item in items if item["split"] == "dev"),
        "heldout": sum(1 for item in items if item["split"] == "heldout"),
    }
    by_origin: dict[str, dict[str, int]] = {}
    by_paper: dict[str, dict[str, int]] = {}
    for item in items:
        bucket = by_origin.setdefault(item["origin"], {"all": 0, "dev": 0, "heldout": 0})
        bucket["all"] += 1
        bucket[item["split"]] += 1
        paper_bucket = by_paper.setdefault(
            item["paper_id"], {"all": 0, "dev": 0, "heldout": 0}
        )
        paper_bucket["all"] += 1
        paper_bucket[item["split"]] += 1

    heldout_items = [item for item in items if item["split"] == "heldout"]
    heldout_papers = sorted({item["paper_id"] for item in heldout_items})
    contaminated = bool(
        any(entry["previous_split"] == "heldout" for entry in moved)
    )
    needed = max(0, TARGET_HELDOUT_QUESTIONS - len(heldout_items))
    gold_payload = {
        "schema": 1,
        "note": "由 scripts/convert_gold_to_eval.py 生成；只含题目与 gold chunk ID，不含正文。",
        "sources": sources_meta,
        "items": items,
    }
    splits_payload = {
        "schema": 1,
        "gold_sha256": sha256_text(
            json.dumps(gold_payload, ensure_ascii=False, sort_keys=True)
        ),
        "rules": {
            "dev_papers": sorted(DEV_PAPERS),
            "heldout_papers": sorted(HELDOUT_PAPERS),
            "p002_probes_always_dev": True,
            "seen_in_docs_or_scripts_always_dev": not skip_leakage_scan,
        },
        "counts": counts,
        "by_origin": by_origin,
        "by_paper": by_paper,
        "leakage": {
            "scanned": [] if skip_leakage_scan else ["docs/**/*.md", "scripts/**/*.py"],
            "matched_items": moved,
            "heldout_was_contaminated": contaminated,
            "heldout_remaining_questions": len(heldout_items),
            "heldout_remaining_papers": heldout_papers,
            "target_heldout_questions": TARGET_HELDOUT_QUESTIONS,
            "new_heldout_questions_needed_for_target": needed,
            "note": (
                "部分留出题在 S24–S30 诊断/调参文档或脚本中出现过，已全部移入开发集；"
                "留出集当前只包含未被这些记录提及的题。"
                if contaminated or moved
                else "未发现留出题出现在 docs/ 或 scripts/ 诊断记录中。"
            ),
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return gold_payload, splits_payload


def _save_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=str(EVAL_DIR))
    parser.add_argument(
        "--skip-leakage-scan",
        action="store_true",
        help="仅按论文规则划分，不做 docs/scripts 泄漏扫描（用于调试）",
    )
    args = parser.parse_args()
    out_dir = Path(args.output_dir)
    gold, splits = convert(skip_leakage_scan=args.skip_leakage_scan)
    _save_json(out_dir / "gold.json", gold)
    _save_json(out_dir / "splits.json", splits)
    print(
        f"items={len(gold['items'])} dev={splits['counts']['dev']} "
        f"heldout={splits['counts']['heldout']}"
    )
    print(f"leakage_moved={len(splits['leakage']['matched_items'])}")
    print(
        f"heldout_papers={splits['leakage']['heldout_remaining_papers']} "
        f"needed_for_{TARGET_HELDOUT_QUESTIONS}={splits['leakage']['new_heldout_questions_needed_for_target']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
