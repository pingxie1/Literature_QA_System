"""切块脚本：对已落位的正式复核语料生成子块 / 父块，并写 build_report。

产物（FINAL §5.12）：

```
data/chunks/{version}/chunks.jsonl      子块 + 引用条目，一行一条
data/chunks/{version}/parents.jsonl     父块，一行一条
data/chunks/{version}/build_report.json 计数、分布、降级与重建校验
data/chunks/ACTIVE                      当前生效版本号
```
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.chunking.builder import build_chunks_with_parents
from src.chunking.packer import reconstruct_block
from src.chunking.parser import parse_document, resolve_source
from src.chunking.store import page_sources
from src.config.settings import load_config
from src.corpus.isolation import assert_isolated_target
from src.corpus.loader import load_corpus
from src.exceptions import CorpusNotReadyError
from src.paths import CHUNKS_DIR, PAPERS_META_DIR
from src.schemas.paper import Paper


def _corpus_fingerprint(papers: list[Paper]) -> dict:
    """语料指纹：正文文件内容变了，指纹必变，用于校验产物与语料是否同批。"""

    per_paper: dict[str, str] = {}
    for paper in sorted(papers, key=lambda item: item.paper_id):
        path = resolve_source(paper.source_file)
        digest = hashlib.sha1(path.read_bytes()).hexdigest()[:12]
        per_paper[paper.paper_id] = digest
    overall = hashlib.sha1(
        "\n".join(f"{key}:{value}" for key, value in per_paper.items()).encode("utf-8")
    ).hexdigest()[:16]
    return {"papers": len(per_paper), "sha1": overall, "per_paper": per_paper}


def _verify_reconstruct(papers: list[Paper], children: list) -> list[dict]:
    """逐块校验「去重叠可重建」，返回失败明细（空表示全通过）。"""

    grouped: dict[tuple[str, str], list] = {}
    for chunk in children:
        if chunk.metadata.get("level") != "child":
            continue
        grouped.setdefault((chunk.paper_id, str(chunk.metadata["block_id"])), []).append(chunk)

    failures: list[dict] = []
    for paper in papers:
        for block in parse_document(paper):
            if block["block_type"] in {"heading", "reference_entry"}:
                continue
            parts = grouped.get((paper.paper_id, str(block["block_id"])), [])
            rebuilt = reconstruct_block(parts)
            expected = block["content"].strip()
            if rebuilt == expected:
                continue
            offset = next(
                (
                    index
                    for index, (left, right) in enumerate(zip(rebuilt, expected))
                    if left != right
                ),
                min(len(rebuilt), len(expected)),
            )
            failures.append(
                {
                    "paper_id": paper.paper_id,
                    "block_id": block["block_id"],
                    "block_type": block["block_type"],
                    "expected_chars": len(expected),
                    "rebuilt_chars": len(rebuilt),
                    "first_diff_offset": offset,
                }
            )
    return failures


def _table_records(papers: list[Paper]) -> list[dict]:
    """记录每张表的解析形态与告警，供人工复核。"""

    records: list[dict] = []
    for paper in papers:
        for block in parse_document(paper):
            if block["block_type"] != "table":
                continue
            table = block.get("table") or {}
            records.append(
                {
                    "paper_id": paper.paper_id,
                    "block_id": block["block_id"],
                    "table_index": table.get("index"),
                    "table_shape": table.get("shape"),
                    "ok": table.get("ok"),
                    "used_parser": table.get("used_parser"),
                    "warnings": table.get("warnings", []),
                }
            )
    return records


def _distribution(values: list[int]) -> dict:
    if not values:
        return {}
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "min": ordered[0],
        "p50": statistics.median(ordered),
        "p90": ordered[min(len(ordered) - 1, int(len(ordered) * 0.9))],
        "max": ordered[-1],
        "mean": round(statistics.mean(ordered), 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="生成子块 / 父块（正式复核语料）")
    parser.add_argument(
        "--directory",
        default="",
        help=f"文献元数据目录。默认 {PAPERS_META_DIR.relative_to(ROOT)}。",
    )
    parser.add_argument("--paper", default="", help="只处理指定 paper_id，如 P001（单篇先行验证）。")
    parser.add_argument("--version", default="v3", help="产物版本目录名，默认 v3。")
    parser.add_argument("--output-dir", default="", help="隔离切块输出目录（指定后不写入 data/chunks 与 ACTIVE）。")
    parser.add_argument("--metadata-dir", default="", help="可选复核元数据目录（按 <pid>/manifest.json 布局）。")
    parser.add_argument("--no-activate", action="store_true", help="暂不切换 ACTIVE，便于验收新索引")
    parser.add_argument("--allow-formal", action="store_true", help="显式允许写入正式受保护切块版本或 ACTIVE")
    args = parser.parse_args()

    target_dir = Path(args.output_dir) if args.output_dir else (CHUNKS_DIR / args.version)
    assert_isolated_target(target_dir, allow_formal=args.allow_formal)
    if not args.output_dir and not args.no_activate:
        assert_isolated_target(CHUNKS_DIR / "ACTIVE", allow_formal=args.allow_formal)

    source = args.directory or str(PAPERS_META_DIR)
    meta_dir = Path(args.metadata_dir) if args.metadata_dir else None
    try:
        papers = load_corpus(source)
        if args.paper:
            papers = [paper for paper in papers if paper.paper_id == args.paper]
            if not papers:
                print(f"没有找到 {args.paper}")
                return 2
        if meta_dir is not None:
            children, parents = build_chunks_with_parents(papers, require_pass=True, metadata_dir=meta_dir)
        else:
            children, parents = build_chunks_with_parents(papers, require_pass=True)
    except CorpusNotReadyError as exc:
        print(exc)
        return 2

    target_dir.mkdir(parents=True, exist_ok=True)
    with (target_dir / "chunks.jsonl").open("w", encoding="utf-8") as handle:
        for chunk in children:
            handle.write(json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False) + "\n")
    with (target_dir / "parents.jsonl").open("w", encoding="utf-8") as handle:
        for parent in parents:
            handle.write(json.dumps(parent.model_dump(mode="json"), ensure_ascii=False) + "\n")

    failures = _verify_reconstruct(papers, children)
    kids = [chunk for chunk in children if chunk.metadata.get("level") == "child"]
    type_counts = Counter(chunk.block_type.value for chunk in kids)
    tables = _table_records(papers)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "version": args.version,
        "papers": len(papers),
        # 产物与参数 / 语料绑定：索引与运行时据此判断能不能直接用这批块
        "chunking_config": load_config().chunking.model_dump(),
        "corpus_fingerprint": _corpus_fingerprint(papers),
        "page_sources": page_sources(papers),
        "counts": {
            "children_total": len(children),
            "children": len(kids),
            "references": len(children) - len(kids),
            "parents": len(parents),
            "indexable": sum(1 for chunk in children if chunk.metadata.get("indexable")),
            "by_block_type": dict(sorted(type_counts.items())),
            "table_blocks": len(
                {chunk.metadata["block_id"] for chunk in kids if chunk.block_type.value == "table"}
            ),
            "caption_attached": sum(
                1
                for chunk in kids
                if chunk.block_type.value == "table" and chunk.metadata.get("caption_text")
            ),
        },
        "lengths": {
            "child": _distribution([len(chunk.content) for chunk in kids]),
            "parent": _distribution([len(parent.content) for parent in parents]),
        },
        "checks": {
            "reconstruct_failures": failures,
            "child_without_parent": sum(1 for chunk in kids if not chunk.metadata.get("parent_id")),
            "page_non_null": sum(1 for chunk in children if chunk.page is not None),
            "parent_page_non_null": sum(p.page is not None for p in parents),
            "multi_page_children": sum(len(c.metadata.get("pdf_pages", [])) > 1 for c in children),
            "page_unresolved": [c.chunk_id for c in children if c.page is None],
            "heading_children": sum(1 for chunk in kids if chunk.block_type.value == "heading"),
            "hard_split": sum(1 for chunk in kids if chunk.metadata.get("hard_split")),
        },
        "tables": tables,
    }
    (target_dir / "build_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if not args.no_activate and not args.output_dir:
        (CHUNKS_DIR / "ACTIVE").write_text(args.version, encoding="utf-8")

    print(
        f"{len(papers)} 篇 → 子块 {len(kids)}（引用条目 {len(children) - len(kids)}）、"
        f"父块 {len(parents)}。"
    )
    print(
        f"可索引 {report['counts']['indexable']}，表格块 {report['counts']['table_blocks']}，"
        f"已吸附题注的表分片 {report['counts']['caption_attached']}。"
    )
    print(f"重建校验失败 {len(failures)} 块；无父块子块 {report['checks']['child_without_parent']} 个。")
    display_target = target_dir.relative_to(ROOT) if target_dir.resolve().is_relative_to(ROOT.resolve()) else target_dir
    print(f"写入 {display_target}，页码覆盖 {report['checks']['page_non_null']}/{len(children)}。")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
