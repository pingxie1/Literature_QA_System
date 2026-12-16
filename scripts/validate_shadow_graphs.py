"""逐篇校验 shadow 图谱，汇总 R1–R13 问题并保留文件哈希。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.knowledge_graph.shadow_import_audit import parse_paper_selection, select_shadow_files

SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=str(SHADOW_DIR), help="shadow JSON 所在目录")
    parser.add_argument("--output", default="storage/logs/shadow_graph_validation.json")
    parser.add_argument("--paper", help="仅校验单篇论文，如 P001")
    parser.add_argument("--papers", help="逗号分隔的论文列表，如 P001,P002,P003")
    parser.add_argument("--fail-on-warning", action="store_true")
    args = parser.parse_args()
    directory = Path(args.directory)
    try:
        paper_ids = parse_paper_selection(args.paper, args.papers)
        files = select_shadow_files(directory, paper_ids)
    except ValueError as exc:
        print(str(exc))
        return 2
    if not files:
        print(f"未找到 shadow 图谱: {directory}")
        return 2

    rows = []
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            paper_id = str(doc.get("paper_id") or path.name.split("_")[0])
            result = validate_doc(doc, build_context(paper_id, PROFILE_AUTO), profile=PROFILE_AUTO)
            row = {
                "paper_id": paper_id,
                "path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                "sha256": _sha256(path),
                "entities": len((result.patched_doc or doc).get("entities") or []),
                "relations": len((result.patched_doc or doc).get("relations") or []),
                "errors": [issue.as_dict() for issue in result.errors],
                "warnings": [issue.as_dict() for issue in result.warnings],
            }
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            row = {"paper_id": path.stem, "path": str(path), "sha256": _sha256(path),
                   "entities": 0, "relations": 0, "errors": [{"message": str(exc)}], "warnings": []}
        rows.append(row)
        print(f"{row['paper_id']}: entities={row['entities']} relations={row['relations']} "
              f"errors={len(row['errors'])} warnings={len(row['warnings'])}")

    report = {
        "schema": 1,
        "profile": PROFILE_AUTO,
        "source_directory": str(directory),
        "selected_papers": [row["paper_id"] for row in rows],
        "papers": len(rows),
        "entities": sum(row["entities"] for row in rows),
        "relations": sum(row["relations"] for row in rows),
        "error_count": sum(len(row["errors"]) for row in rows),
        "warning_count": sum(len(row["warnings"]) for row in rows),
        "rows": rows,
    }
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"TOTAL papers={report['papers']} entities={report['entities']} relations={report['relations']} "
          f"errors={report['error_count']} warnings={report['warning_count']}")
    print(f"report={output}")
    return 1 if report["error_count"] or (args.fail_on_warning and report["warning_count"]) else 0


if __name__ == "__main__":
    sys.exit(main())
