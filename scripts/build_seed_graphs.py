"""A 种子通道批量构建（S16.5）：19 篇一次跑完，落盘并送 R1–R13。

自建模式（``--mode self_named`` 或缺省 ``auto`` 下的无表论文）让 A 通道不再只覆盖
P001：其余 18 篇没有人工图谱，按输入方法名自建 ``{paper_id}_Mnnn`` 实体。

用法：

    # 全量 19 篇，有表用表、无表自建
    E:/anaconda/python.exe scripts/build_seed_graphs.py --all

    # 强制自建（不看 P001 的人工表），用于两模式对照
    E:/anaconda/python.exe scripts/build_seed_graphs.py --paper P001 --mode self_named

    # 只校验不落盘
    E:/anaconda/python.exe scripts/build_seed_graphs.py --all --no-write

产物：``data/graph/_seed/{paper_id}_A.json``（纯 A 通道，与图谱产物同形）
汇总：``data/graph/_seed/seed_report.json``（计数 + 每篇 warning 分规则）

退出码：0 = 全部 error=0；1 = 有 error；2 = 找不到输入。
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.extraction.seed_channel import build_for_paper
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.paths import GRAPH_DIR, PROJECT_ROOT

EXTRACTION_DIR = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息"
DEFAULT_OUT = GRAPH_DIR / "_seed"

#: 抽取产物的 ``name`` 常是中文描述（「BM25 检索基线」），自建模式原样搬为
#: ``canonical_name``。这里只**计数**供后续对齐层评估，不做任何自动改名。
CJK = re.compile(r"[\u4e00-\u9fff]")


def _load(paper_id: str) -> dict | None:
    for path in sorted(EXTRACTION_DIR.glob(f"{paper_id}_*.json")):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
    return None


def _paper_ids() -> list[str]:
    """按抽取产物目录枚举论文，而不是扫已有图谱——18 篇本来就没有图谱。"""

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


def _warnings_by_rule(report) -> dict[str, int]:
    counted: dict[str, int] = {}
    for issue in report.warnings:
        key = f"{issue.rule}:{issue.code}"
        counted[key] = counted.get(key, 0) + 1
    return counted


def main() -> int:
    parser = argparse.ArgumentParser(description="A 种子通道批量构建")
    parser.add_argument("--paper", default="", help="论文编号，如 P001")
    parser.add_argument("--all", action="store_true", help="全部可找到的论文")
    parser.add_argument(
        "--mode",
        default="auto",
        choices=["auto", "aligned", "self_named"],
        help="auto=有表用表/无表自建（默认）",
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="产物目录")
    parser.add_argument("--no-write", action="store_true", help="只校验，不落盘")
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

    out_dir = Path(args.out)
    if not args.no_write:
        out_dir.mkdir(parents=True, exist_ok=True)

    summary_path = out_dir / "seed_report.json"
    # 按 ``paper_id:mode`` 合并已有报告：``--paper P001 --mode self_named`` 只应更新
    # 这一条，不能把上一次 ``--all`` 的 19 篇报告覆盖成 1 篇。
    known: dict[str, dict] = {}
    if summary_path.is_file():
        try:
            previous = json.loads(summary_path.read_text(encoding="utf-8"))
            for item in previous.get("papers") or []:
                known[f"{item.get('paper_id')}:{item.get('mode')}"] = item
        except (OSError, json.JSONDecodeError):
            pass

    exit_code = 0
    entries: list[dict] = []

    for paper_id in paper_ids:
        extraction = _load(paper_id)
        if extraction is None:
            print(f"[{paper_id}] 缺少抽取产物，跳过")
            exit_code = max(exit_code, 2)
            continue

        result = build_for_paper(paper_id, extraction, mode=args.mode)
        report = validate_doc(
            result.doc, build_context(paper_id, PROFILE_AUTO), profile=PROFILE_AUTO
        )
        patched = report.patched_doc
        doc = patched if patched is not None else result.doc
        written = ""
        if not args.no_write:
            # 文件名带模式：``P001_A_aligned.json`` 与 ``P001_A_self_named.json`` 并存，
            # 否则 ``--mode self_named`` 会把已经验收过的对齐产物悄悄覆盖掉。
            target = out_dir / f"{paper_id}_A_{result.mode}.json"
            with io.open(target, "w", encoding="utf-8") as handle:
                json.dump(doc, handle, ensure_ascii=False, indent=1)
            written = str(target)

        methods = [
            entity for entity in doc.get("entities") or []
            if entity.get("entity_type") == "Method"
        ]
        with_cjk = [
            entity for entity in methods
            if CJK.search(str(entity.get("canonical_name") or ""))
        ]
        with_alias = [entity for entity in methods if entity.get("aliases")]

        by_rule = _warnings_by_rule(report)
        entry = {
            "paper_id": paper_id,
            "mode": result.mode,
            "entities": len(doc.get("entities") or []),
            "relations": len(doc.get("relations") or []),
            "review_items": len(doc.get("review_items") or []),
            "method_names": len(methods),
            "method_names_with_cjk": len(with_cjk),
            "method_names_with_alias": len(with_alias),
            "alias_count": sum(len(entity.get("aliases") or []) for entity in methods),
            "names_with_cjk": [
                str(entity.get("canonical_name") or "")[:80] for entity in with_cjk
            ],
            "errors": [issue.as_dict() for issue in report.errors],
            "warnings": len(report.warnings),
            "warnings_by_rule": by_rule,
            "written": written,
            "seed": result.stats.as_dict(),
        }
        entries.append(entry)
        known[f"{paper_id}:{result.mode}"] = entry
        if report.errors:
            exit_code = max(exit_code, 1)

        flag = "OK " if not report.errors else "ERR"
        warn = ", ".join(f"{key}×{value}" for key, value in by_rule.items()) or "-"
        print(
            f"{flag} {paper_id} mode={result.mode:10s} "
            f"实体 {entry['entities']:3d} 关系 {entry['relations']:3d} "
            f"review {entry['review_items']:2d} "
            f"中文名 {len(with_cjk):2d}/{len(methods):2d} warning[{warn}]"
        )

    totals = {
        "papers": len(known),
        "entities": sum(item.get("entities", 0) for item in known.values()),
        "relations": sum(item.get("relations", 0) for item in known.values()),
        "reviews": sum(item.get("review_items", 0) for item in known.values()),
        "error": sum(len(item.get("errors") or []) for item in known.values()),
        "warning": sum(item.get("warnings", 0) for item in known.values()),
        "method_names": sum(item.get("method_names", 0) for item in known.values()),
        "method_names_with_cjk": sum(
            item.get("method_names_with_cjk", 0) for item in known.values()
        ),
        "method_names_with_alias": sum(
            item.get("method_names_with_alias", 0) for item in known.values()
        ),
        "alias_count": sum(item.get("alias_count", 0) for item in known.values()),
    }

    if not args.no_write:
        papers = sorted(known.values(), key=lambda item: (item["paper_id"], item["mode"]))
        payload = {"papers": papers, "totals": totals}
        with io.open(summary_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
        print(f"\n汇总 → {summary_path}")

    names = totals["method_names"] or 1
    print(
        f"本次 {len(entries)} 篇｜报告累计 {totals['papers']} 条产物："
        f"实体 {totals['entities']}，关系 {totals['relations']}，"
        f"review {totals['reviews']}，error {totals['error']}，warning {totals['warning']}"
    )
    print(
        f"方法名含中文 {totals['method_names_with_cjk']}/{names}"
        f"（{totals['method_names_with_cjk'] / names:.1%}）"
        " —— 主名原样保留，未做规范名对齐"
    )
    print(
        f"补充英文别名 {totals['method_names_with_alias']}/{names} 个实体"
        f"（共 {totals['alias_count']} 条），用于英文术语召回"
    )
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
