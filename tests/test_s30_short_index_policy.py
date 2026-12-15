"""S30：正文区实质短段落的可索引策略与版本化向量索引路径。"""

from __future__ import annotations

from src.chunking.packer import (
    is_substantive_short_paragraph,
    pack_children,
    pack_parents,
)
from src.chunking.store import check_artifacts
from src.config.settings import load_config
from src.embedding.vector_store import build_index_manifest
from src.paths import VECTOR_DB_DIR, vector_index_path
from src.retrieval.index_text import filter_indexable, render_index_text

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


_SHORT_SUBSTANTIVE = (
    "The retrieval component $p _ {\\eta}(z|x)$ is based on DPR [26]. "
    "DPR follows a bi-encoder architecture:"
)
_SHORT_LONG_SENTENCE = (
    "The retrieval component $p _ {\\eta}(z|x)$ is based on DPR [26], and DPR follows a "
    "bi-encoder architecture with a dense encoder and a query encoder:"
)


def test_substantive_short_paragraph_accepts_real_c0028_style_text():
    assert len(_SHORT_SUBSTANTIVE) == 102
    assert is_substantive_short_paragraph(
        _SHORT_SUBSTANTIVE, "body", min_chars=CFG["substantive_short_min_chars"]
    )
    # 句首有空格也按 strip 后判断
    assert is_substantive_short_paragraph(
        " " + _SHORT_SUBSTANTIVE, "body", min_chars=CFG["substantive_short_min_chars"]
    )


def test_substantive_short_paragraph_rejects_noise_and_non_body_zones():
    min_chars = CFG["substantive_short_min_chars"]
    noise_cases = [
        # 作者/单位（以逗号结尾或无句末标点）
        "Alice Smith, Bob Jones, Carol White, David Brown, Eve Black, Frank Green, Grace Hall, Henry Lee,",
        "Department of Computer Science, University of Example, Example Institute, Example Lab",
        # 邮箱 / URL
        "Contact authors at alice.smith@example-university.edu and bob.jones@example-university.edu.",
        "See https://example.org/very/long/path/to/the/repository for code and datasets.",
        # 残片：小写开头、无句末标点
        "and the corresponding text documents include product descriptions, reviews, and more",
        # 版式残渣 + 词数不足
        ".. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. .. ..",
    ]
    for text in noise_cases:
        assert not is_substantive_short_paragraph(text, "body", min_chars=min_chars), text
    # 同样的实质正文在附录/脚注区仍不放行
    assert not is_substantive_short_paragraph(_SHORT_LONG_SENTENCE, "appendix", min_chars=min_chars)
    assert not is_substantive_short_paragraph(_SHORT_LONG_SENTENCE, "footnotes", min_chars=min_chars)
    # 中文短段落（现有单测）没有英文实体锚点，保持不索引
    assert not is_substantive_short_paragraph(
        "作者姓名与单位信息，这一段很短，仅用于测试短段过滤规则。" * 2, "body", min_chars=min_chars
    )


def test_substantive_short_threshold_boundary():
    # 构造恰好 89 / 90 字符且含锚点的完整句
    base = "The retriever uses DPR with a bi-encoder architecture and trains on pairs"
    below = base[:89] if len(base) >= 89 else base + "x" * (89 - len(base))
    at = base[:90] if len(base) >= 90 else base + "x" * (90 - len(base))
    # 保证句末标点并调整到目标长度
    below = below[:-1] + "."
    at = at[:-1] + "."
    assert len(below) == 89 and len(at) == 90
    assert not is_substantive_short_paragraph(below, "body", min_chars=90)
    assert is_substantive_short_paragraph(at, "body", min_chars=90)


def test_pack_children_indexes_substantive_short_body_paragraph_only():
    blocks = [
        _block(1, _SHORT_SUBSTANTIVE, section_path=["P", "2.2 Retriever: DPR"]),
        _block(
            2,
            "Alice Smith, Bob Jones, Carol White, David Brown, Eve Black, Frank Green, Grace Hall, Henry Lee,",
            section_path=["P", "Authors"],
        ),
        _block(3, _SHORT_LONG_SENTENCE * 3, section_path=["P", "2.2 Retriever: DPR"]),
    ]
    children = pack_children(blocks, CFG)
    by_content = {c.content.strip(): c for c in children}
    short = by_content[_SHORT_SUBSTANTIVE]
    noise = by_content[
        "Alice Smith, Bob Jones, Carol White, David Brown, Eve Black, Frank Green, Grace Hall, Henry Lee,"
    ]
    assert short.metadata["indexable"] is True
    assert noise.metadata["indexable"] is False
    assert short.metadata["zone"] == "body"
    filtered = filter_indexable(children)
    ids = {c.chunk_id for c in filtered}
    assert short.chunk_id in ids
    assert noise.chunk_id not in ids
    # 索引文本仍带章节路径，但最短块内容未被改写
    assert "2.2 Retriever: DPR" in render_index_text(short)
    assert _SHORT_SUBSTANTIVE in short.content


def test_substantive_short_chunk_keeps_parent_mapping_and_manifest_consistency():
    blocks = [
        _block(1, _SHORT_SUBSTANTIVE, instance="s0002", section_path=["P", "2.2 Retriever: DPR"]),
        _block(2, "作者姓名与单位信息，计算机学院。", instance="s0002", section_path=["P", "2.2 Retriever: DPR"]),
    ]
    children = pack_children(blocks, CFG)
    parents = pack_parents(children, CFG)
    short = next(c for c in children if c.content.strip() == _SHORT_SUBSTANTIVE)
    assert short.metadata["parent_id"] in {p.chunk_id for p in parents}
    parent = next(p for p in parents if p.chunk_id == short.metadata["parent_id"])
    assert short.chunk_id in parent.metadata["child_ids"]
    assert short.content in parent.content

    indexed = filter_indexable(children)
    texts = [render_index_text(c) for c in indexed]
    manifest = build_index_manifest(
        {"provider": "hash", "hash_dimension": 8}, indexed, texts
    )
    assert manifest["chunk_count"] == len(indexed) == 1
    assert len(children) == 2  # 中文短段仍在切块产物中，但不可索引
    all_manifest = build_index_manifest(
        {"provider": "hash", "hash_dimension": 8}, children, [render_index_text(c) for c in children]
    )
    assert manifest["chunk_text_sha256"] != all_manifest["chunk_text_sha256"]

    # 旧 build_report（缺 S30 新字段）必须被 check_artifacts 拒绝
    old_cfg = {k: v for k, v in CFG.items() if k != "substantive_short_min_chars"}
    assert check_artifacts({"chunking_config": old_cfg}, CFG, None) is not None
    assert check_artifacts({"chunking_config": CFG}, CFG, None) is None


def test_vector_index_path_is_versioned_and_keeps_legacy_path():
    path = vector_index_path("v3_s30")
    assert path == VECTOR_DB_DIR / "indexes" / "v3_s30" / "vector_index.json"
    assert path != VECTOR_DB_DIR / "vector_index.json"
    assert CFG["substantive_short_min_chars"] == 90
