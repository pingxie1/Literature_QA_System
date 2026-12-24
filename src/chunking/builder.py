"""由文献生成 Chunk。库函数可处理调用方明确传入的 Mock 文献。

正式脚本必须另走门禁，不能调用本函数去扫未确认语料。

v3 起切块分两步（FINAL §5.5）：

1. :func:`pack_children`：结构块 → 子块（检索单元，带 ``overlap_prefix_chars``）；
2. :func:`pack_parents`：子块 → 父块（上下文单元，带 ``child_ids``）。

``build_chunks`` 的签名与返回值保持不变（仍只返回子块），父块由
:func:`build_chunks_with_parents` 一并给出。
"""

from __future__ import annotations

from pathlib import Path

from src.chunking.packer import pack_children, pack_parents
from src.chunking.parser import parse_document, resolve_source
from src.config.settings import Settings, load_config
from src.corpus.review_metadata import load_paper_review_metadata
from src.exceptions import CorpusNotReadyError
from src.guards import assert_mock_or_confirmed, formal_processing_allowed
from src.schemas.chunk import Chunk
from src.schemas.paper import FORMAL_REVIEW_STATUSES, Paper


def _collect_blocks(
    papers: list[Paper],
    *,
    require_pass: bool,
    metadata_dir: Path | None = None,
) -> list[dict]:
    """逐篇过门禁并解析，返回全部结构块。"""

    if require_pass:
        blocked = [
            paper.paper_id
            for paper in papers
            if paper.review_status not in FORMAL_REVIEW_STATUSES
        ]
        if blocked:
            raise CorpusNotReadyError("以下文献复核结论不允许正式切块: " + ", ".join(blocked))

    blocks: list[dict] = []
    for paper in papers:
        source = resolve_source(paper.source_file)
        if paper.dataset == "mock":
            assert_mock_or_confirmed(source, action="读取测试正文")
        elif not formal_processing_allowed():
            raise CorpusNotReadyError(
                f"{paper.paper_id} 属于正式数据集，复核完成前禁止切块。"
            )
        review_meta = load_paper_review_metadata(paper.paper_id, source, metadata_dir)
        blocks.extend(parse_document(paper, review_metadata=review_meta))
    return blocks


def build_chunks_with_parents(
    papers: list[Paper],
    settings: Settings | None = None,
    *,
    require_pass: bool = False,
    metadata_dir: Path | None = None,
) -> tuple[list[Chunk], list[Chunk]]:
    """返回 ``(子块, 父块)``。父块的 ``child_ids`` 与子块 ``parent_id`` 双向一致。"""

    blocks = _collect_blocks(papers, require_pass=require_pass, metadata_dir=metadata_dir)
    active = settings or load_config()
    config = active.chunking.model_dump()
    children = pack_children(blocks, config)
    parents = pack_parents(children, config)
    return children, parents


def build_chunks(
    papers: list[Paper],
    settings: Settings | None = None,
    *,
    require_pass: bool = False,
) -> list[Chunk]:
    """解析并切分，只返回子块。

    ``require_pass=True`` 时，只要有文献复核结论不是 PASS / PASS_WITH_REVIEW 就拒绝整批。
    这不会把未通过的文献改成通过。
    """

    children, _parents = build_chunks_with_parents(
        papers, settings, require_pass=require_pass
    )
    return children
