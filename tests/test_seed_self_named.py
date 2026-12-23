"""A 种子通道的自建模式（S16.5）。

语料内 18 篇没有人工图谱，``build_for_paper`` 不能因此抛 ``FileNotFoundError``。
自建模式的规则只有三条，但每条被绕开都会静默产错图：

1. 同名复用同一实体（不重复建节点）
2. 旧版诊断依据明确提出句，数组位置无关
3. 同一名字要产两种关系时不建边、记 ``role_conflict``——不靠合并掩盖冲突

另外三条不能退化的性质：id 按输入顺序、``APPLIED_TO`` 永不出现、``aligned`` 仍严格。
"""

from __future__ import annotations

import json

import pytest

from src.extraction.alias import (
    MODE_ALIGNED,
    MODE_SELF_NAMED,
    build_self_named_table,
    load_alias_table,
)
from src.extraction.seed_channel import build_for_paper
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.paths import PROJECT_ROOT

EXTRACTION_DIR = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息"

needs_data = pytest.mark.skipif(
    not EXTRACTION_DIR.is_dir(), reason="抽取产物不在本机"
)


# ---------------------------------------------------------------------------
# 构造
# ---------------------------------------------------------------------------


def _item(name: str, quote: str) -> dict:
    return {
        "name": name,
        "evidence": {"section": "3 Method", "page": 12, "quote": quote, "meta": False},
    }


def _doc(proposed: list[tuple[str, str]], used: list[tuple[str, str]], paper_id="P999"):
    return {
        "paper": {
            "paper_id": paper_id,
            "title": {
                "value": "A Test Paper",
                "evidence": {
                    "section": "Title",
                    "page": None,
                    "quote": "A Test Paper",
                    "meta": False,
                },
            },
            "abstract": {"value": "Abstract."},
            "method": {
                "proposed": [_item(n, q) for n, q in proposed],
                "used_not_proposed": [_item(n, q) for n, q in used],
            },
        }
    }


def _load(paper_id: str) -> dict:
    for path in EXTRACTION_DIR.glob(f"{paper_id}_*.json"):
        return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(paper_id)


def _method_ids(result) -> list[str]:
    return [
        entity["entity_id"]
        for entity in result.doc["entities"]
        if entity["entity_type"] == "Method"
    ]


def _reviews(result, issue_type=None):
    items = result.doc["review_items"]
    if issue_type is None:
        return items
    return [item for item in items if item["issue_type"] == issue_type]


# ---------------------------------------------------------------------------
# 模式选择
# ---------------------------------------------------------------------------


def test_missing_table_falls_back_to_self_named():
    """无表不抛错——18 篇没有人工图谱，抛错就等于 A 通道只能跑 1 篇。"""

    result = build_for_paper(
        "P999",
        _doc([("Alpha", "We propose Alpha for retrieval.")], []),
    )
    assert result.mode == MODE_SELF_NAMED
    assert _method_ids(result) == ["P999_M001"]


def test_aligned_mode_still_refuses_without_table():
    """``aligned`` 是回归口径：表丢了必须炸，不能被静默降级掩盖。"""

    with pytest.raises(FileNotFoundError):
        build_for_paper("P999", _doc([("Alpha", "We propose Alpha.")], []), mode="aligned")


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError, match="未知 mode"):
        build_for_paper("P999", _doc([], []), mode="fuzzy")


def test_p001_still_uses_the_hand_written_table():
    """P001 有表就走表，不能被自建模式悄悄接管——否则 S16 的 10 实体判据失效。"""

    if not (EXTRACTION_DIR / "P001_DPR.json").is_file():
        pytest.skip("抽取产物不在本机")
    # S16 人工表回归需显式指定 aligned，auto 优先 V2 核验表。
    result = build_for_paper("P001", _load("P001"), mode="aligned")
    assert result.mode == MODE_ALIGNED
    assert len(_method_ids(result)) == 10


# ---------------------------------------------------------------------------
# id 与顺序
# ---------------------------------------------------------------------------


def test_ids_follow_input_order_and_are_contiguous():
    """id 按「proposed 先、used 后」的首次出现顺序编号，不留空洞。"""

    result = build_for_paper(
        "P999",
        _doc(
            [("Alpha", "We propose Alpha."), ("Beta", "Beta is plugged in.")],
            [("Gamma", "Gamma is used."), ("Beta", "Beta is used again.")],
        ),
    )
    assert _method_ids(result) == ["P999_M001", "P999_M002", "P999_M003"]


def test_canonical_name_is_the_raw_name_not_a_guess():
    """自建模式不做语义归一：名字原样（仅空白/兼容字符归一）作为规范名。"""

    result = build_for_paper(
        "P999",
        _doc([("DPR（Dense Passage Retrieval）双编码器", "We use DPR.")], []),
    )
    names = {entity["entity_id"]: entity["canonical_name"] for entity in result.doc["entities"]}
    # NFKC 会把全角括号转半角，其余原样保留——不剥括注、不取括号内英文名
    assert names["P999_M001"] == "DPR(Dense Passage Retrieval)双编码器"


# ---------------------------------------------------------------------------
# 三条建边规则
# ---------------------------------------------------------------------------


def test_same_name_reuses_one_entity_and_one_edge():
    """``proposed[1]`` 与 ``used[0]`` 同名：一个实体、一条边，不是两条。"""

    result = build_for_paper(
        "P999",
        _doc(
            [("Alpha", "We propose Alpha."), ("Beta", "We use Beta.")],
            [("Beta", "Beta again.")],
        ),
    )
    assert _method_ids(result) == ["P999_M001", "P999_M002"]
    uses = [r for r in result.doc["relations"] if r["relation_type"] == "USES"]
    assert len(uses) == 1
    assert uses[0]["target_entity_id"] == "P999_M002"


def test_explicit_proposal_can_follow_borrowed_method():
    # 顺序调整后仍应选择有提出证据的 Alpha。
    result = build_for_paper(
        "P999",
        _doc(
            [("Beta", "We use Beta."), ("Alpha", "We propose Alpha.")],
            [("Gamma", "We use Gamma.")],
        ),
    )
    proposes = [r for r in result.doc["relations"] if r["relation_type"] == "PROPOSES"]
    assert len(proposes) == 1
    assert proposes[0]["target_entity_id"] == "P999_M002"
    assert proposes[0]["source_entity_id"] == "P999_PAPER"


def test_role_conflict_skips_edge_and_leaves_a_trace():
    """同一名字既被提出又被使用：实体只建一个，后来的 USES 不建边、必须留痕。"""

    result = build_for_paper(
        "P999",
        _doc(
            [("Alpha", "We propose Alpha.")],
            [("Alpha", "Alpha is also used.")],
        ),
    )
    assert _method_ids(result) == ["P999_M001"]
    assert [r["relation_type"] for r in result.doc["relations"]] == ["PROPOSES"]

    conflicts = _reviews(result, "proposes_or_uses")
    assert len(conflicts) == 1
    assert conflicts[0]["metadata"]["reason"] == "role_conflict"
    assert conflicts[0]["metadata"]["source_field"] == "paper.method.used_not_proposed[0]"


def test_blank_name_builds_no_entity():
    result = build_for_paper("P999", _doc([("Alpha", "We propose Alpha.")], [("   ", "??")]))
    assert _method_ids(result) == ["P999_M001"]
    unmapped = [r for r in _reviews(result) if r["metadata"].get("reason") == "unmapped"]
    assert len(unmapped) == 1


def test_self_named_never_emits_applied_to():
    """A 通道的硬规则 2 在自建模式下同样成立（笛卡尔风险不因缺表而消失）。"""

    result = build_for_paper(
        "P999",
        _doc(
            [("Alpha", "We propose Alpha.")],
            [("Beta", "We use Beta."), ("Gamma", "We use Gamma.")],
        ),
    )
    assert {r["relation_type"] for r in result.doc["relations"]} == {"PROPOSES", "USES"}


# ---------------------------------------------------------------------------
# 留痕与自检
# ---------------------------------------------------------------------------


def test_one_summary_review_lists_every_self_named_entity():
    """上百个未对齐名字只发一条汇总 review，附完整 id→名字映射。"""

    result = build_for_paper(
        "P999",
        _doc(
            [("Alpha", "We propose Alpha."), ("Beta", "We use Beta.")],
            [("Gamma", "We use Gamma.")],
        ),
    )
    summaries = [
        item
        for item in _reviews(result)
        if item["metadata"].get("kind") == "self_named_entities"
    ]
    assert len(summaries) == 1
    assert summaries[0]["metadata"]["names"] == {
        "P999_M001": "Alpha",
        "P999_M002": "Beta",
        "P999_M003": "Gamma",
    }
    assert result.stats.self_named_entities == 3


def test_table_self_check_passes_on_generated_table():
    doc = _doc(
        [("Alpha", "We propose Alpha."), ("Beta", "We use Beta.")],
        [("Beta", "Beta again."), ("Alpha", "Alpha used.")],
    )
    table = build_self_named_table("P999", doc)
    assert table.check(extraction_doc=doc) == []
    assert table.counts() == {"proposes": 1, "uses": 1, "unmapped": 1}


def test_generated_table_does_not_claim_a_reference_graph():
    """自建表的 targets 是新造 id，任何「目标必须存在于图谱」的检查都不该套在它头上。"""

    doc = _doc([("Alpha", "We propose Alpha.")], [])
    table = build_self_named_table("P999", doc)
    assert table.mode == MODE_SELF_NAMED
    assert table.target_graph is None
    assert table.entity_defaults["P999_M001"]["self_named"] is True


# ---------------------------------------------------------------------------
# 真实数据
# ---------------------------------------------------------------------------


@needs_data
@pytest.mark.parametrize("paper_id", ["P001", "P002", "P004", "P019"])
def test_self_named_graph_passes_validators(paper_id):
    """自建产物必须能过 R1–R13 的 0 error，而不是靠 warning 兜底。"""

    result = build_for_paper(paper_id, _load(paper_id), mode="self_named")
    report = validate_doc(
        result.doc, build_context(paper_id, PROFILE_AUTO), profile=PROFILE_AUTO
    )
    assert report.errors == [], [issue.message for issue in report.errors]
    assert result.stats.self_named_entities > 0


@needs_data
def test_self_named_does_not_break_paper_entity_evidence():
    """Paper 实体只用 ``paper.title`` 一条证据，不因自建而改来源字段。"""

    result = build_for_paper("P001", _load("P001"), mode="self_named")
    paper = [e for e in result.doc["entities"] if e["entity_type"] == "Paper"][0]
    assert len(paper["evidence"]) == 1
    assert paper["evidence"][0]["source_field"] == "paper.title"
    assert paper["evidence"][0]["page"] is None


# ---------------------------------------------------------------------------
# 英文别名（方案二：只增检索信息，不改 canonical_name）
# ---------------------------------------------------------------------------


def _aliases_of(name: str) -> list[str]:
    table = build_self_named_table("P999", _doc([(name, "We use it.")], []))
    return table.entity_defaults["P999_M001"]["aliases"]


def test_alias_is_added_without_touching_canonical_name():
    """中文描述型实体补英文别名，主名保持抽取产物原值——身份不变，只是可检索。"""

    name = "BM25 检索基线"
    table = build_self_named_table("P999", _doc([(name, "We use BM25.")], []))
    entity = table.entity_defaults["P999_M001"]
    assert entity["canonical_name"] == name
    assert entity["aliases"] == ["BM25"]


def test_formula_name_gets_no_alias():
    """``sim`` / ``T E`` 这类碎片是纯噪音，公式整条跳过。"""

    assert _aliases_of("内积相似度 sim(q,p) = E_Q(q)^T E_P(p)") == []


def test_citation_fragment_is_not_an_alias():
    aliases = _aliases_of("Feng et al. (2020) 的 KG 子图检索流程")
    assert "KG" in aliases
    assert not any("et al" in alias for alias in aliases)


def test_alias_never_repeats_the_canonical_name():
    assert _aliases_of("FAISS") == []


def test_aliases_are_capped():
    assert len(_aliases_of("A1 + B2 + C3 + D4 + E5")) <= 4


def test_alias_splits_composite_names():
    """``BM25+DPR 线性融合`` 应给出两个术语，而不是一个 ``BM25+DPR 线性融合``。"""

    assert _aliases_of("BM25+DPR 线性融合") == ["BM25", "DPR"]


@needs_data
def test_real_entity_gets_its_english_terms():
    result = build_for_paper("P001", _load("P001"), mode="self_named")
    faiss = [
        entity
        for entity in result.doc["entities"]
        if entity["entity_type"] == "Method"
        and entity["canonical_name"].startswith("FAISS 离线索引")
    ][0]
    assert "FAISS" in faiss["aliases"]
    assert result.stats.self_named_aliases > 0
