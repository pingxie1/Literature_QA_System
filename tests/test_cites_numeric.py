"""数字引用与参考文献标题格式（S17.5）。

19 篇里有 7 篇（P002/P004/P008/P011/P012/P017/P018）用 ``[31]`` 这类数字引用，
不处理就有 32% 的论文一条 CITES 都建不出来。另外参考文献有**三种**书写顺序，
只按「年份之后取标题」会让其中 5 篇把出版方当成论文标题。

| 形态 | 不处理会怎样 |
| --- | --- |
| `[31]` / `$[31]$` / `$^{[99]}$` | 6 篇 CITES 全空 |
| `[31, 32]` / `[31-33]` | 漏条目 |
| 编号与 References 顺序不一致 | 静默指向别的论文 |
| 同一编号出现两次 | 必须整体弃用，不能二选一 |
| `Authors. 2020. Title.` | P001 型，年份在前 |
| `[31] Authors. Title. In Venue, 2019.` | P002/P008 型，年份在后 |
| `[1] AI@Meta. Title. 2024. URL …` | P004/P017 型 |
| `Quoc V. Le` 这类名缩写 | 作者串被提前切断（P001 实测 1/48） |
"""

from __future__ import annotations

import pytest

from src.chunking.store import load_artifacts
from src.extraction.cites_channel import build_cites, scan_numeric_citations
from src.extraction.references_parser import parse_reference
from src.paths import PROJECT_ROOT

EXTRACTION_DIR = PROJECT_ROOT.parent / "语料清理与复核系统" / "02_语料库" / "正式语料" / "json结构化论文信息"


class _Chunk:
    """最小块替身：C 通道只读 content / block_type / metadata / section。"""

    def __init__(self, content, block_type="paragraph", zone="body", section="2 Method"):
        self.content = content
        self.block_type = block_type
        self.metadata = {"zone": zone}
        self.section = section


def _chunks(references: list[str], body: list[str]):
    chunks = [
        _Chunk(text, "reference_entry", "references", "References") for text in references
    ]
    chunks.extend(_Chunk(text) for text in body)
    return chunks


# ---------------------------------------------------------------------------
# 扫描
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("as [31] shows", [31]),
        ("as $[31]$ shows", [31]),
        ("as $^{[99]}$ shows", [99]),
        ("[31, 32]", [31, 32]),
        ("[31-33]", [31, 32, 33]),
        ("[31–33]", [31, 32, 33]),
        ("[text](http://x)", []),
        ("no citation here", []),
    ],
)
def test_numeric_scan_forms(text, expected):
    assert [item.number for item in scan_numeric_citations(text)] == expected


def test_numeric_surface_is_the_original_marker():
    """证据要落原文片段，不是归一化后的数字。"""

    assert scan_numeric_citations("see $[31]$")[0].surface == "$[31]$"


# ---------------------------------------------------------------------------
# 建边
# ---------------------------------------------------------------------------


def test_number_points_to_reference_entry():
    chunks = _chunks(
        ["[1] A. One. First title here. 2020.", "[2] B. Two. Second title here. 2021."],
        ["We build on [2] for retrieval."],
    )
    result = build_cites("P999", chunks)

    assert [r["target_entity_id"] for r in result.relations] == ["P999_CITED002"]
    assert result.relations[0]["evidence"][0]["evidence_text"] == "[2]"
    assert result.coverage["numeric_marks"] == 1


def test_comma_list_and_range_create_one_edge_per_entry():
    chunks = _chunks(
        [f"[{i}] A. One. Title number {i} here. 2020." for i in (1, 2, 3)],
        ["Prior work [1, 2] and [3]."],
    )
    result = build_cites("P999", chunks)
    assert sorted(r["target_entity_id"] for r in result.relations) == [
        "P999_CITED001",
        "P999_CITED002",
        "P999_CITED003",
    ]


def test_number_map_follows_the_number_not_the_position():
    """条目顺序被打乱时，``[1]`` 要指向标着 ``[1]`` 的那条，而不是第一个块。"""

    chunks = _chunks(
        ["[3] C. Three. Third title here. 2020.",
         "[1] A. One. First title here. 2020.",
         "[2] B. Two. Second title here. 2020."],
        ["We cite [1]."],
    )
    result = build_cites("P999", chunks)

    relation = result.relations[0]
    assert relation["target_entity_id"] == "P999_CITED002"
    entity = [
        item for item in result.entities if item["entity_id"] == "P999_CITED002"
    ][0]
    assert "First title" in entity["canonical_name"]


def test_unknown_number_is_reviewed_not_silently_dropped():
    chunks = _chunks(
        ["[1] A. One. First title here. 2020."],
        ["We cite [9] which is out of range."],
    )
    result = build_cites("P999", chunks)

    assert result.relations == []
    assert result.coverage["not_processed"] == 1
    assert any("[9]" in item["description"] for item in result.reviews)


def test_duplicate_number_disables_the_whole_mapping():
    """同一编号两条 → 一个都不能指，整体弃用并留一条汇总 review。"""

    chunks = _chunks(
        ["[1] A. One. First title here. 2020.",
         "[1] B. Two. Second title here. 2021."],
        ["We cite [1]."],
    )
    result = build_cites("P999", chunks)

    assert result.relations == []
    assert result.coverage["number_problems"]
    # 两条参考文献各自还有「未被引用」的 review；数字引用只发一条汇总
    summaries = [
        item for item in result.reviews if "编号无法建立映射" in item["description"]
    ]
    assert len(summaries) == 1


def test_name_and_number_hitting_same_entry_builds_one_edge():
    chunks = _chunks(
        ["[1] A. One. First title here. 2020."],
        ["One (2020) wrote [1] about it."],
    )
    result = build_cites("P999", chunks)
    assert len(result.relations) == 1


# ---------------------------------------------------------------------------
# 标题格式（三种书写顺序）
# ---------------------------------------------------------------------------


def test_title_when_year_comes_first():
    identity = parse_reference(
        "Akari Asai, X. Y. 2020. Learning to retrieve reasoning paths. In ICLR."
    )
    assert identity.title == "Learning to retrieve reasoning paths"


def test_title_when_year_comes_last():
    identity = parse_reference(
        "[31] Kenton Lee, and Kristina Toutanova. Latent retrieval for open domain "
        "question answering. In Proceedings of ACL, pages 1-2, July 2019."
    )
    assert identity.title == "Latent retrieval for open domain question answering"


def test_title_when_year_is_in_the_middle():
    identity = parse_reference(
        "[1] AI@Meta. Llama 3 model card. 2024. URL https://example.org/x.md."
    )
    assert identity.title == "Llama 3 model card"


def test_pure_publication_string_is_not_a_title():
    """``ISSN 0305-1048`` / ``arXiv preprint arXiv:…`` 不是标题，宁可退回 ``姓 年``。"""

    assert parse_reference("[5] Some Author. 2020. ISSN 0305-1048, 1362-4962.").title is None
    assert parse_reference("[6] Some Author. 2020. arXiv preprint arXiv:2310.06825.").title is None


def test_middle_initial_does_not_cut_the_author_run():
    """``Quoc V. Le`` 的 ``V.`` 曾把作者串切断，导致标题从半个作者列表开始。"""

    identity = parse_reference(
        "Tom Kwiatkowski, Jennimaria Palomaki, Michael Collins, Quoc V. Le, and "
        "Slav Petrov. 2019. Natural questions: a benchmark for question answering "
        "research. In TACL."
    )
    assert identity.title == "Natural questions: a benchmark for question answering research"


def test_author_residue_is_skipped_not_used_as_title():
    identity = parse_reference(
        "[1] M. Bevilacqua, G. Ottaviano, S. Riedel, and F. Petroni. Autoregressive "
        "search engines: Generating substrings as document identifiers. In NeurIPS, 2022."
    )
    assert identity.title.startswith("Autoregressive search engines")


# ---------------------------------------------------------------------------
# 阶段 C1 解析修复：arXiv/页码/URL 年份与多作者/机构/缩写作姓氏
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "surname", "year", "number"),
    [
        (
            "[7] Christopher Clark and Matt Gardner. Simple and Effective "
            "Multi-Paragraph Reading Comprehension. arXiv:1710.10723 [cs], October "
            "2017. URL http://arxiv.org/abs/1710.10723. arXiv:1710.10723.",
            "Clark",
            2017,
            7,
        ),
        (
            "[25] Armand Joulin and Tomas Mikolov. Inferring algorithmic patterns "
            "with stack-augmented recurrent nets. In Proceedings of the 28th "
            "International Conference on Neural Information Processing Systems - "
            "Volume 1, NIPS'15, page 190–198, Cambridge, MA, USA, 2015. MIT Press. "
            "URL https://papers.nips.cc/paper/5857-inferring-algorithmic-patterns",
            "Joulin",
            2015,
            25,
        ),
        (
            "[1] Jacob Devlin, Ming-Wei Chang, Kenton Lee, and Kristina Toutanova. "
            "BERT: Pre-training of deep bidirectional transformers. "
            "arXiv:1909.05858. 2019.",
            "Devlin",
            2019,
            1,
        ),
    ],
)
def test_arxiv_and_page_range_are_not_publication_years(text, surname, year, number):
    identity = parse_reference(text)
    assert identity is not None
    assert identity.surname == surname
    assert identity.year == year
    assert identity.number == number


def test_arxiv_only_reference_is_not_parsed_as_1909_year():
    """只有 arXiv 标识、没有出版年份时不能把 ``1909`` 当出版年硬解析。"""

    assert parse_reference("Some Author. Title. arXiv:1909.05858.") is None


@pytest.mark.parametrize(
    ("text", "year"),
    [
        (
            "[1] Jane Doe. A retrieval benchmark for question answering. "
            "In Proceedings of ACL, pages 2094–2112, 2018.",
            2018,
        ),
        (
            "[2] Jane Doe. A retrieval benchmark for question answering. "
            "To appear in Venue, 2019, pp. 1909-1910.",
            2019,
        ),
        (
            "[3] Jane Doe. A retrieval benchmark for question answering. "
            "URL https://example.org/2022/report. 2020.",
            2020,
        ),
    ],
)
def test_year_skips_page_ranges_and_urls(text, year):
    identity = parse_reference(text)
    assert identity is not None
    assert identity.year == year
    assert identity.surname == "Doe"


@pytest.mark.parametrize(
    ("text", "surname", "year"),
    [
        ("LangChain (2024). LangChain framework documentation.", "LangChain", 2024),
        ("OpenAI. 2023. GPT-4 technical report. arXiv:2303.08774.", "OpenAI", 2023),
        (
            "[2] Van der Maaten, L. and Hinton, G. 2008. Visualizing data using "
            "t-SNE. Journal of Machine Learning Research.",
            "Van der Maaten",
            2008,
        ),
        (
            "[3] W.-t. Yih, M. Richardson, and C. Meek. 2016. Learning to represent "
            "knowledge graphs.",
            "Yih",
            2016,
        ),
        (
            "[4] P.-S. Huang, X. He, J. Gao, and L. Deng. 2013. Learning deep "
            "structured semantic models for web search.",
            "Huang",
            2013,
        ),
        (
            "[5] Quoc V. Le and Tomas Mikolov. 2014. Distributed representations "
            "of sentences and documents.",
            "Le",
            2014,
        ),
    ],
)
def test_organization_particles_and_initials_as_surname(text, surname, year):
    identity = parse_reference(text)
    assert identity is not None
    assert identity.surname == surname
    assert identity.year == year


def test_continuation_title_block_does_not_override_reverse_order_author():
    """前一条标题续块 + 反向作者年份（P016#62）：仍取 Yih 2016，不把 GPT-3 当作者。"""

    identity = parse_reference(
        "Analysis of GPT-3 and GPT-3.5 Series Models. arXiv:2303.10420. "
        "Yih, W.-t., Richardson, M., Meek, C.; et al. 2016. The Value of Semantic "
        "Parse Labeling for Knowledge Base Question Answering."
    )
    assert identity is not None
    assert identity.surname == "Yih"
    assert identity.year == 2016
    assert identity.title == "The Value of Semantic Parse Labeling for Knowledge Base Question Answering"


def test_chunk_with_two_author_year_and_particle_surname_matches_reference():
    """多词姓氏/机构作者在 C 通道按同一身份键匹配，不硬补缺失条目。"""

    chunks = _chunks(
        [
            "[1] Van der Maaten, L. and Hinton, G. 2008. Visualizing data using "
            "t-SNE. Journal of Machine Learning Research.",
        ],
        [
            "We follow Van der Maaten and Hinton (2008) for the projection.",
            "Another unsupported claim cites Nobody et al. (2021).",
        ],
    )
    result = build_cites("P999", chunks)
    assert [r["target_entity_id"] for r in result.relations] == ["P999_CITED001"]
    assert any("nobody" in item["description"].casefold() or "Nobody" in item["description"] for item in result.reviews)


# ---------------------------------------------------------------------------
# 真实数据
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def p002_chunks():
    if not (EXTRACTION_DIR / "P002_RAG.json").is_file():
        pytest.skip("抽取产物不在本机")
    chunks, _, _ = load_artifacts()
    return [chunk for chunk in chunks if chunk.paper_id == "P002"]


def test_p002_numeric_citations_are_built(p002_chunks):
    result = build_cites("P002", p002_chunks)
    # 解析修复前 [7]/[25] 两条参考文献无法解析（arXiv/页码逗号干扰），基线 66；
    # 修复后 68 条全部匹配，覆盖数字引用 [7] 与 [25]。
    assert len(result.relations) == 68
    assert result.coverage["numeric_entries"] == 68
    assert result.coverage["matched"] == 68


def test_p002_recovered_numbered_entries_match_body_marks(p002_chunks):
    """旧 shadow 报告 [7]/[25]「参考文献中没有该编号的条目」，修复后应可定位。"""

    result = build_cites("P002", p002_chunks)
    relations = {(r["target_entity_id"]): r for r in result.relations}
    assert "P002_CITED007" in relations
    assert "P002_CITED025" in relations
    assert "$[5, 7, 31, 26]$" in relations["P002_CITED007"]["evidence"][0]["evidence_text"]
    assert relations["P002_CITED025"]["evidence"][0]["evidence_text"] == "$[25]$"


def test_p002_number_31_is_the_lee_paper(p002_chunks):
    """正文 ``Following Lee et al. $[31]$`` 必须指向 Lee 的潜在检索论文。"""

    result = build_cites("P002", p002_chunks)
    entity = [
        item for item in result.entities if item["entity_id"] == "P002_CITED031"
    ][0]
    assert "Latent retrieval" in entity["canonical_name"]


def test_override_requires_body_and_handles_unmatched():
    chunks = _chunks(["[1] A. One. First title here. 2020."], ["Overridden here [1]."])
    override = {"1": {"decision": "CONFIRMED", "surface": "Overridden here"}}
    assert build_cites("P999", chunks, corrections=override).relations[0]["evidence"][0][
        "evidence_text"] == "Overridden here"
    override["1"]["surface"] = "First title here"
    with pytest.raises(ValueError, match="正文"):
        build_cites("P999", chunks, corrections=override)
    result = build_cites("P999", chunks, corrections={"1": {"decision": "NOT_CITED"}})
    assert result.entities[0]["unmatched_reference"] and not result.relations and not result.reviews
    assert not build_cites("P999", chunks, corrections={"1": {"decision": "REJECTED"}}).entities
