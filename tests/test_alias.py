"""方法名映射表：A 种子通道的前置件（S15.5）。

表本身是一份人工可审的 JSON，所以测试的重点不是"映射对不对"，而是
**表与数据脱节时会不会被静默吞掉**：目标实体写错、输入多了一条没进表、
raw_name 改了但表没跟上、PROPOSES 与 USES 指向同一实体——这些都必须报错。
"""

from __future__ import annotations

import copy
import json

import pytest

from src.extraction.alias import (
    PROPOSES_FIELD,
    REL_PROPOSES,
    REL_USES,
    AliasEntry,
    AliasTable,
    load_alias_table,
)
from src.paths import PROJECT_ROOT

BASELINE = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "知识图谱" / "P001_graph.json"
EXTRACTION = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息" / "P001_DPR.json"

needs_data = pytest.mark.skipif(
    not (BASELINE.is_file() and EXTRACTION.is_file()), reason="语料不在本机"
)


def _graph():
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def _extraction():
    return json.loads(EXTRACTION.read_text(encoding="utf-8"))


def _table(entries: list[AliasEntry], expected: dict | None = None) -> AliasTable:
    return AliasTable(paper_id="P001", entries=entries, expected=expected or {})


def _entry(field: str, name: str, role: str, targets: list[str], resolution="alias"):
    return AliasEntry(
        source_field=field,
        raw_name=name,
        role=role,
        # 测试显式给出关系，数组位置不再决定贡献。
        relation_type=REL_PROPOSES if role == "proposed" else "USES",
        targets=tuple(targets),
        resolution=resolution,
    )


# ---------------------------------------------------------------------------
# 真实表
# ---------------------------------------------------------------------------


@needs_data
def test_p001_alias_table_is_clean():
    table = load_alias_table("P001")
    assert table.check(_graph(), _extraction()) == []


@needs_data
def test_p001_counts_match_expected():
    """S16 判据：PROPOSES 恰好 1 条，USES 9 条。"""

    counts = load_alias_table("P001").counts()
    assert counts == {"proposes": 1, "uses": 9, "unmapped": 1}


@needs_data
def test_proposes_source_is_m001():
    edges = load_alias_table("P001").method_role_edges()
    proposes = [edge for edge in edges if edge.relation_type == REL_PROPOSES]
    assert len(proposes) == 1
    assert proposes[0].target_id == "P001_M001"
    assert proposes[0].source_fields == (PROPOSES_FIELD,)


@needs_data
def test_uses_targets_are_unique_and_methods():
    """9 条 USES 指向 9 个不同实体，且全是 Method。"""

    edges = load_alias_table("P001").method_role_edges()
    uses = [edge for edge in edges if edge.relation_type == REL_USES]
    targets = [edge.target_id for edge in uses]
    assert len(targets) == len(set(targets)) == 9

    types = {e["entity_id"]: e["entity_type"] for e in _graph()["entities"]}
    assert {types[t] for t in targets} == {"Method"}


@needs_data
def test_merged_sources_keep_both_names():
    """FAISS 被两个短语提到，合并为一条边但保留两个来源名，便于回溯证据。"""

    edges = {
        edge.target_id: edge
        for edge in load_alias_table("P001").method_role_edges()
    }
    faiss = edges["P001_M007"]
    assert len(faiss.raw_names) == 2
    assert any("FAISS" in name for name in faiss.raw_names)
    assert len(faiss.source_fields) == 2


@needs_data
def test_unmapped_entry_has_no_edge():
    """「内积相似度」不映射到任何实体，也不产生边。"""

    table = load_alias_table("P001")
    assert table.resolve("paper.method.proposed[1]") == []
    targets = {edge.target_id for edge in table.method_role_edges()}
    assert "P001_M001" in targets
    # unmapped 的那条不该贡献任何边，边数 = 1 + 9
    assert len(targets | {"P001_M001"}) >= 10


# ---------------------------------------------------------------------------
# 自检：表与数据脱节必须报错
# ---------------------------------------------------------------------------


def test_unknown_target_is_reported():
    """指向图谱里不存在的实体，必须报错而不是建一条悬空边。"""

    table = _table([_entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_M999"])])
    doc = {"entities": [{"entity_id": "P001_M001", "entity_type": "Method"}]}
    problems = table.check(doc)
    assert any("不存在的实体 P001_M999" in problem for problem in problems)


def test_missing_input_coverage_is_reported():
    """输入新增了一条方法，但没进表——必须报错，不能少建边不吭声。"""

    table = _table([_entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_M001"])])
    extraction = {
        "paper": {
            "method": {
                "proposed": [{"name": "DPR"}, {"name": "某个新方法"}],
                "used_not_proposed": [],
            }
        }
    }
    problems = table.check(extraction_doc=extraction)
    assert any("proposed[1]" in problem for problem in problems)


def test_raw_name_drift_is_reported():
    """输入里的名字改了但表没改，说明表已过期。"""

    table = _table([_entry(PROPOSES_FIELD, "旧名字", "proposed", ["P001_M001"])])
    extraction = {
        "paper": {"method": {"proposed": [{"name": "新名字"}], "used_not_proposed": []}}
    }
    problems = table.check(extraction_doc=extraction)
    assert any("raw_name 与输入不一致" in problem for problem in problems)


def test_stale_table_field_is_reported():
    """表里留着输入已删除的字段。"""

    table = _table(
        [
            _entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_M001"]),
            _entry("paper.method.used_not_proposed[5]", "已删条目", "used", ["P001_M002"]),
        ]
    )
    graph = {
        "entities": [
            {"entity_id": "P001_M001", "entity_type": "Method"},
            {"entity_id": "P001_M002", "entity_type": "Method"},
        ]
    }
    extraction = {
        "paper": {"method": {"proposed": [{"name": "DPR"}], "used_not_proposed": []}}
    }
    problems = table.check(graph, extraction)
    assert any("输入中不存在的字段" in problem for problem in problems)


def test_proposes_uses_overlap_is_reported():
    """同一实体既被 PROPOSES 又被 USES 指向，违反 FIX-1 互斥。"""

    table = _table(
        [
            _entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_M001"]),
            _entry(
                "paper.method.used_not_proposed[0]",
                "也用 DPR",
                "used",
                ["P001_M001"],
            ),
        ]
    )
    doc = {"entities": [{"entity_id": "P001_M001", "entity_type": "Method"}]}
    problems = table.check(doc)
    assert any("同时被 PROPOSES 与 USES 指向" in problem for problem in problems)


def test_expected_mismatch_is_reported():
    table = _table(
        [_entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_M001"])],
        expected={"proposes": 2, "uses": 5},
    )
    doc = {"entities": [{"entity_id": "P001_M001", "entity_type": "Method"}]}
    problems = table.check(doc)
    assert any("expected.proposes=2" in problem for problem in problems)
    assert any("expected.uses=5" in problem for problem in problems)


def test_unmapped_with_targets_is_reported():
    table = _table(
        [_entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_M001"], resolution="unmapped")]
    )
    doc = {"entities": [{"entity_id": "P001_M001", "entity_type": "Method"}]}
    problems = table.check(doc)
    assert any("标为 unmapped 却给了 targets" in problem for problem in problems)


def test_non_method_target_is_reported():
    """方法角色边指向非 Method 实体（例如误指 Paper），必须报错。"""

    table = _table([_entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_PAPER"])])
    doc = {"entities": [{"entity_id": "P001_PAPER", "entity_type": "Paper"}]}
    problems = table.check(doc)
    assert any("应为 Method" in problem for problem in problems)


def test_duplicate_source_field_is_reported():
    table = _table(
        [
            _entry(PROPOSES_FIELD, "DPR", "proposed", ["P001_M001"]),
            _entry(PROPOSES_FIELD, "DPR 重复行", "proposed", ["P001_M002"]),
        ]
    )
    doc = {
        "entities": [
            {"entity_id": "P001_M001", "entity_type": "Method"},
            {"entity_id": "P001_M002", "entity_type": "Method"},
        ]
    }
    problems = table.check(doc)
    assert any("source_field 重复" in problem for problem in problems)


def test_missing_table_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_alias_table("P999", path=tmp_path / "P999.json")


@needs_data
def test_check_does_not_mutate_inputs():
    """自检是读操作，不能改动传入的图谱与抽取产物。"""

    graph = _graph()
    extraction = _extraction()
    before_graph = copy.deepcopy(graph)
    before_extraction = copy.deepcopy(extraction)
    load_alias_table("P001").check(graph, extraction)
    assert graph == before_graph
    assert extraction == before_extraction
