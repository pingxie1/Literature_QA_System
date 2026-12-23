"""Parser v3：区域标记、章节实例、题注、参考文献、附录继承。"""

from __future__ import annotations

import collections

from src.chunking.parser import parse_document
from src.corpus.loader import load_corpus
from src.paths import PAPERS_META_DIR
from src.schemas.paper import Paper

PAPERS = load_corpus(PAPERS_META_DIR)


def _paper(paper_id: str = "P001") -> Paper:
    return next(paper for paper in PAPERS if paper.paper_id == paper_id)


def test_zone_by_markers():
    text = """<!-- BODY_START -->
正文一段内容。

<!-- REFERENCES_START -->
## References

Author A. 2020. Title one.

Author B. 2021. Title two.
<!-- REFERENCES_END -->
"""
    blocks = parse_document(_paper(), text=text)
    body = [block for block in blocks if block["block_type"] == "paragraph"]
    refs = [block for block in blocks if block["block_type"] == "reference_entry"]
    assert body and all(block["zone"] == "body" for block in body)
    assert len(refs) == 2
    assert all(block["zone"] == "references" for block in refs)


def test_reference_entry_split_by_blank_line():
    text = """<!-- REFERENCES_START -->
A. 2020. 第一篇。

B. 2021. 第二篇。

C. 2022. 第三篇。
<!-- REFERENCES_END -->"""
    blocks = [b for b in parse_document(_paper(), text=text) if b["block_type"] == "reference_entry"]
    assert len(blocks) == 3
    assert blocks[1]["content"].startswith("B. 2021")


def test_section_instance_id_distinguishes_same_path():
    """正文与附录都出现 Experiments，必须是两个章节实例。"""

    text = """# Paper

## Experiments

正文实验段。

<!-- APPENDIX_START -->
## Experiments

附录实验段。
<!-- APPENDIX_END -->"""
    blocks = parse_document(_paper(), text=text)
    experiments = [
        block
        for block in blocks
        if block["block_type"] == "paragraph" and block["section"] == "Experiments"
    ]
    assert len(experiments) == 2
    assert experiments[0]["section_path"] == experiments[1]["section_path"]
    assert experiments[0]["section_instance_id"] != experiments[1]["section_instance_id"]
    assert experiments[0]["zone"] == "body" and experiments[1]["zone"] == "appendix"


def test_appendix_suggestion_inherited():
    text = """<!-- APPENDIX_START -->
<!-- APPENDIX_SECTION: A Distant Supervision | 建议: no | 理由: 与主题弱相关 -->

这一段属于该附录小节。

## A.1 子节

这一段也要继承。
<!-- APPENDIX_END -->"""
    blocks = [b for b in parse_document(_paper(), text=text) if b["block_type"] == "paragraph"]
    assert blocks
    for block in blocks:
        assert block["appendix"]["suggestion"] == "no"
        assert block["appendix"]["title"].startswith("A Distant Supervision")


def test_appendix_metadata_stops_at_end_marker():
    text = """<!-- APPENDIX_START -->
<!-- APPENDIX_SECTION: A | 建议: yes | 理由: 补充 -->
附录段。
<!-- APPENDIX_END -->

正文尾段。"""
    blocks = [b for b in parse_document(_paper(), text=text) if b["block_type"] == "paragraph"]
    assert "appendix" in blocks[0]
    assert "appendix" not in blocks[1]


def test_table_block_from_html():
    """保留前 19 篇的 164 张表，并核对新增 P020 的 15 张表。"""

    total = 0
    for paper in PAPERS:
        total += sum(1 for b in parse_document(paper) if b["block_type"] == "table")
    assert total == 164 + 15


def test_table_caption_recognized():
    captions = 0
    for paper in PAPERS:
        captions += sum(1 for b in parse_document(paper) if b["block_type"] == "table_caption")
    assert captions >= 152, f"表格题注只识别到 {captions} 条（实测应为 160 附近）"


def test_table_block_keeps_cells_and_shape():
    blocks = [b for b in parse_document(_paper()) if b["block_type"] == "table"]
    assert blocks
    # P001 表 2：含 "Top-20" 合并表头，数据行 12 列
    hardest = next(
        block
        for block in blocks
        if any(cell["text"] == "Top-20" for cell in block["table"]["cells"])
    )
    assert hardest["table"]["shape"][1] == 12
    assert hardest["table"]["cells"]
    assert {"row", "col", "rowspan", "colspan", "text"} <= set(hardest["table"]["cells"][0])


def test_unmapped_text_keeps_null_page():
    blocks = parse_document(_paper(), text="# Section\n\nNo PDF mapping here.")
    assert {b["page"] for b in blocks} == {None}


def test_block_id_sequential_and_prefixed():
    blocks = parse_document(_paper())
    assert blocks[0]["block_id"] == "P001:B0001"
    assert [b["block_id"] for b in blocks] == [
        f"P001:B{index:04d}" for index in range(1, len(blocks) + 1)
    ]


def test_block_type_distribution_is_stable():
    counter: collections.Counter[str] = collections.Counter()
    for paper in PAPERS:
        if paper.paper_id != "P020":
            counter.update(block["block_type"] for block in parse_document(paper))
    # 独立验证增量，不用全库合计掩盖旧语料结构漂移。
    added = collections.Counter(b["block_type"] for b in parse_document(_paper("P020")))
    assert (added["heading"], added["table"], added["reference_entry"]) == (47, 15, 75)
    assert counter["heading"] == 667
    assert counter["formula"] == 103
    assert counter["table"] == 164
    assert counter["reference_entry"] >= 1800
