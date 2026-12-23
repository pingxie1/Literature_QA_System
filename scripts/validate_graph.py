"""对图谱产物跑 R1–R13 校验（S14 / S15 的验收入口）。

用法：

    # 默认读 data/graph/<ACTIVE 或 v1>/P001_graph.json，缺失时回落人工基线
    E:/anaconda/python.exe scripts/validate_graph.py --paper P001

    # 显式指定产物，并按自动通道口径（R12 为 error）校验
    E:/anaconda/python.exe scripts/validate_graph.py --graph data/graph/v2/_shadow/P001_auto.json --profile auto

    # 全量 19 篇，报告落 data/graph/_reports/
    E:/anaconda/python.exe scripts/validate_graph.py --all --json-dir data/graph/_reports

退出码：0 = 无 error；1 = 存在 error；2 = 找不到产物。
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.extraction.validators import PROFILE_AUTO, PROFILE_MANUAL, validate_doc
from src.paths import GRAPH_DIR, PROJECT_ROOT

#: 人工基线：本项目之外的复核产物，作为「口径不能比人更严」的参照。
BASELINE_DIR = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "知识图谱"


def _candidate_paths(paper_id: str, graph: str) -> list[Path]:
    if graph:
        return [Path(graph)]
    paths = [GRAPH_DIR / "v1" / f"{paper_id}_graph.json", GRAPH_DIR / f"{paper_id}_graph.json"]
    paths.append(BASELINE_DIR / f"{paper_id}_graph.json")
    return paths


def _resolve(paper_id: str, graph: str) -> Path | None:
    for path in _candidate_paths(paper_id, graph):
        if path.is_file():
            return path
    return None


def _paper_ids() -> list[str]:
    ids: set[str] = set()
    for directory in (GRAPH_DIR, BASELINE_DIR):
        if not directory.is_dir():
            continue
        for path in directory.glob("**/*_graph.json"):
            ids.add(path.name.split("_")[0])
    return sorted(ids)


def main() -> int:
    parser = argparse.ArgumentParser(description="R1–R13 图谱校验")
    parser.add_argument("--paper", default="", help="论文编号，如 P001")
    parser.add_argument("--all", action="store_true", help="校验全部可找到的产物")
    parser.add_argument("--graph", default="", help="显式指定产物路径")
    parser.add_argument(
        "--profile",
        default="",
        choices=["", PROFILE_MANUAL, PROFILE_AUTO],
        help="缺省按产物内通道标记推断",
    )
    parser.add_argument("--json-dir", default="", help="把报告写成 JSON 的目录")
    args = parser.parse_args()

    if args.all:
        paper_ids = _paper_ids()
    elif args.paper:
        paper_ids = [args.paper]
    else:
        parser.error("必须给出 --paper 或 --all")

    out_dir = Path(args.json_dir) if args.json_dir else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    exit_code = 0
    totals = {"error": 0, "warning": 0, "papers": 0}
    for paper_id in paper_ids:
        path = _resolve(paper_id, args.graph)
        if path is None:
            print(f"[{paper_id}] 找不到图谱产物，跳过")
            exit_code = max(exit_code, 2)
            continue
        with path.open(encoding="utf-8") as handle:
            doc = json.load(handle)
        report = validate_doc(doc, None, profile=args.profile or None)
        print(f"\n# {paper_id}  ←  {path}")
        print(report.summary())
        totals["papers"] += 1
        totals["error"] += len(report.errors)
        totals["warning"] += len(report.warnings)
        if report.errors:
            exit_code = max(exit_code, 1)
        if out_dir is not None:
            payload = {
                "paper_id": report.paper_id,
                "source": str(path),
                "profile": report.profile,
                "stats": report.stats,
                "issues": [issue.as_dict() for issue in report.issues],
                "patched_doc": report.patched_doc,
            }
            target = out_dir / f"{paper_id}_validation.json"
            with io.open(target, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=1)

    print(
        f"\n合计 {totals['papers']} 篇：error {totals['error']}，warning {totals['warning']}"
    )
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
