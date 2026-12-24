"""T6 复核元数据交付协议、旧版兼容与损坏阻断校验测试。"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

from src.chunking.builder import build_chunks_with_parents
from src.corpus.loader import load_corpus
from src.corpus.review_metadata import (
    ReviewMetadataError,
    inspect_metadata_mode,
    load_paper_review_metadata,
)
from src.paths import PAPERS_META_DIR, PROJECT_ROOT

UPSTREAM_CLEANER = PROJECT_ROOT.parent / "语料清理与复核系统" / "04_清理程序"


def _write_valid_bundle(root: Path, pid: str = "P020") -> Path:
    if str(UPSTREAM_CLEANER) not in sys.path:
        sys.path.insert(0, str(UPSTREAM_CLEANER))
    import page_mapping
    import references_map

    md_path = PROJECT_ROOT / f"data/raw/{pid}_clean.md"
    md_text = md_path.read_text(encoding="utf-8-sig")
    refs = references_map.build_references_map(pid, md_text)
    rev = {
        "protocol_version": "1.0",
        "paper_id": pid,
        "md_sha256": page_mapping.digest(md_text),
        "counts": {"total": 0, "pending": 0, "confirmed": 0, "reopened": 0, "invalidated": 0},
        "sections": [],
        "unresolved_sections": [],
        "decisions": [],
        "history": [],
    }
    pdir = root / pid
    pdir.mkdir(parents=True, exist_ok=True)
    refs_path = pdir / "references.json"
    rev_path = pdir / "review.json"
    refs_path.write_text(json.dumps(refs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rev_path.write_text(json.dumps(rev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "protocol_version": "1.0",
        "paper_id": pid,
        "batch": "B_TEST",
        "rules_version": "test1234",
        "sha256": {
            "markdown": page_mapping.digest(md_text),
            "references": hashlib.sha256(refs_path.read_bytes()).hexdigest(),
            "review": hashlib.sha256(rev_path.read_bytes()).hexdigest(),
        },
    }
    (pdir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return pdir


def test_legacy_compat_mode_and_valid_v2_bundle(tmp_path):
    md_path = PROJECT_ROOT / "data/raw/P020_clean.md"
    assert inspect_metadata_mode("P020", None) == "legacy_compat"
    assert inspect_metadata_mode("P020", tmp_path) == "legacy_compat"
    assert load_paper_review_metadata("P020", md_path, tmp_path) is None

    _write_valid_bundle(tmp_path, "P020")
    assert inspect_metadata_mode("P020", tmp_path) == "v2_metadata"
    loaded = load_paper_review_metadata("P020", md_path, tmp_path)
    assert loaded is not None and loaded["mode"] == "v2_metadata"

    papers = [p for p in load_corpus(PAPERS_META_DIR) if p.paper_id == "P020"]
    children, parents = build_chunks_with_parents(papers, require_pass=True, metadata_dir=tmp_path)
    assert children and parents
    assert any("reference_meta" in c.metadata for c in children if c.block_type.value == "reference_entry")


def test_corrupted_metadata_blocks_candidate_with_filename_and_reason(tmp_path):
    md_path = PROJECT_ROOT / "data/raw/P020_clean.md"

    # 1. 缺文件（删除 references.json）
    b1 = tmp_path / "case_missing"
    pdir = _write_valid_bundle(b1, "P020")
    (pdir / "references.json").unlink()
    with pytest.raises(ReviewMetadataError, match="references.json"):
        load_paper_review_metadata("P020", md_path, b1)

    # 2. 哈希不符（篡改 review.json）
    b2 = tmp_path / "case_bad_hash"
    pdir = _write_valid_bundle(b2, "P020")
    (pdir / "review.json").write_text('{"tampered": true}\n', encoding="utf-8")
    with pytest.raises(ReviewMetadataError, match="review.json.*哈希不符"):
        load_paper_review_metadata("P020", md_path, b2)

    # 3. 协议版本未知
    b3 = tmp_path / "case_unknown_ver"
    pdir = _write_valid_bundle(b3, "P020")
    m = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
    m["protocol_version"] = "9.9"
    (pdir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(ReviewMetadataError, match="manifest.json.*协议版本未知"):
        load_paper_review_metadata("P020", md_path, b3)

    # 4. 存在失效裁决（status=invalidated）
    b4 = tmp_path / "case_invalidated"
    pdir = _write_valid_bundle(b4, "P020")
    rev = json.loads((pdir / "review.json").read_text(encoding="utf-8"))
    rev["sections"] = [{"section_id": "E.4", "status": "invalidated"}]
    rev_path = pdir / "review.json"
    rev_path.write_text(json.dumps(rev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    m = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
    m["sha256"]["review"] = hashlib.sha256(rev_path.read_bytes()).hexdigest()
    (pdir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(ReviewMetadataError, match="review.json.*失效裁决"):
        load_paper_review_metadata("P020", md_path, b4)

    # 5. 无来源自动确认
    b5 = tmp_path / "case_unattributed_confirm"
    pdir = _write_valid_bundle(b5, "P020")
    rev = json.loads((pdir / "review.json").read_text(encoding="utf-8"))
    rev["sections"] = [{"section_id": "E.4", "status": "confirmed", "actor": "", "reason": ""}]
    rev_path = pdir / "review.json"
    rev_path.write_text(json.dumps(rev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    m = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
    m["sha256"]["review"] = hashlib.sha256(rev_path.read_bytes()).hexdigest()
    (pdir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(ReviewMetadataError, match="无来源自动确认"):
        load_paper_review_metadata("P020", md_path, b5)
