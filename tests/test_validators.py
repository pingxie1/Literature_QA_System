"""R1–R15 校验器测试：每条规则正反各一（FINAL §6.5 的测试清单）。

测试不依赖真实语料，全部用最小可复现结构，避免「语料一变测试就飘」。
唯一例外是末尾两条基线测试，它们锁死「P001 人工产物必须 0 error」这个 S15 判据。
"""

from __future__ import annotations

import copy
import json

import pytest

from src.extraction.validators import (
    PROFILE_AUTO,
    PROFILE_MANUAL,
    LEVEL_ERROR,
    LEVEL_INFO,
    LEVEL_WARNING,
    ValidationContext,
    mentions,
    validate_doc,
)
from src.paths import PROJECT_ROOT

#: 一句真实存在的正文，同时覆盖方法名与任务名（供 R12 正例使用）。
BODY = "Dense Passage Retrieval (DPR) is a dense retriever for passage retrieval."
#: 表格内容。markdown 里是 ``| 79,168 |``，原抽取里是 ``79,168  58,880``——R1b 的存在理由。
TABLE_MD = "| Dataset | Train |\n| --- | --- |\n| Natural Questions | 79,168 |"

BLOCKS = [
    {
        "block_id": "P001:B0001",
        "block_type": "paragraph",
        "content": BODY,
        "section": "1 Introduction",
        "section_path": ["1 Introduction"],
        "section_instance_id": "P001:S1",
        "zone": "body",
        "order": 1,
    },
    {
        "block_id": "P001:B0002",
        "block_type": "table",
        "content": TABLE_MD,
        "section": "4.2 Question Answering Datasets",
        "section_path": ["4.2 Question Answering Datasets"],
        "section_instance_id": "P001:S2",
        "zone": "body",
        "order": 2,
        "table": {
            "index": 1,
            "cells": [
                {"text": "Dataset", "row": 0, "col": 0, "rowspan": 1, "colspan": 1},
                {"text": "Train", "row": 0, "col": 1, "rowspan": 1, "colspan": 1},
                {
                    "text": "Natural Questions",
                    "row": 1,
                    "col": 0,
                    "rowspan": 1,
                    "colspan": 1,
                },
                {"text": "79,168", "row": 1, "col": 1, "rowspan": 1, "colspan": 1},
            ],
        },
    },
    {
        # 真实存在的正文，含方法名但**不含**任务名：R12 反例必须在 R1 之后仍然成立
        "block_id": "P001:B0003",
        "block_type": "paragraph",
        "content": (
            "Dense Passage Retrieval achieves strong results on several benchmarks. "
            "Natural Questions contains trivia questions."
        ),
        "section": "6.2 Results",
        "section_path": ["6.2 Results"],
        "section_instance_id": "P001:S3",
        "zone": "body",
        "order": 3,
    },
    {
        "block_id": "P001:B0004",
        "block_type": "reference_entry",
        "content": "[1] REALM. 2020.",
        "section": "References",
        "section_path": ["References"],
        "section_instance_id": "P001:S4",
        "zone": "references",
        "order": 4,
    },
    {
        # 原文**没有**句号：用于验证「截断后补标点」的机械修复
        "block_id": "P001:B0005",
        "block_type": "paragraph",
        "content": "We evaluate retrieval quality on five datasets",
        "section": "5.1 Main Results",
        "section_path": ["5.1 Main Results"],
        "section_instance_id": "P001:S5",
        "zone": "body",
        "order": 5,
    },
]

PAPER_TITLE = "Dense Passage Retrieval for Open-Domain Question Answering"


def ev(text: str, **extra) -> dict:
    payload = {"evidence_text": text, "section": "1 Introduction", "page": None}
    payload.update(extra)
    return payload


def entity(entity_id: str, name: str, entity_type: str, **extra) -> dict:
    payload = {
        "entity_id": entity_id,
        "canonical_name": name,
        "entity_type": entity_type,
        "aliases": [],
        "evidence": [ev(BODY)],
    }
    payload.update(extra)
    return payload


def relation(relation_id: str, source: str, target: str, relation_type: str, **extra) -> dict:
    payload = {
        "relation_id": relation_id,
        "source_entity_id": source,
        "target_entity_id": target,
        "relation_type": relation_type,
        "evidence": [ev(BODY)],
        "confidence": "high",
    }
    payload.update(extra)
    return payload


def make_doc(entities: list[dict], relations: list[dict], **extra) -> dict:
    doc = {
        "schema_version": "1.0",
        "paper_id": "P001",
        "paper_title": PAPER_TITLE,
        "entities": entities,
        "relations": relations,
        "review_items": [],
        "extraction_summary": {
            "entity_count": len(entities),
            "relation_count": len(relations),
            "review_item_count": 0,
            "entity_type_counts": {},
            "relation_type_counts": {},
        },
    }
    doc.update(extra)
    return doc


def base_entities() -> list[dict]:
    return [
        entity("P001_PAPER", PAPER_TITLE, "Paper"),
        entity(
            "P001_M001",
            "Dense Passage Retrieval",
            "Method",
            aliases=["DPR"],
            method_category="Retrieval_Model",
        ),
        entity("P001_T001", "Passage Retrieval", "Task"),
    ]


def ctx(profile: str = PROFILE_MANUAL) -> ValidationContext:
    return ValidationContext(
        paper_id="P001",
        paper_title=PAPER_TITLE,
        blocks=copy.deepcopy(BLOCKS),
        children=[],
        policy=None,
        profile=profile,
    )


def rules(report) -> list[str]:
    return [issue.rule for issue in report.issues]


# ---------------------------------------------------------------------------
# R1 证据可定位（R1a 正文 / R1b 表格）
# ---------------------------------------------------------------------------


def connected_doc(entities):
    return make_doc(entities, [
        relation("P001_R001", "P001_PAPER", "P001_M001", "USES"),
        relation("P001_R002", "P001_M001", "P001_T001", "APPLIED_TO"),
    ])


def test_r1a_body_quote_is_located_and_backfilled():
    """正例：正文证据是块内连续子串，命中后回填 block_id / quote_anchor。"""

    doc = connected_doc(base_entities())
    report = validate_doc(doc, ctx())
    matched = report.patched_doc["entities"][1]["evidence"][0]
    assert not report.errors
    assert matched["block_id"] == "P001:B0001"
    assert matched["quote_anchor"]["unit"] == "block_char_normalized"
    assert report.stats["evidence"]["block"] == 5


def test_r1a_invented_quote_is_rejected():
    """反例：证据在原文中不存在 → error 并移除该条证据。"""

    entities = base_entities()
    entities[1]["evidence"] = [ev(BODY), ev("This sentence never appears in the paper at all.")]
    doc = make_doc(entities, [])
    report = validate_doc(doc, ctx())
    assert "R1" in report.failed_rules()
    removed = report.patched_doc["entities"][1]["evidence"]
    assert len(removed) == 1  # 好的一条留下，坏的一条被移除
    assert all("never appears" not in item["evidence_text"] for item in removed)


def test_r1b_table_quote_uses_cell_locator():
    """正例：表格证据不要求子串命中，走 table_cell 坐标（FIX-3 / RF13）。"""

    entities = base_entities()
    entities[1]["evidence"] = [ev("Natural Questions 79,168", representation="table_markdown")]
    doc = connected_doc(entities)
    report = validate_doc(doc, ctx())
    matched = report.patched_doc["entities"][1]["evidence"][0]
    assert not report.errors
    assert matched["table_cell"]["table_index"] == 1
    assert matched["table_cell"]["row"] == 1
    assert matched["block_id"] == "P001:B0002"


def test_r1b_table_evidence_without_cell_coordinates_is_rejected():
    """反例：声明为表格证据，却只在正文里命中 → 缺 table_cell，error。"""

    entities = base_entities()
    entities[1]["evidence"] = [ev(BODY, representation="table_markdown")]
    doc = make_doc(entities, [])
    report = validate_doc(doc, ctx())
    assert any(issue.code == "table_cell_missing" for issue in report.errors)


def test_r1_title_evidence_compares_metadata_not_body():
    """题名类证据不进正文比对，只比对 paper_title（FIX-3 的 17 条书目 title）。"""

    entities = base_entities()
    entities[0]["evidence"] = [ev(PAPER_TITLE, section="标题", source_location="论文标题")]
    doc = make_doc(entities, [])
    report = validate_doc(doc, ctx())
    assert not any(issue.rule == "R1" for issue in report.issues)
    assert report.stats["evidence"]["title"] == 1


# ---------------------------------------------------------------------------
# R2 端点类型矩阵
# ---------------------------------------------------------------------------


def test_r2_valid_signature_passes():
    """正例：APPLIED_TO 为 Method → Task。"""

    doc = make_doc(base_entities(), [relation("P001_R001", "P001_M001", "P001_T001", "APPLIED_TO")])
    report = validate_doc(doc, ctx())
    assert "R2" not in rules(report)
    assert len(report.patched_doc["relations"]) == 1


def test_r2_wrong_signature_is_rejected():
    """反例：APPLIED_TO 写成 Paper → Task，矩阵不符，关系被拒。"""

    doc = make_doc(base_entities(), [relation("P001_R001", "P001_PAPER", "P001_T001", "APPLIED_TO")])
    report = validate_doc(doc, ctx())
    assert any(issue.code == "endpoint_type_mismatch" for issue in report.errors)
    assert report.patched_doc["relations"] == []


# ---------------------------------------------------------------------------
# R3 ID 规则
# ---------------------------------------------------------------------------


def test_r3_valid_ids_pass():
    """正例：编号符合 Pxxx_ 规范（M 与 MET 前缀不混用）。"""

    entities = base_entities() + [entity("P001_MET001", "Exact Match", "Metric", metric_category="Answer_Quality")]
    doc = make_doc(entities, [])
    report = validate_doc(doc, ctx())
    assert "R3" not in rules(report)


def test_r3_bad_ids_are_rejected():
    """反例：位数不足、前缀小写、关系编号不合规，一律拒绝。"""

    entities = base_entities() + [entity("P001_M1", "Bad Method", "Method", method_category="Other")]
    relations = [relation("P001-R001", "P001_M001", "P001_T001", "APPLIED_TO")]
    report = validate_doc(make_doc(entities, relations), ctx())
    assert sum(1 for issue in report.errors if issue.rule == "R3") == 2
    assert all(item["entity_id"] != "P001_M1" for item in report.patched_doc["entities"])
    assert report.patched_doc["relations"] == []


# ---------------------------------------------------------------------------
# R4 PROPOSES 唯一性
# ---------------------------------------------------------------------------


def test_r4_single_proposes_passes():
    """正例：主贡献只有 1 条 PROPOSES。"""

    doc = make_doc(
        base_entities(), [relation("P001_R001", "P001_PAPER", "P001_M001", "PROPOSES", role="proposed_contribution")]
    )
    report = validate_doc(doc, ctx())
    assert "R4" not in rules(report)


def test_r4_multiple_proposes_without_basis_are_reviewed_individually():
    """允许多项贡献，旧格式逐条提示补齐依据。"""

    entities = base_entities() + [
        entity("P001_M002", "BM25", "Method", method_category="Retrieval_Algorithm")
    ]
    relations = [
        relation("P001_R001", "P001_PAPER", "P001_M001", "PROPOSES", role="proposed_contribution"),
        relation("P001_R002", "P001_PAPER", "P001_M002", "PROPOSES", role="proposed_contribution"),
    ]
    report = validate_doc(make_doc(entities, relations), ctx())
    assert sum(issue.code == "missing_contribution_basis" for issue in report.warnings) == 2
    assert len(report.patched_doc["relations"]) == 2  # 不自动取舍


# ---------------------------------------------------------------------------
# R5 枚举白名单
# ---------------------------------------------------------------------------


def test_r5_valid_enums_pass():
    """正例：method_category / confidence / role 均在白名单内。"""

    doc = make_doc(
        base_entities(),
        [relation("P001_R001", "P001_PAPER", "P001_M001", "USES", role="baseline_retrieval")],
    )
    report = validate_doc(doc, ctx())
    assert "R5" not in rules(report)


def test_r5_invalid_enum_falls_back_and_leaves_trace():
    """反例：method_category 非法置 Other（有逃逸口），confidence 非法置 null（无逃逸口），

    两者都必须留 `auto_fixed=true` 的 review，不得静默修正（FIX-10）。
    """

    entities = base_entities()
    entities[1]["method_category"] = "RetrievalModel"  # 下划线写错
    relations = [relation("P001_R001", "P001_PAPER", "P001_M001", "USES", confidence="certain")]
    report = validate_doc(make_doc(entities, relations), ctx())
    patched = report.patched_doc
    assert patched["entities"][1]["method_category"] == "Other"
    assert patched["relations"][0]["confidence"] is None
    fixed = [issue for issue in report.issues if issue.rule == "R5"]
    assert len(fixed) == 2
    assert all(issue.details["auto_fixed"] is True for issue in fixed)


# ---------------------------------------------------------------------------
# R6 统计一致
# ---------------------------------------------------------------------------


def test_r6_consistent_summary_passes():
    """正例：extraction_summary 与实际计数一致。"""

    doc = connected_doc(base_entities())
    doc["extraction_summary"].update(
        {"entity_type_counts": {"Paper": 1, "Method": 1, "Task": 1},
         "relation_type_counts": {"USES": 1, "APPLIED_TO": 1}}
    )
    report = validate_doc(doc, ctx())
    assert "R6" not in rules(report)


def test_r6_stale_summary_recomputed():
    """反例：计数对不上 → 按实际重算并记 info。"""

    doc = make_doc(base_entities(), [])
    doc["extraction_summary"]["entity_count"] = 99
    report = validate_doc(doc, ctx())
    assert report.patched_doc["extraction_summary"]["entity_count"] == 3
    assert any(issue.code == "summary_recomputed" for issue in report.issues)
    assert all(issue.level == LEVEL_INFO for issue in report.issues if issue.rule == "R6")


# ---------------------------------------------------------------------------
# R7 CITES 双证据
# ---------------------------------------------------------------------------


def test_r7_cites_with_two_sided_evidence_passes():
    """正例：正文引用段 + 参考条目段都在。"""

    entities = base_entities() + [entity("P001_CITED001", "REALM", "Paper")]
    relations = [
        relation(
            "P001_R001",
            "P001_PAPER",
            "P001_CITED001",
            "CITES",
            evidence=[ev(BODY, section="1 Introduction"), ev("[1] REALM. 2020.", section="References")],
        )
    ]
    report = validate_doc(make_doc(entities, relations), ctx())
    assert "R7" not in rules(report)


def test_r7_cites_with_single_sided_evidence_flagged():
    """反例：只有正文段，缺参考条目段。"""

    entities = base_entities() + [entity("P001_CITED001", "REALM", "Paper")]
    relations = [
        relation(
            "P001_R001",
            "P001_PAPER",
            "P001_CITED001",
            "CITES",
            evidence=[ev(BODY, section="1 Introduction")],
        )
    ]
    report = validate_doc(make_doc(entities, relations), ctx())
    assert any(issue.code == "cites_single_sided" for issue in report.warnings)


# ---------------------------------------------------------------------------
# R8 端点存在性
# ---------------------------------------------------------------------------


def test_r8_existing_endpoints_pass():
    """正例：两端都能在 entities 里找到。"""

    doc = make_doc(base_entities(), [relation("P001_R001", "P001_M001", "P001_T001", "APPLIED_TO")])
    report = validate_doc(doc, ctx())
    assert "R8" not in rules(report)


def test_r8_dangling_endpoint_is_rejected():
    """反例：终点 ID 不存在 → 关系被拒。"""

    doc = make_doc(base_entities(), [relation("P001_R001", "P001_M001", "P001_T999", "APPLIED_TO")])
    report = validate_doc(doc, ctx())
    assert any(issue.code == "dangling_endpoint" for issue in report.errors)
    assert report.patched_doc["relations"] == []


# ---------------------------------------------------------------------------
# R9 空证据禁止
# ---------------------------------------------------------------------------


def test_r9_entity_with_evidence_passes():
    """正例：每个实体都有证据。"""

    report = validate_doc(make_doc(base_entities(), []), ctx())
    assert "R9" not in rules(report)


def test_r9_empty_evidence_is_rejected():
    """反例：证据数组为空 → 拒绝该实体（规范十二.4）。"""

    entities = base_entities()
    entities[2]["evidence"] = []
    report = validate_doc(make_doc(entities, []), ctx())
    assert any(issue.code == "evidence_cleared" for issue in report.errors)
    assert all(item["entity_id"] != "P001_T001" for item in report.patched_doc["entities"])


# ---------------------------------------------------------------------------
# R10 分类完整性
# ---------------------------------------------------------------------------


def test_r10_method_with_category_passes():
    """正例：Method / Metric 都有分类。"""

    entities = base_entities() + [
        entity("P001_MET001", "Exact Match", "Metric", metric_category="Answer_Quality")
    ]
    report = validate_doc(make_doc(entities, []), ctx())
    assert "R10" not in rules(report)


def test_r10_missing_category_filled_with_other():
    """反例：Method 缺分类 → 置 Other 并留 review，**不得**直接拒绝（FIX-10）。"""

    entities = base_entities()
    entities[1].pop("method_category")
    report = validate_doc(make_doc(entities, []), ctx())
    assert report.patched_doc["entities"][1]["method_category"] == "Other"
    assert len(report.patched_doc["entities"]) == 3  # 实体保留
    assert any(issue.rule == "R10" and issue.details["auto_fixed"] for issue in report.issues)


# ---------------------------------------------------------------------------
# R11 证据来源白名单
# ---------------------------------------------------------------------------


def test_r11_whitelisted_source_field_passes():
    """正例：证据来自 method.proposed，在白名单内。"""

    entities = base_entities()
    entities[1]["evidence"] = [ev(BODY, source_field="paper.method.proposed[0]")]
    report = validate_doc(make_doc(entities, []), ctx())
    assert "R11" not in rules(report)


def test_r11_bibliographic_field_is_dropped():
    """反例：doi 属 denylist，其下是校对注记，必须丢弃并记 evidence_insufficient（FIX-3）。"""

    entities = base_entities()
    entities[1]["evidence"] = [ev(BODY), ev("文本中 'doi' 出现次数为 0", source_field="paper.doi")]
    report = validate_doc(make_doc(entities, []), ctx())
    assert any(issue.rule == "R11" and issue.code == "evidence_denied_field" for issue in report.issues)
    assert len(report.patched_doc["entities"][1]["evidence"]) == 1


# ---------------------------------------------------------------------------
# R12 关系证据耦合
# ---------------------------------------------------------------------------


def test_r12_both_endpoints_present_passes():
    """正例：证据句同时提到方法名与任务名。"""

    doc = make_doc(base_entities(), [relation("P001_R001", "P001_M001", "P001_T001", "APPLIED_TO")])
    report = validate_doc(doc, ctx(PROFILE_AUTO))
    assert "R12" not in rules(report)


def test_r12_auto_profile_rejects_relation_missing_endpoint():
    """反例（auto）：证据只提一端 → error 并拒边。"""

    relations = [
        relation(
            "P001_R001",
            "P001_M001",
            "P001_T001",
            "APPLIED_TO",
            evidence=[ev("Dense Passage Retrieval achieves strong results on several benchmarks.")],
        )
    ]
    report = validate_doc(make_doc(base_entities(), relations), ctx(PROFILE_AUTO))
    assert any(issue.code == "endpoint_not_in_evidence" for issue in report.errors)
    assert report.patched_doc["relations"] == []


def test_r12_manual_profile_keeps_relation_as_review():
    """反例（manual）：同一情形只记 review，保留关系（人工已复核，S15 判据要求 0 error）。"""

    relations = [
        relation(
            "P001_R001",
            "P001_M001",
            "P001_T001",
            "APPLIED_TO",
            evidence=[ev("Dense Passage Retrieval achieves strong results on several benchmarks.")],
        )
    ]
    report = validate_doc(make_doc(base_entities(), relations), ctx(PROFILE_MANUAL))
    assert not report.errors
    assert any(issue.code == "endpoint_not_in_evidence" for issue in report.warnings)
    assert len(report.patched_doc["relations"]) == 1


def test_r12_paper_endpoint_is_exempt():
    """Paper 端点豁免：论文不在自己正文里写标题，要求共现会让 USES_DATASET 永远不通过。"""

    entities = base_entities()[:1] + [entity("P001_D001", "Natural Questions", "Dataset")]
    relations = [
        relation(
            "P001_R001",
            "P001_PAPER",
            "P001_D001",
            "USES_DATASET",
            evidence=[ev("Natural Questions contains trivia questions.")],
        )
    ]
    report = validate_doc(make_doc(entities, relations), ctx(PROFILE_AUTO))
    assert not report.errors
    assert len(report.patched_doc["relations"]) == 1


# ---------------------------------------------------------------------------
# 边界：mentions 与入参不可变
# ---------------------------------------------------------------------------


def test_mentions_uses_word_boundary_for_acronyms():
    """缩写必须词边界命中，否则 EM 会命中 system、STEM 会命中 the system。"""

    assert mentions("a system", ["EM"]) is False
    assert mentions("the system", ["STEM"]) is False
    assert mentions("EM score is 0.8", ["EM"]) is True
    assert mentions("our DPR-based models", ["DPR"]) is True
    assert mentions("ADPROM is different", ["DPR"]) is False


def test_validate_doc_does_not_mutate_input():
    """校验器不得修改入参：修正只落在 patched_doc（下游要能拿到原始产物做对照）。"""

    doc = make_doc(base_entities(), [])
    doc["entities"][1]["method_category"] = "BadCategory"
    snapshot = copy.deepcopy(doc)
    report = validate_doc(doc, ctx())
    assert doc == snapshot
    assert report.patched_doc["entities"][1]["method_category"] == "Other"


# ---------------------------------------------------------------------------
# S15 判据：P001 人工产物 0 error
# ---------------------------------------------------------------------------

BASELINE = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "知识图谱" / "P001_graph.json"


@pytest.mark.skipif(not BASELINE.is_file(), reason="人工基线不在本机")
def test_p001_manual_baseline_has_zero_errors():
    """S15 判据：人工产物必须 0 error。出现 error 说明校验口径比基线更严。"""

    with BASELINE.open(encoding="utf-8") as handle:
        doc = json.load(handle)
    report = validate_doc(doc, None)
    assert report.profile == PROFILE_MANUAL
    assert report.errors == [], report.summary()
    assert report.stats["evidence"]["none"] == 0


@pytest.mark.skipif(not BASELINE.is_file(), reason="人工基线不在本机")
def test_p001_auto_profile_enforces_coupling():
    """同一份产物按 auto 跑，R12 必须拦下缺端点证据的边（证明分档不是全放行）。"""

    with BASELINE.open(encoding="utf-8") as handle:
        doc = json.load(handle)
    report = validate_doc(doc, None, profile=PROFILE_AUTO)
    assert report.failed_rules() == ["R12", "R14"]
    assert len(report.patched_doc["relations"]) < len(doc["relations"])


def test_consecutive_bad_evidence_are_all_removed():
    """回归：R1/R11 遍历中移除证据会错位，连续两条坏证据必须都被移除（不能漏第二条）。"""

    entities = base_entities()
    entities[1]["evidence"] = [
        ev(BODY),
        ev("Invented sentence number one about retrieval."),
        ev("Invented sentence number two about retrieval."),
        ev(BODY),
    ]
    doc = make_doc(entities, [])
    report = validate_doc(doc, ctx())
    kept = report.patched_doc["entities"][1]["evidence"]
    assert len(kept) == 2, [item["evidence_text"][:30] for item in kept]
    assert sum(1 for issue in report.errors if issue.rule == "R1") == 2


def test_r5_does_not_skip_entity_after_rejection():
    """回归：R5 删非法类型实体时会错位，紧随其后的实体不能被跳过。"""

    entities = base_entities() + [
        entity("P001_X001", "Weird", "NotAType", evidence=[ev(BODY)]),
        entity("P001_M002", "BM25", "Method", method_category="NotACategory"),
    ]
    report = validate_doc(make_doc(entities, []), ctx())
    assert all(item["entity_id"] != "P001_X001" for item in report.patched_doc["entities"])
    # 第二个实体必须被检查到：非法分类要置 Other
    kept = {item["entity_id"]: item for item in report.patched_doc["entities"]}
    assert kept["P001_M002"]["method_category"] == "Other"


# ---------------------------------------------------------------------------
# R1 截断机械修复 + R12 根因诊断（S14 收尾新增）
# ---------------------------------------------------------------------------

NO_PERIOD = "We evaluate retrieval quality on five datasets"


def test_r1_truncated_quote_is_repaired_not_dropped():
    """截断后补标点 → 修回原文精确片段并保留，记 auto_fixed（不丢真证据）。"""

    entities = base_entities()
    entities[1]["evidence"] = [ev(BODY), ev(NO_PERIOD + ".")]
    doc = make_doc(entities, [])
    report = validate_doc(doc, ctx())
    kept = report.patched_doc["entities"][1]["evidence"]
    assert [item["evidence_text"] for item in kept] == [BODY, NO_PERIOD]
    assert report.stats["evidence"]["repaired"] == 1
    fixed = [issue for issue in report.issues if issue.code == "truncated_repaired"]
    assert len(fixed) == 1
    assert fixed[0].details["auto_fixed"] is True


def test_r1_truncated_with_content_difference_is_not_repaired():
    """末尾差异是实词（不是标点）→ 不修，仍报 truncated error（不能假装是补标点）。"""

    entities = base_entities()
    entities[1]["evidence"] = [ev(BODY), ev(NO_PERIOD + "X")]
    doc = make_doc(entities, [])
    report = validate_doc(doc, ctx())
    assert report.stats["evidence"]["repaired"] == 0
    assert any(
        issue.code == "truncated_quote" for issue in report.errors
    ), [issue.code for issue in report.errors]


def test_r12_diagnosis_reports_evidence_choice():
    """根因 evidence_choice：原文有共现句，直接给出可采用的句子。"""

    relations = [
        relation(
            "P001_R001",
            "P001_M001",
            "P001_T001",
            "APPLIED_TO",
            evidence=[ev("Natural Questions contains trivia questions.")],
        )
    ]
    report = validate_doc(make_doc(base_entities(), relations), ctx(PROFILE_MANUAL))
    issue = next(issue for issue in report.warnings if issue.rule == "R12")
    assert issue.details["root_cause"] == "evidence_choice"
    assert issue.details["suggested_evidence"]["block_id"] == "P001:B0001"


def test_r12_diagnosis_reports_naming_mismatch():
    """根因 naming_mismatch：端点名全文不出现，补证据无效，需补别名。"""

    entities = base_entities() + [entity("P001_T002", "Skyline Ranking", "Task")]
    relations = [
        relation(
            "P001_R001",
            "P001_M001",
            "P001_T002",
            "APPLIED_TO",
            evidence=[ev(BODY)],
        )
    ]
    report = validate_doc(make_doc(entities, relations), ctx(PROFILE_MANUAL))
    issue = next(issue for issue in report.warnings if issue.rule == "R12")
    assert issue.details["root_cause"] == "naming_mismatch"
    assert issue.details["absent_names"] == ["Skyline Ranking"]


def test_r12_diagnosis_reports_cross_sentence():
    """根因 cross_sentence：两端各自出现但不同句，R12 单句判据覆盖不到。"""

    split_blocks = [
        {
            "block_id": "P001:B0101",
            "block_type": "paragraph",
            "content": "Dense Passage Retrieval is a strong retriever.",
            "section": "1 Introduction",
            "section_path": ["1 Introduction"],
            "section_instance_id": "P001:S101",
            "zone": "body",
            "order": 101,
        },
        {
            "block_id": "P001:B0102",
            "block_type": "paragraph",
            "content": "Passage Retrieval has a long history in IR.",
            "section": "2 Background",
            "section_path": ["2 Background"],
            "section_instance_id": "P001:S102",
            "zone": "body",
            "order": 102,
        },
    ]
    local_ctx = ValidationContext(
        paper_id="P001",
        paper_title=PAPER_TITLE,
        blocks=split_blocks,
        children=[],
        policy=None,
        profile=PROFILE_MANUAL,
    )
    # 证据必须落在 split_blocks 里，否则会在 R1 阶段就被移除，走不到 R12
    entities = [
        entity("P001_PAPER", PAPER_TITLE, "Paper",
               evidence=[ev("Dense Passage Retrieval is a strong retriever.", section="1 Introduction")]),
        entity("P001_M001", "Dense Passage Retrieval", "Method", aliases=["DPR"],
               method_category="Retrieval_Model",
               evidence=[ev("Dense Passage Retrieval is a strong retriever.", section="1 Introduction")]),
        entity("P001_T001", "Passage Retrieval", "Task",
               evidence=[ev("Passage Retrieval has a long history in IR.", section="2 Background")]),
    ]
    relations = [
        relation(
            "P001_R001",
            "P001_M001",
            "P001_T001",
            "APPLIED_TO",
            evidence=[ev("Dense Passage Retrieval is a strong retriever.", section="1 Introduction")],
        )
    ]
    report = validate_doc(make_doc(entities, relations), local_ctx)
    issue = next(issue for issue in report.warnings if issue.rule == "R12")
    assert issue.details["root_cause"] == "cross_sentence"


def test_r12_diagnosis_skips_author_block_and_tables():
    """诊断候选不得来自作者栏：它的 section 就是论文标题，两端名都在标题里。

    没有 covers_any 这道闸，R020 曾把作者署名行当成「同时覆盖两端的句子」。
    """

    dirty_blocks = [
        {
            "block_id": "P001:B0201",
            "block_type": "paragraph",
            "content": "Dense Passage Retrieval is a strong retriever.",
            "section": "1 Introduction",
            "section_path": ["1 Introduction"],
            "section_instance_id": "P001:S201",
            "zone": "body",
            "order": 201,
        },
        {
            # 作者栏：section 直接就是论文标题（含 Method + Task 名），句子本身什么都没提
            "block_id": "P001:B0202",
            "block_type": "paragraph",
            "content": "Vladimir Karpukhin, Barlas Oguz, Sewon Min",
            "section": PAPER_TITLE,
            "section_path": [PAPER_TITLE],
            "section_instance_id": "P001:S202",
            "zone": "body",
            "order": 202,
        },
    ]
    local_ctx = ValidationContext(
        paper_id="P001",
        paper_title=PAPER_TITLE,
        blocks=dirty_blocks,
        children=[],
        policy=None,
        profile=PROFILE_MANUAL,
    )
    sentence = "Dense Passage Retrieval is a strong retriever."
    entities = [
        entity("P001_PAPER", PAPER_TITLE, "Paper", evidence=[ev(sentence)]),
        entity("P001_M001", "Dense Passage Retrieval", "Method", aliases=["DPR"],
               method_category="Retrieval_Model", evidence=[ev(sentence)]),
        entity("P001_T001", "Passage Retrieval", "Task", evidence=[ev(sentence)]),
    ]
    relations = [
        relation("P001_R001", "P001_M001", "P001_T001", "APPLIED_TO", evidence=[ev(sentence)])
    ]
    report = validate_doc(make_doc(entities, relations), local_ctx)
    issue = next(issue for issue in report.warnings if issue.rule == "R12")
    assert issue.details.get("suggested_evidence") is None
    assert issue.details["root_cause"] == "naming_mismatch"


# ---------------------------------------------------------------------------
# R13 重复边（S15.5 新增，warning 级）
# ---------------------------------------------------------------------------


def test_r13_reports_duplicate_edge_without_dropping():
    """同一 (起点, 类型, 终点) 两条边：报 warning，但两条都留（合并由人工决定）。"""

    relations = [
        relation("P001_R001", "P001_PAPER", "P001_M001", "USES"),
        relation("P001_R002", "P001_PAPER", "P001_M001", "USES"),
    ]
    doc = make_doc(base_entities(), relations)
    report = validate_doc(doc, ctx())

    duplicates = [issue for issue in report.issues if issue.rule == "R13"]
    assert len(duplicates) == 1
    assert duplicates[0].level == "warning"
    assert duplicates[0].details["relation_ids"] == ["P001_R001", "P001_R002"]
    assert len(report.patched_doc["relations"]) == 2


def test_r13_ignores_distinct_edges():
    """端点或类型不同就不是重复，不能误报。"""

    relations = [
        relation("P001_R001", "P001_PAPER", "P001_M001", "USES"),
        relation("P001_R002", "P001_PAPER", "P001_M001", "PROPOSES"),
        relation("P001_R003", "P001_M001", "P001_T001", "USES"),
    ]
    report = validate_doc(make_doc(base_entities(), relations), ctx())
    assert [issue for issue in report.issues if issue.rule == "R13"] == []


def test_r13_three_way_duplicate_reported_once():
    """三条同向边只报一条 R13，不按对数拆成三条。"""

    relations = [
        relation("P001_R001", "P001_PAPER", "P001_M001", "USES"),
        relation("P001_R002", "P001_PAPER", "P001_M001", "USES"),
        relation("P001_R003", "P001_PAPER", "P001_M001", "USES"),
    ]
    report = validate_doc(make_doc(base_entities(), relations), ctx())
    duplicates = [issue for issue in report.issues if issue.rule == "R13"]
    assert len(duplicates) == 1
    assert len(duplicates[0].details["relation_ids"]) == 3


@pytest.mark.skipif(not BASELINE.is_file(), reason="人工基线不在本机")
def test_p001_baseline_duplicate_is_known_defect():
    """基线里 R013/R014 同为 Paper--USES-->BM25。这是已知瑕疵，不是校验器误伤。"""

    with BASELINE.open(encoding="utf-8") as handle:
        doc = json.load(handle)
    report = validate_doc(doc, None)
    duplicates = [issue for issue in report.issues if issue.rule == "R13"]
    assert len(duplicates) == 1
    assert duplicates[0].details["target_id"] == "P001_M005"
    assert set(duplicates[0].details["relation_ids"]) == {"P001_R013", "P001_R014"}
    # warning 不影响 0 error 判据
    assert report.errors == []


@pytest.mark.parametrize("profile", [PROFILE_MANUAL, PROFILE_AUTO])
@pytest.mark.parametrize("kind,flag,levels", [
    ("Task", False, [LEVEL_ERROR]), ("Paper", True, []), ("Paper", False, [LEVEL_WARNING]),
])
def test_r14_isolated(profile, kind, flag, levels):
    item = base_entities()[2 if kind == "Task" else 0]
    if flag:
        item["unmatched_reference"] = True
    report = validate_doc(make_doc([item], []), ctx(profile))
    assert [issue.level for issue in report.issues if issue.rule == "R14"] == levels
