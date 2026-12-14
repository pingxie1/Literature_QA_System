"""分块保留结构，特殊块不并入段落。"""

from src.chunking.builder import build_chunks
from src.chunking.parser import parse_document
from src.chunking.splitter import split_text
from src.corpus.loader import load_corpus
from src.exceptions import CorpusNotReadyError
from src.paths import PAPERS_META_DIR
from src.schemas.chunk import BlockType
from src.schemas.paper import Paper


def test_table_caption_formula_and_reference_stay_separate():
    paper = Paper(
        paper_id="M003",
        title="t",
        authors=["乙"],
        year=2024,
        abstract=None,
        source_file="data/raw/M003_clean.md",
        review_status="PASS",
        dataset="mock",
    )
    text = """# 方法

本文提出一个需要被切短的段落。""" + ("甲" * 80) + """

图 1 这是图注，不能进段落。

| 组件 | 角色 |
| --- | --- |
| HippoRAG | 提出 |

$$
y = x
$$

## 参考文献

Karpukhin 2020.
"""
    blocks = parse_document(paper, text=text)
    types = {block["block_type"] for block in blocks}
    # Parser v3：参考文献按条成块（reference_entry），不再整段记成 reference
    assert {"paragraph", "table", "figure_caption", "formula", "reference_entry", "heading"} <= types
    chunks = split_text(blocks, {"chunk_size": 50, "chunk_overlap": 10})
    paragraph = next(chunk for chunk in chunks if chunk.block_type is BlockType.PARAGRAPH)
    table = next(chunk for chunk in chunks if chunk.block_type is BlockType.TABLE)
    assert "组件" not in paragraph.content
    assert paragraph.paper_id == "M003"
    assert table.page is None or isinstance(table.page, int)
    assert any(chunk.block_type is BlockType.PARAGRAPH and chunk.metadata["part_count"] > 1 for chunk in chunks)
    assert all(chunk.chunk_id.startswith("M003:") for chunk in chunks)


def test_formal_builder_keeps_structure_and_refuses_unconfirmed(tmp_path):
    papers = load_corpus(PAPERS_META_DIR)
    chunks = build_chunks(papers, require_pass=True)
    assert len(papers) == 19
    assert chunks
    assert any(chunk.paper_id.startswith("P0") for chunk in chunks)
    assert any(chunk.block_type is BlockType.PARAGRAPH for chunk in chunks)
    assert all(chunk.paper_id.startswith("P0") for chunk in chunks)
    blocked = papers[0].model_copy(update={"review_status": "FAIL"})
    try:
        build_chunks([blocked], require_pass=True)
    except CorpusNotReadyError:
        pass
    else:
        raise AssertionError("未通过文献不应被正式切块")
    assert tmp_path is not None
