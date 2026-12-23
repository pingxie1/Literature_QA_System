"""19 篇图谱生成（S18）：A 种子通道 + C CITES 通道，只写 shadow 目录。

计划原文要求 ``--shadow`` 产物落 ``data/graph/v2/_shadow/``，**不覆盖**人工产物。
本脚本把这条约束写死在路径上：输出目录由 ``SHADOW_DIR`` 决定，没有任何参数能指向
``data/graph/v1`` 或语料库里的 ``知识图谱/``。

合并层必须重编号：A 通道的关系是 ``{pid}_R001…``，C 通道也从 ``R001`` 开始；
两者的 ``review_items`` 同样都从 ``REV001`` 起。不重编号就会出现同 id 的两条关系，
校验器不查 id 唯一性，错会被静默带进下游。

用法：

    E:/anaconda/python.exe scripts/extract_graph.py --paper P001 --shadow
    E:/anaconda/python.exe scripts/extract_graph.py --all --skip-llm

产物：``data/graph/v2/_shadow/{paper_id}_auto.json``
报告：``data/graph/v2/_shadow/shadow_report.json``（含 P001 与基线的 CITES IoU）

退出码：0 = 全部 error=0；1 = 有 error；2 = 缺输入。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.chunking.store import load_artifacts
from src.extraction.cites_channel import build_cites
from src.extraction.merge import cites_iou, merge_channels
from src.extraction.seed_channel import build_for_paper
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.paths import GRAPH_DIR, PROJECT_ROOT

#: 唯一允许的产物目录。人工产物在 ``data/graph/v1``，语料库基线在项目外。
SHADOW_DIR = GRAPH_DIR / "v2" / "_shadow"

EXTRACTION_DIR = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息"
BASELINE_DIR = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "知识图谱"


def _load_extraction(paper_id: str) -> dict | None:
    for path in sorted(EXTRACTION_DIR.glob(f"{paper_id}_*.json")):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
    return None


def _paper_ids() -> list[str]:
    ids: set[str] = set()
    for path in sorted(EXTRACTION_DIR.glob("P*_*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        paper_id = str(((doc.get("paper") or {}).get("paper_id")) or "")
        if paper_id:
            ids.add(paper_id)
    return sorted(ids)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="A+C 图谱生成（只写 shadow）")
    parser.add_argument("--paper", default="", help="论文编号，如 P001")
    parser.add_argument("--all", action="store_true", help="全部可找到的论文")
    parser.add_argument(
        "--shadow",
        action="store_true",
        help="落 data/graph/v2/_shadow/（默认行为，保留参数与计划对齐）",
    )
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="跳过 LLM 抽取。当前管道没有 LLM 环节，此参数为空操作",
    )
    args = parser.parse_args()

    if not EXTRACTION_DIR.is_dir():
        print(f"找不到抽取产物目录：{EXTRACTION_DIR}")
        return 2
    if args.all:
        paper_ids = _paper_ids()
    elif args.paper:
        paper_ids = [args.paper]
    else:
        parser.error("必须给出 --paper 或 --all")
    if not paper_ids:
        print("没有可处理的论文")
        return 2

    chunks, _, _ = load_artifacts()
    SHADOW_DIR.mkdir(parents=True, exist_ok=True)

    baseline_path = BASELINE_DIR / "P001_graph.json"
    baseline_sha = _sha256(baseline_path) if baseline_path.is_file() else ""
    baseline = (
        json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.is_file() else {}
    )

    report_path = SHADOW_DIR / "shadow_report.json"
    # 按 paper_id 合并已有报告：单篇运行（``--paper P001``）不能把 19 篇报告冲成 1 篇
    known: dict[str, dict] = {}
    if report_path.is_file():
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            for item in previous.get("papers") or []:
                known[str(item.get("paper_id"))] = item
        except (OSError, json.JSONDecodeError):
            pass

    exit_code = 0
    entries: list[dict] = []

    for paper_id in paper_ids:
        extraction = _load_extraction(paper_id)
        if extraction is None:
            print(f"[{paper_id}] 缺少抽取产物，跳过")
            exit_code = max(exit_code, 2)
            continue
        own = [chunk for chunk in chunks if chunk.paper_id == paper_id]
        if not own:
            print(f"[{paper_id}] 切块产物里没有该篇，跳过")
            exit_code = max(exit_code, 2)
            continue

        seed = build_for_paper(paper_id, extraction)
        cites = build_cites(paper_id, own)
        doc = merge_channels(paper_id, seed, cites)
        report = validate_doc(
            doc, build_context(paper_id, PROFILE_AUTO), profile=PROFILE_AUTO
        )
        final = report.patched_doc if report.patched_doc is not None else doc

        target = SHADOW_DIR / f"{paper_id}_auto.json"
        with io.open(target, "w", encoding="utf-8") as handle:
            json.dump(final, handle, ensure_ascii=False, indent=1)

        entry = {
            "paper_id": paper_id,
            "entities": len(final.get("entities") or []),
            "relations": len(final.get("relations") or []),
            "cites": len(cites.relations),
            "proposes": sum(
                1
                for relation in final.get("relations") or []
                if relation.get("relation_type") == "PROPOSES"
            ),
            "alias_mode": seed.mode,
            "reviews": len(final.get("review_items") or []),
            "errors": [issue.as_dict() for issue in report.errors],
            "warnings": len(report.warnings),
            "written": str(target),
        }
        if paper_id == "P001" and baseline:
            entry["cites_iou"] = cites_iou(final, baseline)
            entry["proposes_names"] = sorted(
                str(entity.get("canonical_name") or "")
                for entity in final.get("entities") or []
                if any(
                    relation.get("relation_type") == "PROPOSES"
                    and relation.get("target_entity_id") == entity.get("entity_id")
                    for relation in final.get("relations") or []
                )
            )
        entries.append(entry)
        known[paper_id] = entry

        if report.errors:
            exit_code = max(exit_code, 1)
        flag = "OK " if not report.errors else "ERR"
        iou = f" IoU={entry['cites_iou']['iou']:.4f}" if entry.get("cites_iou") else ""
        print(
            f"{flag} {paper_id} mode={seed.mode:10s} 实体 {entry['entities']:4d} "
            f"关系 {entry['relations']:4d}（CITES {entry['cites']:4d}）"
            f" warning {entry['warnings']:3d}{iou}"
        )

    if baseline_path.is_file():
        after = _sha256(baseline_path)
        unchanged = after == baseline_sha
    else:
        unchanged = True

    papers = sorted(known.values(), key=lambda item: item["paper_id"])
    payload = {
        "papers": papers,
        "totals": {
            "papers": len(papers),
            "entities": sum(item["entities"] for item in papers),
            "relations": sum(item["relations"] for item in papers),
            "cites": sum(item["cites"] for item in papers),
            "errors": sum(len(item["errors"]) for item in papers),
            "warnings": sum(item["warnings"] for item in papers),
        },
        "baseline_unchanged": unchanged,
        "baseline_sha256": baseline_sha,
    }
    with io.open(report_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)

    print(
        f"\n合计 {payload['totals']['papers']} 篇：实体 {payload['totals']['entities']}，"
        f"关系 {payload['totals']['relations']}（CITES {payload['totals']['cites']}），"
        f"error {payload['totals']['errors']}，warning {payload['totals']['warnings']}"
    )
    print(f"人工基线未改动：{unchanged}  sha256={baseline_sha[:16]}…")
    print(f"报告 → {report_path}（累计 {len(papers)} 篇）")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
