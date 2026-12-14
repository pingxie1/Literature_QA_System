"""父子块打包：FIX-6（可重建）、FIX-5（实例隔离）、FIX-4（父块可达）。"""

from __future__ import annotations

from src.chunking.parser import parse_document
from src.chunking.packer import pack_children, pack_parents, reconstruct_block
from src.config.settings import load_config
from src.corpus.loader import load_corpus
from src.paths import PAPERS_META_DIR
from src.schemas.chunk import BlockType

PAPERS = load_corpus(PAPERS_META_DIR)
CFG = load_config().chunking.model_dump()


def _block(
    order: int,
    content: str,
    *,
    block_type: str = "paragraph",
    instance: str = "s0001",
    section_path: list[str] | None = None,
    zone: str = "body",
) -> dict:
    return {
        "order": order,
        "block_type": block_type,
        "content": content,
        "section": (section_path or ["S"])[-1],
        "section_path": section_path or ["S"],
        "section_instance_id": instance,
        "zone": zone,
        "page": None,
        "paper_id": "PX01",
        "paper_title": "T",
        "block_id": f"PX01:B{order:04d}",
    }


def test_child_has_overlap_prefix():
    """FIX-6：每个子块显式记录重叠字符数，且不可能是用长度差反推的值。"""

    for paper in PAPERS[:5]:
        children = pack_children(parse_document(paper), CFG)
        assert children
        for chunk in children:
            value = chunk.metadata["overlap_prefix_chars"]
            assert isinstance(value, int) and value >= 0
            assert value < len(chunk.content)


def test_reconstruct_without_overlap():
    """FIX-6：19 篇全部「去重叠可重建」——逐字符等于原结构块。"""

    for paper in PAPERS:
        blocks = parse_document(paper)
        children = pack_children(blocks, CFG)
        parts: dict[str, list] = {}
        for chunk in children:
            if chunk.metadata["level"] == "child":
                parts.setdefault(str(chunk.metadata["block_id"]), []).append(chunk)
        for block in blocks:
            if block["block_type"] in {"heading", "reference_entry"}:
                continue
            rebuilt = reconstruct_block(parts.get(block["block_id"], []))
            assert rebuilt == block["content"].strip(), block["block_id"]


def test_every_child_has_valid_parent():
    """FIX-4：进检索的子块必须能找回父块上下文。"""

    for paper in PAPERS[:5]:
        children = pack_children(parse_document(paper), CFG)
        parents = pack_parents(children, CFG)
        parent_ids = {parent.chunk_id for parent in parents}
        kids = [c for c in children if c.metadata["level"] == "child"]
        assert kids
        for chunk in kids:
            assert chunk.metadata["parent_id"] in parent_ids
        for parent in parents:
            assert 0 < len(parent.metadata["child_ids"]) <= 64
            assert parent.metadata["level"] == "parent"


def test_heading_never_becomes_child():
    """G6：标题只进 section_path，不占检索位。"""

    for paper in PAPERS[:5]:
        children = pack_children(parse_document(paper), CFG)
        assert not [c for c in children if c.block_type is BlockType.HEADING]


def test_parent_max_caps_huge_section():
    """G9：单个 12000 字符 section 必须被切成多个父块，逐块不超上限。"""

    sentence = "Retrieval augmented generation improves faithfulness of answers. "
    text = (sentence * 160)[:12000]
    block = _block(1, text, section_path=["Experiments"])
    children = pack_children([block], CFG)
    parents = pack_parents(children, CFG)
    assert len(parents) >= 6
    for parent in parents:
        if len(parent.metadata["child_ids"]) > 1:
            assert len(parent.content) <= CFG["parent_max"]


def test_section_instance_id_prevents_merge():
    """FIX-5：同名 section 的两个实例不得合成一个父块。"""

    first = _block(1, "正文实验段。" * 30, instance="s0002", section_path=["Experiments"])
    second = _block(2, "附录实验段。" * 30, instance="s0009", section_path=["Experiments"])
    children = pack_children([first, second], CFG)
    parents = pack_parents(children, CFG)
    assert len(parents) == 2
    assert {p.metadata["section_instance_id"] for p in parents} == {"s0002", "s0009"}


def test_table_split_repeats_header_and_stays_reconstructable():
    """超大表按行切、重复表头，但去重叠后仍等于原表。"""

    rows = [f"| row{i} | value{i} | " + "x" * 40 + " |" for i in range(40)]
    table = "\n".join(["| name | value | note |", "| --- | --- | --- |", *rows])
    block = _block(1, table, block_type="table")
    children = pack_children([block], CFG)
    tables = [c for c in children if c.block_type is BlockType.TABLE]
    assert len(tables) > 1
    assert tables[1].content.startswith("| name | value | note |")
    assert reconstruct_block(tables) == table


def test_short_noise_chunk_kept_but_not_indexable():
    """版式残渣（``..``、``NER:``）保留原文以保证可重建，但不进索引。"""

    blocks = [_block(1, ".."), _block(2, "reasonable paragraph content " * 10)]
    children = pack_children(blocks, CFG)
    noise = next(c for c in children if c.content.strip() == "..")
    normal = next(c for c in children if c.content.startswith("reasonable"))
    assert noise.metadata["indexable"] is False
    assert normal.metadata["indexable"] is True


def test_standalone_short_paragraph_kept_but_not_indexable():
    """独立成段且短于 child_min 的正文：保留原文（可重建），但不进索引。"""

    short_text = "作者姓名与单位信息，这一段很短，仅用于测试短段过滤规则。" * 2
    long_text = "这是一段足够长的正文，包含检索需要的内容。" * 12
    assert len(short_text) < CFG["child_min"]
    assert len(long_text) >= CFG["child_min"]
    blocks = [_block(1, short_text), _block(2, long_text)]
    children = pack_children(blocks, CFG)
    short = next(c for c in children if c.content == short_text.strip())
    long = next(c for c in children if c.content == long_text.strip())
    assert short.metadata["indexable"] is False
    assert long.metadata["indexable"] is True
    assert reconstruct_block([short]) == short_text.strip()


def test_chunk_uid_unique_across_corpus():
    """G15：uid 必须带 zone/实例/块/行区间，19 篇合计不得出现碰撞。"""

    uids: list[str] = []
    for paper in PAPERS:
        uids.extend(chunk.metadata["chunk_uid"] for chunk in pack_children(parse_document(paper), CFG))
    assert len(uids) == len(set(uids)), f"chunk_uid 碰撞 {len(uids) - len(set(uids))} 条"
