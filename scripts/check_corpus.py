"""检查语料是否满足正式处理条件。默认检查已落位的复核语料。"""

from __future__ import annotations

import argparse
import sys

from _bootstrap import ROOT  # noqa: F401
from src.corpus.loader import load_corpus
from src.corpus.validator import validate_corpus
from src.exceptions import CorpusNotReadyError
from src.paths import PAPERS_META_DIR


def main() -> int:
    parser = argparse.ArgumentParser(description="检查文献是否满足正式处理条件")
    parser.add_argument(
        "--directory",
        default="",
        help=f"要检查的目录。默认 {PAPERS_META_DIR.relative_to(ROOT)}。",
    )
    args = parser.parse_args()

    source = args.directory or str(PAPERS_META_DIR)
    try:
        papers = load_corpus(source)
    except CorpusNotReadyError as exc:
        print(exc)
        return 2

    report = validate_corpus(papers)
    print(f"total={report.total} admissible={report.admissible} blocked={report.blocked}")
    for item in report.results:
        flag = "status_checked" if item.ok else "status_blocked"
        print(
            item.details.get("paper_id"),
            item.details.get("review_status"),
            flag,
            "formal_admissible=" + str(item.details.get("formally_admissible")),
        )
        for error in item.errors:
            print("  error:", error)

    if report.blocked:
        print("存在不可进入正式流程的文献。")
        return 1
    print("全部文献复核结论允许进入正式处理。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
