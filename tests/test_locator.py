"""证据定位：正文走块子串，表格走单元格坐标（S13.5 / S14 输入件）。"""

from __future__ import annotations

import json

from src.chunking.parser import parse_document
from src.chunking.packer import pack_children
from src.chunking.store import check_artifacts, load_artifacts
from src.config.settings import load_config
from src.corpus.loader import load_corpus
from src.extraction.locator import MODE_BLOCK, MODE_NONE, MODE_TABLE_CELL, locate_quote
from src.paths import EXTRACTION_DIR, PAPERS_META_DIR
from src.schemas.evidence import field_is_whitelisted

PAPERS = load_corpus(PAPERS_META_DIR)
CFG = load_config().chunking.model_dump()
CHILDREN, _PARENTS, _REPORT = load_artifacts()


def _paper(paper_id: str):
    return next(paper for paper in PAPERS if paper.paper_id == paper_id)


def _context(paper_id: str):
    paper = _paper(paper_id)
    blocks = parse_document(paper)
    children = [chunk for chunk in CHILDREN if chunk.paper_id == paper_id]
    return blocks, children


def _quotes(paper_id: str) -> list[tuple[str, str]]:
    path = next((item for item in EXTRACTION_DIR.glob(f"{paper_id}_*.json")), None)
    if path is None:
        raise AssertionError(f"缺少抽取文件: {paper_id}")
    data = json.loads(path.read_text(encoding="utf-8"))
    found: list[tuple[str, str]] = []

    def walk(node, prefix: str) -> None:
        if isinstance(node, dict):
            evidence = node.get("evidence")
            if isinstance(evidence, dict) and evidence.get("quote"):
                found.append((prefix, evidence["quote"]))
            for key, value in node.items():
                walk(value, f"{prefix}.{key}" if prefix else key)
        elif isinstance(node, list):
            for item in node:
                walk(item, prefix)

    walk(data["paper"], "")
    return found


def test_block_evidence_maps_to_chunks_and_parent():
    blocks, children = _context("P001")
    quote = "we use two independent BERT"
    location = locate_quote(quote, blocks, children)
    assert location.mode == MODE_BLOCK
    assert location.chunk_ids
    assert location.anchor and location.anchor["unit"] == "block_char_normalized"
    parent_ids = {chunk.chunk_id: chunk.metadata.get("parent_id") for chunk in children}
    for chunk_id in location.chunk_ids:
        assert parent_ids[chunk_id]


def test_table_evidence_uses_cell_coordinates():
    """表格证据在 markdown 里不存在，必须走单元格坐标而不是子串。"""

    blocks, children = _context("P001")
    quote = "Natural Questions  79,168  58,880"
    location = locate_quote(quote, blocks, children)
    assert location.mode == MODE_TABLE_CELL
    assert location.table_cell is not None
    assert location.table_cell["table_index"] is not None
    assert location.table_cell["token_coverage"] >= 0.6
    assert location.chunk_ids


def test_title_is_never_located_in_body():
    blocks, children = _context("P001")
    location = locate_quote(_paper("P001").title, blocks, children)
    assert location.mode == MODE_NONE
    assert location.found is False


def test_truncated_quote_reports_near_miss():
    """截断后补句号的证据：未命中但 near_miss 比例极高，供校验器写可读原因。"""

    blocks, children = _context("P005")
    quote = "The results in Table 10 indicate that $KG^{2}RAG$ requires less time for both retrieval and response generation than LightRAG."
    location = locate_quote(quote, blocks, children)
    assert location.mode == MODE_NONE
    assert location.near_miss is not None
    assert location.near_miss["ratio"] >= 0.95
    assert location.near_miss["block_id"].startswith("P005:B")


def test_evidence_spanning_two_children_covers_both():
    """跨子块边界的证据要拿到两个 chunk_id，而不是判失败。"""

    # 句子必须互不相同，否则 quote 会命中更早的重复段落
    text = " ".join(
        f"Segment {index:03d} discusses retrieval recall at length with details."
        for index in range(30)
    )
    block = {
        "order": 1,
        "block_type": "paragraph",
        "content": text,
        "section": "S",
        "section_path": ["S"],
        "section_instance_id": "s0001",
        "zone": "body",
        "page": None,
        "paper_id": "PX02",
        "paper_title": "T",
        "block_id": "PX02:B0001",
    }
    children = pack_children([block], CFG)
    kids = [chunk for chunk in children if chunk.metadata["level"] == "child"]
    assert len(kids) >= 2
    # 取第二块开头一段（必然横跨第一块的尾巴与第二块）
    carry = int(kids[1].metadata["overlap_prefix_chars"])
    quote = kids[0].content[-30:] + kids[1].content[carry : carry + 40]
    location = locate_quote(quote, [block], kids)
    assert location.mode == MODE_BLOCK
    assert len(location.chunk_ids) >= 2


def test_artifacts_report_records_config_and_fingerprint():
    assert _REPORT["chunking_config"] == CFG
    assert _REPORT["corpus_fingerprint"]["papers"] == _REPORT["papers"]
    assert _REPORT["papers"] >= 19
    assert check_artifacts(_REPORT, CFG, _REPORT["corpus_fingerprint"]["sha1"]) is None


def test_artifacts_mismatch_is_detected():
    changed = dict(CFG)
    changed["child_target"] = CFG["child_target"] + 50
    problem = check_artifacts(_REPORT, changed, _REPORT["corpus_fingerprint"]["sha1"])
    assert problem and "参数" in problem
    problem = check_artifacts(_REPORT, CFG, "deadbeefdeadbeef")
    assert problem and "指纹" in problem


def test_whitelisted_evidence_locates_above_threshold():
    """基线回归：白名单内证据定位率不得跌破 97%。"""

    from src.config.settings import load_config as _load

    policy = _load().evidence_policy()
    total = hit = 0
    for paper in PAPERS:
        blocks, children = _context(paper.paper_id)
        for field, quote in _quotes(paper.paper_id):
            if not field_is_whitelisted(field, policy):
                continue
            total += 1
            if locate_quote(quote, blocks, children).found:
                hit += 1
    assert total >= 900
    assert hit / total >= 0.97
