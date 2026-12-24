"""T4 复合字段拆分、多候选核验、贡献归属与综述隔离测试。"""

from __future__ import annotations

import copy
import json
import sys

import pytest

from src.extraction.alias import check_review_table, load_review_table
from src.extraction.seed_channel import build_reviewed_seed
from src.extraction.validators import build_context
from src.paths import PROJECT_ROOT

SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_extraction(pid: str) -> dict:
    return json.loads(next((PROJECT_ROOT / "data/extraction").glob(f"{pid}_*.json")).read_text(encoding="utf-8"))


def test_p020_draft_splits_compound_entities_and_never_auto_proposes():
    import draft_review_tables

    decisions = json.loads((PROJECT_ROOT / "storage/logs/review_decisions_v1.json").read_text(encoding="utf-8"))["items"]
    p020_path = PROJECT_ROOT / "data/extraction/P020_paper.json"
    p020_doc = json.loads(p020_path.read_text(encoding="utf-8"))
    # 主 JSON 保持 schema_version=1.1.1 和六字段证据不变
    assert p020_doc["schema_version"] == "1.1.1"
    ev_keys = set(p020_doc["paper"]["method"]["proposed"][2]["evidence"].keys())
    assert {"section", "page", "pdf_page_index", "page_type", "quote", "meta"} == ev_keys

    drafted = draft_review_tables.draft(p020_path, decisions)
    # 未经证据核对的候选均未自动生成 PROPOSES
    assert all(e["relation_type"] is None and e["decided_by"] is None for e in drafted["entries"])

    # paper.method.proposed[2] 应拆出 OPENSCHOLAR-RETRIEVER 与 OPENSCHOLAR-RERANKER 两个独立候选
    prop2 = [e for e in drafted["entries"] if e["source_field"] == "paper.method.proposed[2]"]
    assert [e["candidate_name"] for e in prop2] == ["OPENSCHOLAR-RETRIEVER", "OPENSCHOLAR-RERANKER"]
    assert all(e["candidate_count"] == 2 for e in prop2)

    # ScholarQABench、改编子集、待核子集、沿用语料来源、OSDS 逐项区分状态建议
    by_field = {e["source_field"]: e for e in drafted["entries"] if e["candidate_index"] == 1}
    assert by_field["paper.datasets[0]"]["suggested_contribution_status"] == "proposed_new"  # SCHOLARQABENCH
    assert by_field["paper.datasets[1]"]["suggested_contribution_status"] == "adapted"       # SciFact（改编）
    assert by_field["paper.datasets[2]"]["suggested_contribution_status"] == "adapted"       # PubMedQA（改编）
    assert by_field["paper.datasets[3]"]["suggested_contribution_status"] == "adapted"       # QASA（改编）
    assert by_field["paper.datasets[4]"]["suggested_contribution_status"] == "uncertain"     # SCHOLARQA-CS（表格摘录，待核新建证据）
    assert by_field["paper.datasets[8]"]["suggested_contribution_status"] == "reused"        # peS2o v3（OSDS 语料来源）
    assert by_field["paper.method.proposed[1]"]["suggested_contribution_status"] == "uncertain"  # OSDS 依赖 peS2o v3，待显式确认贡献


def test_multi_candidate_same_source_field_passes_validation_and_keeps_drift_guard():
    extraction = _load_extraction("P020")
    paper = extraction["paper"]
    table = copy.deepcopy(load_review_table("P020", paper))

    # 把原本挂在 source_field="body" 的 OpenScholar-Reranker 改回它真实的复合来源 paper.method.proposed[2]
    for entry in table["entries"]:
        if entry.get("canonical_name") == "OpenScholar-Reranker":
            entry["source_field"] = "paper.method.proposed[2]"
            entry["raw_name"] = "OPENSCHOLAR-RETRIEVER / OPENSCHOLAR-RERANKER"
            entry["contribution_status"] = "proposed_new"
        elif entry.get("canonical_name") == "OpenScholar-Retriever":
            entry["contribution_status"] = "proposed_new"

    # 同一 source_field 关联两个独立候选，应通过 check_review_table 并生成两条 PROPOSES 边
    check_review_table(table, "P020", paper)
    ctx = build_context("P020", chunks=[])
    seed = build_reviewed_seed(extraction, table, ctx.blocks)
    proposed_names = {
        next(e["canonical_name"] for e in seed.doc["entities"] if e["entity_id"] == r["target_entity_id"])
        for r in seed.doc["relations"]
        if r["relation_type"] == "PROPOSES"
    }
    assert {"OpenScholar-Retriever", "OpenScholar-Reranker"} <= proposed_names

    # 保留原名与顺序漂移校验：交换 proposed[0] 与 proposed[2] 仍必须报漂移
    mutated_paper = copy.deepcopy(paper)
    mutated_paper["method"]["proposed"][0], mutated_paper["method"]["proposed"][2] = (
        mutated_paper["method"]["proposed"][2],
        mutated_paper["method"]["proposed"][0],
    )
    with pytest.raises(ValueError, match="漂移"):
        check_review_table(table, "P020", mutated_paper)

    # 未经贡献确认的 adapted / uncertain 候选不得生成 PROPOSES
    bad_table = copy.deepcopy(table)
    for entry in bad_table["entries"]:
        if entry.get("canonical_name") == "OpenScholar-Reranker":
            entry["contribution_status"] = "adapted"
            entry.pop("confirmed_contribution", None)
    with pytest.raises(ValueError, match="PROPOSES"):
        check_review_table(bad_table, "P020", paper)


def test_survey_papers_p008_and_p017_forbid_experimental_relations():
    import draft_review_tables

    decisions = json.loads((PROJECT_ROOT / "storage/logs/review_decisions_v1.json").read_text(encoding="utf-8"))["items"]
    for pid in ("P008", "P017"):
        ext_path = next((PROJECT_ROOT / "data/extraction").glob(f"{pid}_*.json"))
        drafted = draft_review_tables.draft(ext_path, decisions)
        assert all(e["suggested_contribution_status"] == "surveyed_only" for e in drafted["entries"])

        paper = _load_extraction(pid)["paper"]
        table = copy.deepcopy(load_review_table(pid, paper))
        # 故意把第一条 surveyed_only 强行加上 USES 关系，必须被校验拦截
        first = table["entries"][0]
        first["contribution_status"] = "surveyed_only"
        first["entity_type"] = "Method"
        first["relation_type"] = "USES"
        with pytest.raises(ValueError, match="仅综述对象不得新增实验关系"):
            check_review_table(table, pid, paper)
