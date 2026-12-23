"""S18 shadow 对照：自动产物与人工基线的三条硬约束。

1. **人工产物一个字节都不能变**——生成过程只写 ``data/graph/v2/_shadow/``
2. ``PROPOSES`` 集合与基线一致（主贡献指向同一个方法）
3. ``CITES`` 与基线按标题内容的 IoU ≥ 0.8

另加两条合并层的回归：关系与 review 的 id 必须唯一（两个通道都从 001 起编号）。
"""

from __future__ import annotations

import hashlib
import json

import pytest

from src.chunking.store import load_artifacts
from src.extraction.cites_channel import build_cites
from src.extraction.merge import cites_iou, merge_channels
from src.extraction.seed_channel import build_for_paper
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.paths import GRAPH_DIR, PROJECT_ROOT
from src.text_utils import normalize_for_match

EXTRACTION_DIR = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息"
BASELINE = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "知识图谱" / "P001_graph.json"
SHADOW_DIR = GRAPH_DIR / "v2" / "_shadow"

needs_data = pytest.mark.skipif(
    not (EXTRACTION_DIR / "P001_DPR.json").is_file() or not BASELINE.is_file(),
    reason="抽取产物或人工基线不在本机",
)


def _sha256(path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _baseline() -> dict:
    return json.loads(BASELINE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def shadow_doc():
    if not (EXTRACTION_DIR / "P001_DPR.json").is_file():
        pytest.skip("抽取产物不在本机")
    chunks, _, _ = load_artifacts()
    extraction = json.loads(
        (EXTRACTION_DIR / "P001_DPR.json").read_text(encoding="utf-8")
    )
    seed = build_for_paper("P001", extraction)
    cites = build_cites("P001", [c for c in chunks if c.paper_id == "P001"])
    return merge_channels("P001", seed, cites)


# ---------------------------------------------------------------------------
# 三条硬约束
# ---------------------------------------------------------------------------


@needs_data
def test_generation_does_not_touch_the_manual_baseline(shadow_doc):
    """生成逻辑跑完，基线文件哈希不变。"""

    before = _sha256(BASELINE)
    # 再跑一遍生成（不落盘），证明它不写基线
    chunks, _, _ = load_artifacts()
    extraction = json.loads(
        (EXTRACTION_DIR / "P001_DPR.json").read_text(encoding="utf-8")
    )
    merge_channels(
        "P001",
        build_for_paper("P001", extraction),
        build_cites("P001", [c for c in chunks if c.paper_id == "P001"]),
    )
    assert _sha256(BASELINE) == before


@needs_data
def test_proposes_targets_match_the_baseline(shadow_doc):
    """主贡献指向同一个方法（按规范名比，不按 id）。"""

    def proposes_names(doc):
        names = {entity["entity_id"]: entity.get("canonical_name") for entity in doc["entities"]}
        return {
            normalize_for_match(str(names.get(relation.get("target_entity_id")) or ""))
            for relation in doc["relations"]
            if relation.get("relation_type") == "PROPOSES"
        }

    assert proposes_names(shadow_doc) == proposes_names(_baseline())


@needs_data
def test_cites_iou_with_baseline_is_at_least_08(shadow_doc):
    result = cites_iou(shadow_doc, _baseline())
    assert result is not None
    assert result["iou"] >= 0.8, result


# ---------------------------------------------------------------------------
# 合并层回归
# ---------------------------------------------------------------------------


@needs_data
def test_relation_ids_are_unique_after_merge(shadow_doc):
    ids = [relation["relation_id"] for relation in shadow_doc["relations"]]
    assert len(ids) == len(set(ids)), "A 与 C 都从 R001 起编号，合并必须重排"


@needs_data
def test_review_ids_are_unique_after_merge(shadow_doc):
    ids = [item["item_id"] for item in shadow_doc["review_items"]]
    assert len(ids) == len(set(ids))


@needs_data
def test_merged_document_passes_validators(shadow_doc):
    report = validate_doc(
        shadow_doc, build_context("P001", PROFILE_AUTO), profile=PROFILE_AUTO
    )
    assert report.errors == [], [issue.message for issue in report.errors]


@needs_data
def test_summary_counts_match_the_merged_content(shadow_doc):
    summary = shadow_doc["extraction_summary"]
    assert summary["entity_count"] == len(shadow_doc["entities"])
    assert summary["relation_count"] == len(shadow_doc["relations"])
    assert summary["review_item_count"] == len(shadow_doc["review_items"])


# ---------------------------------------------------------------------------
# 19 篇产物（已生成时才验）
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    len(list(SHADOW_DIR.glob("P0*_auto.json"))) < 19, reason="shadow 产物未生成"
)
def test_nineteen_shadow_graphs_exist_and_are_unique():
    from collections import Counter

    for path in sorted(SHADOW_DIR.glob("P0*_auto.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for key, label in (
            ("entities", "entity_id"),
            ("relations", "relation_id"),
            ("review_items", "item_id"),
        ):
            ids = [item.get(label) for item in doc.get(key) or []]
            duplicated = [value for value, count in Counter(ids).items() if count > 1]
            assert not duplicated, f"{path.name} 的 {label} 重复：{duplicated[:3]}"
