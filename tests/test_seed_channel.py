"""A 种子通道：方法子图的建边规则（S16）。

重点不是"跑通"，而是四条硬规则不被绕开：

1. P001 人工对照表明确 DPR 是唯一贡献，保留旧版回归，无位置推断
2. **不产** ``APPLIED_TO``（笛卡尔风险）
3. 证据经 ``is_quotable``，被拒的进 ``review_items`` 而不是静默丢
4. ``page`` 一律 ``None``（输入的期刊页码不是语料页码）
"""

from __future__ import annotations

import copy
import json

import pytest

from src.extraction.alias import load_alias_table
from src.extraction.seed_channel import (
    CHANNEL_A,
    build_for_paper,
    build_evidence,
    build_seed_graph,
    item_at,
)
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.paths import PROJECT_ROOT

EXTRACTION = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息" / "P001_DPR.json"

needs_data = pytest.mark.skipif(not EXTRACTION.is_file(), reason="抽取产物不在本机")


def _extraction() -> dict:
    return json.loads(EXTRACTION.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def p001():
    if not EXTRACTION.is_file():
        pytest.skip("抽取产物不在本机")
    # 固定旧版人工表对照，V2 六类实体在 test_kg_v2 中独立验收。
    return build_for_paper("P001", _extraction(), mode="aligned")


# ---------------------------------------------------------------------------
# 四条硬规则
# ---------------------------------------------------------------------------


def test_proposes_is_exactly_one_and_sourced_from_paper(p001):
    proposes = [r for r in p001.doc["relations"] if r["relation_type"] == "PROPOSES"]
    assert len(proposes) == 1
    assert proposes[0]["source_entity_id"] == "P001_PAPER"
    assert proposes[0]["target_entity_id"] == "P001_M001"


def test_uses_has_nine_unique_method_targets(p001):
    uses = [r for r in p001.doc["relations"] if r["relation_type"] == "USES"]
    targets = [r["target_entity_id"] for r in uses]
    assert len(targets) == 9
    assert len(set(targets)) == 9  # 去重后不再有基线那对重复边


def test_proposes_and_uses_do_not_overlap(p001):
    propose_targets = {
        r["target_entity_id"] for r in p001.doc["relations"] if r["relation_type"] == "PROPOSES"
    }
    use_targets = {
        r["target_entity_id"] for r in p001.doc["relations"] if r["relation_type"] == "USES"
    }
    assert propose_targets & use_targets == set()


def test_no_applied_to_edges(p001):
    types = {r["relation_type"] for r in p001.doc["relations"]}
    assert "APPLIED_TO" not in types
    assert types == {"PROPOSES", "USES"}


def test_all_pages_are_null(p001):
    """输入的 page 是期刊连续页码（6771…），不得写到图谱证据上。"""

    for entity in p001.doc["entities"]:
        for ev in entity["evidence"]:
            assert ev["page"] is None, entity["entity_id"]
    for relation in p001.doc["relations"]:
        for ev in relation["evidence"]:
            assert ev["page"] is None, relation["relation_id"]


def test_generation_channel_marks_auto(p001):
    """产物带 A 通道标记，校验器据此走 auto 档（R12 才拦得住缺端点证据）。"""

    assert p001.doc["generation"]["channel"] == CHANNEL_A
    assert validate_doc(p001.doc, None).profile == PROFILE_AUTO


# ---------------------------------------------------------------------------
# 骨架与统计
# ---------------------------------------------------------------------------


def test_entity_shape(p001):
    kinds = sorted(e["entity_type"] for e in p001.doc["entities"])
    assert kinds == ["Method"] * 10 + ["Paper"]
    for entity in p001.doc["entities"]:
        if entity["entity_type"] == "Method":
            assert entity["method_category"]


def test_summary_matches_actual(p001):
    summary = p001.doc["extraction_summary"]
    assert summary["entity_count"] == len(p001.doc["entities"])
    assert summary["relation_count"] == len(p001.doc["relations"])
    assert summary["relation_type_counts"] == {"USES": 9, "PROPOSES": 1}
    assert summary["seed"]["uses"] == 9


def test_evidence_has_source_field_and_location(p001):
    """证据必须带来源字段路径，R11 白名单与 R1 标题豁免都依赖它。"""

    for relation in p001.doc["relations"]:
        ev = relation["evidence"][0]
        assert ev["source_field"].startswith("paper.method.")
        assert ev["source_location"].startswith("抽取产物")
        assert ev["evidence_text"]


# ---------------------------------------------------------------------------
# 端到端验收
# ---------------------------------------------------------------------------


@needs_data
def test_p001_seed_graph_passes_validator():
    """S16 判据：A 通道产物可直接通过 R1–R13（auto 档，error 与 warning 均为 0）。"""

    result = build_for_paper("P001", _extraction(), mode="aligned")
    report = validate_doc(
        result.doc, build_context("P001", PROFILE_AUTO), profile=PROFILE_AUTO
    )
    assert report.errors == [], report.summary()
    assert report.warnings == [], report.summary()
    assert report.stats["evidence"]["none"] == 0


# ---------------------------------------------------------------------------
# 拒绝路径：证据不可引用
# ---------------------------------------------------------------------------


def test_rejected_quote_goes_to_review_not_silently_dropped():
    """把 proposed[1] 的证据改成校对注记，该条目必须落 review_items 且不建边。"""

    doc = _extraction()
    # 用 proposed[2]（有映射、一词拆二）而不是 proposed[1]——后者本身 unmapped，
    # 走的是另一条分支，测不到证据拒收
    doc["paper"]["method"]["proposed"][2]["evidence"]["quote"] = "文本中该字段出现次数为 0"
    result = build_seed_graph(doc, load_alias_table("P001"))

    assert result.stats.rejected_evidence >= 1
    assert result.doc["review_items"], "被拒证据必须留痕"
    rejected = [
        item for item in result.doc["review_items"]
        if item["metadata"].get("reason") == "proofreading_note"
    ]
    assert rejected
    # 该条目拆向两个实体，未建边时仍把两个目标列出来供人工核对
    assert set(rejected[0]["related_entity_ids"]) == {"P001_M002", "P001_M003"}


def test_meta_flagged_quote_is_rejected():
    """``meta=True`` 是抽取环节的「非正文」标记，即使文本合法也不得作证据。"""

    doc = _extraction()
    doc["paper"]["method"]["used_not_proposed"][0]["evidence"]["meta"] = True
    result = build_seed_graph(doc, load_alias_table("P001"))

    rejected = [
        item for item in result.doc["review_items"]
        if item["metadata"].get("reason") == "meta_only"
    ]
    assert rejected
    targets = {r["target_entity_id"] for r in result.doc["relations"]}
    assert "P001_M005" not in targets


def test_unmapped_entry_builds_no_entity():
    """「内积相似度」无对应实体，既不建实体也不建边，但要留痕。"""

    result = build_for_paper("P001", _extraction(), mode="aligned")
    assert result.stats.unmapped == 1
    names = {e["canonical_name"] for e in result.doc["entities"]}
    assert not any("内积" in name for name in names)

    unmapped = [
        item for item in result.doc["review_items"]
        if item["metadata"].get("reason") == "unmapped"
    ]
    assert len(unmapped) == 1
    assert unmapped[0]["metadata"]["source_field"] == "paper.method.proposed[1]"


def test_missing_title_produces_problem_and_no_paper_entity():
    doc = _extraction()
    doc["paper"]["title"]["evidence"]["quote"] = ""
    result = build_seed_graph(doc, load_alias_table("P001"))
    assert result.problems
    assert all(e["entity_type"] != "Paper" for e in result.doc["entities"])
    # Paper 缺失时不能建边（没有合法起点）
    assert result.doc["relations"] == []


# ---------------------------------------------------------------------------
# 纯函数与输入安全
# ---------------------------------------------------------------------------


def test_build_does_not_mutate_extraction():
    doc = _extraction()
    snapshot = copy.deepcopy(doc)
    build_for_paper("P001", doc, mode="aligned")
    assert doc == snapshot


def test_build_evidence_forces_null_page():
    ev = build_evidence(
        {"quote": "some quoted text here", "section": "3 Method", "page": 6771},
        "paper.method.proposed[0]",
    )
    assert ev["page"] is None
    assert ev["section"] == "3 Method"


def test_item_at_resolves_nested_path():
    doc = {"paper": {"method": {"proposed": [{"name": "a"}, {"name": "b"}]}}}
    assert item_at(doc, "paper.method.proposed[1]") == {"name": "b"}
    assert item_at(doc, "paper.method.proposed[9]") is None
    assert item_at(doc, "paper.method.missing[0]") is None


def test_paper_id_override():
    result = build_seed_graph(
        _extraction(), load_alias_table("P001"), paper_id="PXYZ"
    )
    assert result.doc["paper_id"] == "PXYZ"
    assert result.doc["relations"][0]["source_entity_id"] == "PXYZ_PAPER"
    assert result.doc["relations"][0]["relation_id"].startswith("PXYZ_R")


def test_build_for_paper_refuses_broken_table():
    """表与输入脱节时必须抛错，不能悄悄少建边。"""

    doc = _extraction()
    doc["paper"]["method"]["proposed"].append({"name": "新增但未进表的方法"})
    with pytest.raises(ValueError, match="映射表自检未通过"):
        build_for_paper("P001", doc, mode="aligned")
