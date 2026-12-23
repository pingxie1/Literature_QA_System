"""C CITES 通道：括号扫描、身份匹配、覆盖率分档（FINAL §6.2）。

规则全是被实测数据逼出来的，测试逐条锁死：

| 形态 | 不处理会怎样 |
| --- | --- |
| `(A, 2019; B, 2020)` | 只建 1 条边 |
| `(Ferrucci (2012); …)` 嵌套 | 整对括号当一条 |
| `Ferrucci (2012)` narrative | 抓不到姓氏（漏 7/48） |
| `Wang et al., 2019, 2018` | 漏 1 条条目 |
| `Yang et al., 2019a,b` | 漏 1 条后缀 |
| `(e.g., Shrivastava and Li (2014); …)` | `e.g.,` 后有空格，取不到姓氏（漏 1/48） |
| 参考条目两作者无逗号 | 姓取到标题词（11/48 条） |
| 标题以 `?` 结尾 | 连着出版信息一起吞（1/48） |
| `R$^{3}$` | 与基线 canonical_name 不一致（1/48） |
"""

from __future__ import annotations

import copy
import json

import pytest

from src.chunking.store import load_artifacts
from src.extraction.cites_channel import (
    build_cites,
    collect_citation_keys,
    parse_citation_parts,
    scan_citations,
)
from src.extraction.references_parser import parse_reference
from src.extraction.validators import PROFILE_AUTO, build_context, validate_doc
from src.paths import PROJECT_ROOT
from src.text_utils import normalize_for_match

BASELINE = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "知识图谱" / "P001_graph.json"


class _Chunk:
    """最小的块替身：C 通道只读 content / block_type / metadata / section。"""

    def __init__(self, content, block_type="paragraph", zone="body", section="1 Introduction"):
        self.content = content
        self.block_type = block_type
        self.metadata = {"zone": zone}
        self.section = section


def _keys(text: str) -> set[tuple[str, int, str | None]]:
    return {key.key for key in collect_citation_keys(text)}


# ---------------------------------------------------------------------------
# 扫描
# ---------------------------------------------------------------------------


def test_single_citation():
    assert _keys("as in (Lee et al., 2019) we show") == {("lee", 2019, None)}


def test_multi_citation_split_by_semicolon():
    keys = _keys("(Lee et al., 2019; Kwiatkowski et al., 2019)")
    assert keys == {("lee", 2019, None), ("kwiatkowski", 2019, None)}


def test_nested_parenthesis_is_one_span():
    spans = scan_citations("(Ferrucci (2012); Moldovan et al. (2003), inter alia)")
    assert len(spans) == 1
    keys = parse_citation_parts(spans[0])
    assert {k.key for k in keys} == {("ferrucci", 2012, None), ("moldovan", 2003, None)}


def test_narrative_citation_takes_surname_from_before():
    """``Ferrucci (2012)`` 的姓氏在括号外，证据要补全成 ``Ferrucci (2012)``。"""

    keys = collect_citation_keys("introduced by Ferrucci (2012).")
    assert [k.key for k in keys] == [("ferrucci", 2012, None)]
    assert keys[0].surface == "Ferrucci (2012)"


def test_narrative_with_et_al():
    keys = collect_citation_keys("following Das et al. (2019) we")
    assert [k.key for k in keys] == [("das", 2019, None)]


def test_narrative_keeps_multiword_particle_surname():
    """``Van der Maaten and Hinton (2008)`` 的姓氏要保留全部介词前缀。"""

    keys = collect_citation_keys("introduced by Van der Maaten and Hinton (2008).")
    assert [k.key for k in keys] == [("van der maaten", 2008, None)]
    assert keys[0].surface == "Van der Maaten and Hinton (2008)"
    assert _keys("(Van der Maaten and Hinton, 2008)") == {("van der maaten", 2008, None)}


def test_particle_suffix_does_not_leak_from_preceding_word():
    """``while Ram (2019)`` 不能被截成 ``le Ram``；词边界前的字母使前缀不成立。"""

    keys = collect_citation_keys("the method while Ram (2019) works")
    assert [k.key for k in keys] == [("ram", 2019, None)]
    assert keys[0].surface == "Ram (2019)"


def test_year_list_expands():
    """``Wang et al., 2019, 2018`` 对应两条参考条目。"""

    keys = _keys("(Wang et al., 2019, 2018)")
    assert keys == {("wang", 2019, None), ("wang", 2018, None)}


def test_suffix_list_expands():
    """``Yang et al., 2019a,b`` 是同年两篇。"""

    keys = _keys("(Yang et al., 2019a,b)")
    assert keys == {("yang", 2019, "a"), ("yang", 2019, "b")}


def test_eg_prefix_with_space():
    """``e.g.,`` 后面有空格；漏掉会让整条取不到姓氏。"""

    keys = _keys("(e.g., Shrivastava and Li (2014); Guo et al. (2016))")
    assert keys == {("shrivastava", 2014, None), ("guo", 2016, None)}


def test_span_without_year_is_ignored():
    assert _keys("(see TREC)") == set()


def test_unbalanced_parenthesis_does_not_crash():
    assert _keys("broken (Lee et al., 2019") == set()
    assert _keys("stray ) then (Lee et al., 2019)") == {("lee", 2019, None)}


# ---------------------------------------------------------------------------
# 参考条目解析
# ---------------------------------------------------------------------------


def test_reference_three_authors():
    identity = parse_reference(
        "Akari Asai, Kazuma Hashimoto, and Caiming Xiong. 2020. Learning to retrieve paths. In ICLR."
    )
    assert identity.surname == "Asai"
    assert identity.year == 2020
    assert identity.title == "Learning to retrieve paths"


def test_reference_two_authors_without_comma():
    """``Petr Baudiš and Jan Šedivý. 2015.`` —— 首个逗号在标题之后。"""

    identity = parse_reference(
        "Petr Baudiš and Jan Šedivý. 2015. Modeling of the question answering task. In CLEF."
    )
    assert identity.surname == "Baudiš"


def test_reference_single_author_without_comma():
    identity = parse_reference(
        "David A Ferrucci. 2012. Introduction to “This is Watson”. IBM Journal."
    )
    assert identity.surname == "Ferrucci"


def test_reference_skips_acronym_title():
    identity = parse_reference(
        "Jane Doe. 2019. AAAI. A reasonably long title about retrieval. In Proceedings."
    )
    assert identity.title == "A reasonably long title about retrieval"


def test_reference_question_mark_title_does_not_swallow_venue():
    identity = parse_reference(
        "Jane Doe. 2020. How much can you pack into parameters? ArXiv, abs/2002.05202."
    )
    assert identity.title == "How much can you pack into parameters?"


def test_reference_latex_superscript_is_cleaned():
    identity = parse_reference(
        "Jane Doe. 2018. R$^{3}$: Reinforced ranker-reader for open-domain QA. In AAAI."
    )
    assert identity.title.startswith("R3: Reinforced")


def test_reference_suffix_letter():
    identity = parse_reference("Wei Yang, Luchen Tan. 2019b. Data augmentation for BERT. In EMNLP.")
    assert identity.suffix == "b"
    assert identity.year_text == "2019b"


def test_reference_without_year_returns_none():
    assert parse_reference("Some Editorial Note. No year here.") is None


def test_reference_without_name_returns_none():
    assert parse_reference("2019. A title with no author at all.") is None


# ---------------------------------------------------------------------------
# 匹配与拒绝路径
# ---------------------------------------------------------------------------


def test_matched_and_not_cited_are_separated():
    chunks = [
        _Chunk("Petr Baudiš and Jan Šedivý. 2015. Modeling of the QA task.", "reference_entry", "references"),
        _Chunk("Jane Doe. 2020. A title that nobody cites in this text.", "reference_entry", "references"),
        _Chunk("as shown in (Baudiš and Šedivý, 2015) we", "paragraph"),
    ]
    result = build_cites("PX", chunks)
    assert len(result.relations) == 1
    assert result.coverage["matched"] == 1
    assert result.coverage["not_cited"] == 1
    assert any("未找到对应引用标记" in item["description"] for item in result.reviews)


def test_ambiguous_same_surname_year_without_suffix():
    """同姓同年、正文未带后缀 → 落 citation_matching，不猜。"""

    chunks = [
        _Chunk("Wei Yang. 2019a. First title about retrieval systems.", "reference_entry", "references"),
        _Chunk("Wei Yang. 2019b. Second title about retrieval systems.", "reference_entry", "references"),
        _Chunk("as in (Yang et al., 2019) we", "paragraph"),
    ]
    result = build_cites("PX", chunks)
    assert result.relations == []
    assert result.coverage["ambiguous"] == 1


def test_unparseable_reference_creates_no_entity():
    chunks = [_Chunk("Editorial note without any year at all.", "reference_entry", "references")]
    result = build_cites("PX", chunks)
    assert result.entities == []
    assert result.coverage["unparseable"] == 1


def test_cited_ids_follow_reference_order():
    """编号按 References 原始顺序，与是否被引用无关——便于人工回溯第 n 条。"""

    chunks = [
        _Chunk("Jane Doe. 2020. First entry title for testing order.", "reference_entry", "references"),
        _Chunk("John Roe. 2021. Second entry title for testing order.", "reference_entry", "references"),
        _Chunk("cite (Roe et al., 2021) only", "paragraph"),
    ]
    result = build_cites("PX", chunks)
    ids = [e["entity_id"] for e in result.entities]
    assert ids == ["PX_CITED001", "PX_CITED002"]
    assert result.relations[0]["target_entity_id"] == "PX_CITED002"


def test_cites_have_two_sided_evidence():
    """R7 依靠 section 含 References 判「参考条目段」，缺一侧会 warning。"""

    chunks = [
        _Chunk("Jane Doe. 2020. A title that the body will cite below.", "reference_entry", "references", "References"),
        _Chunk("as in (Doe et al., 2020) we", "paragraph", "body", "5 Method"),
    ]
    result = build_cites("PX", chunks)
    evidence = result.relations[0]["evidence"]
    assert len(evidence) == 2
    assert any("references" in (item["section"] or "").lower() for item in evidence)
    assert any(item["source_location"] == "正文引用标记" for item in evidence)


def test_pages_are_null():
    chunks = [
        _Chunk("Jane Doe. 2020. A title that the body will cite below.", "reference_entry", "references", "References"),
        _Chunk("as in (Doe et al., 2020) we", "paragraph", "body", "5 Method"),
    ]
    result = build_cites("PX", chunks)
    assert all(ev["page"] is None for ev in result.relations[0]["evidence"])
    assert all(ev["page"] is None for ent in result.entities for ev in ent["evidence"])


def test_build_does_not_mutate_chunks():
    chunks = [_Chunk("Jane Doe. 2020. Some title for the mutation check.", "reference_entry", "references")]
    snapshot = copy.deepcopy([(c.content, c.block_type, c.metadata) for c in chunks])
    build_cites("PX", chunks)
    assert [(c.content, c.block_type, c.metadata) for c in chunks] == snapshot


# ---------------------------------------------------------------------------
# P001 实测：与基线对齐
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def p001_cites():
    if not BASELINE.is_file():
        pytest.skip("人工基线不在本机")
    chunks, _parents, _report = load_artifacts()
    return build_cites("P001", [c for c in chunks if c.paper_id == "P001"])


def test_p001_cites_match_baseline_iou(p001_cites):
    """S17 判据：CITES 与基线 48 条 IoU ≥ 0.80（实测 1.00）。"""

    graph = json.loads(BASELINE.read_text(encoding="utf-8"))
    base = {
        normalize_for_match(e["canonical_name"])
        for e in graph["entities"]
        if e["entity_id"].startswith("P001_CITED")
    }
    mine = {normalize_for_match(e["canonical_name"]) for e in p001_cites.entities}
    iou = len(mine & base) / len(mine | base)
    assert iou >= 0.80, f"IoU={iou:.4f}"


def test_p001_all_references_matched(p001_cites):
    assert p001_cites.coverage["reference_entries"] == 48
    assert p001_cites.coverage["matched"] == 48
    assert p001_cites.coverage["unparseable"] == 0
    assert p001_cites.coverage["not_cited"] == 0
    assert len(p001_cites.relations) == 48


def test_p001_cites_pass_validator(p001_cites):
    """A+C 合并后送 auto 档：0 error / 0 warning。"""

    from src.extraction.seed_channel import build_for_paper

    extraction = json.loads(
        (PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息" / "P001_DPR.json").read_text(
            encoding="utf-8"
        )
    )
    seed = build_for_paper("P001", extraction)
    entities = seed.doc["entities"] + p001_cites.entities
    relations = seed.doc["relations"] + p001_cites.relations
    reviews = seed.doc["review_items"] + p001_cites.reviews
    doc = {
        "schema_version": "1.0",
        "paper_id": "P001",
        "paper_title": seed.doc["paper_title"],
        "generation": {"channel": ["A", "C"]},
        "entities": entities,
        "relations": relations,
        "review_items": reviews,
        "extraction_summary": {
            "entity_count": len(entities),
            "relation_count": len(relations),
            "review_item_count": len(reviews),
        },
    }
    report = validate_doc(doc, build_context("P001", PROFILE_AUTO), profile=PROFILE_AUTO)
    assert report.errors == [], report.summary()
    assert report.warnings == [], report.summary()
