"""T1 书目边界与映射的下游解析及 CITES 通道验收测试。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from src.chunking.packer import pack_children
from src.chunking.parser import parse_document
from src.corpus.loader import load_corpus
from src.extraction.alias import load_review_table
from src.extraction.cites_channel import build_cites
from src.paths import PAPERS_META_DIR, PROJECT_ROOT

UPSTREAM_CLEANER = PROJECT_ROOT.parent / "语料清理与复核系统" / "04_清理程序"


def _build_upstream_refs_map(pid: str, md_text: str) -> dict:
    if str(UPSTREAM_CLEANER) not in sys.path:
        sys.path.insert(0, str(UPSTREAM_CLEANER))
    import references_map

    return references_map.build_references_map(pid, md_text)


def test_p020_reference_mapping_and_cited034_pending():
    papers = {p.paper_id: p for p in load_corpus(PAPERS_META_DIR)}
    p020 = papers["P020"]
    md_text = (PROJECT_ROOT / p020.source_file).read_text(encoding="utf-8-sig")
    rmap = _build_upstream_refs_map("P020", md_text)
    assert rmap["summary"]["raw_block_count"] == 75
    assert rmap["summary"]["logical_entry_count"] == 73

    blocks = parse_document(p020, review_metadata={"references": rmap})
    children = pack_children(blocks)
    # 不带对 34 号的人为 surface 覆盖时，P020_CITED034（Li et al., 2024）应保持待核
    extraction = json.loads((PROJECT_ROOT / "data/extraction/P020_paper.json").read_text(encoding="utf-8"))
    table = load_review_table("P020", extraction["paper"])
    corr_without_34 = {k: v for k, v in table["citations"].items() if k != "34"}

    cites = build_cites("P020", children, corrections=corr_without_34)
    assert cites.coverage["reference_map_used"] is True
    assert cites.coverage["logical_entries"] == 73
    assert cites.coverage["excluded_blocks"] == 1
    assert cites.coverage["continuations"] == 1
    # 第 28+29 块合并后保留 P020_CITED028 历史 ID 与双段原文证据
    cited28 = next(e for e in cites.entities if e["entity_id"] == "P020_CITED028")
    assert cited28["reference_mapping"]["raw_blocks"] == [28, 29]
    assert len([ev for ev in cited28["evidence"] if ev.get("source_field") == "references"]) == 2
    # 第 75 块目录不建实体
    assert not any(e["entity_id"] == "P020_CITED075" for e in cites.entities)
    # P020_CITED034 保持待核（未建 CITES 关系，且在 reviews 中），此时正好生成 72 条 CITES
    assert len(cites.relations) == 72
    assert not any(r["target_entity_id"] == "P020_CITED034" for r in cites.relations)
    assert any("P020_CITED034" in rev.get("related_entity_ids", []) for rev in cites.reviews)

    # 启用完整 table["citations"]（含 34 号核验覆盖）后与 V2 full 保持一致（73 条 CITES）
    cites_full = build_cites("P020", children, corrections=table["citations"])
    assert len(cites_full.relations) == 73


def test_p010_table_caption_excluded_from_references():
    papers = {p.paper_id: p for p in load_corpus(PAPERS_META_DIR)}
    p010 = papers["P010"]
    md_text = (PROJECT_ROOT / p010.source_file).read_text(encoding="utf-8-sig")
    rmap = _build_upstream_refs_map("P010", md_text)
    blocks = parse_document(p010, review_metadata={"references": rmap})
    children = pack_children(blocks)
    extraction = json.loads(next((PROJECT_ROOT / "data/extraction").glob("P010_*.json")).read_text(encoding="utf-8"))
    table = load_review_table("P010", extraction["paper"])
    cites = build_cites("P010", children, corrections=table["citations"])
    assert cites.coverage["excluded_blocks"] == 1
    assert not any(e["entity_id"] == "P010_CITED003" for e in cites.entities)
    assert len(cites.relations) == 89


def test_no_metadata_preserves_legacy_chunks_exact_equality():
    papers = {p.paper_id: p for p in load_corpus(PAPERS_META_DIR)}
    p020 = papers["P020"]
    b_legacy = parse_document(p020)
    b_none = parse_document(p020, review_metadata=None)
    assert b_legacy == b_none
    c_legacy = pack_children(b_legacy)
    c_none = pack_children(b_none)
    assert c_legacy == c_none
    assert all("reference_meta" not in c.metadata for c in c_legacy)
