"""语料加载与门禁：以复核完成的正式数据为准。"""

from src.corpus.loader import load_corpus, load_paper, paper_from_extraction
from src.corpus.metadata import extract_metadata
from src.corpus.validator import validate_corpus, validate_paper
from src.paths import PAPERS_META_DIR, PROJECT_ROOT
from src.schemas.paper import Paper
from src.schemas.paper import ReviewStatus


def test_formal_corpus_loads_and_is_admissible():
    papers = load_corpus(PAPERS_META_DIR)
    assert len(papers) == 20
    assert {paper.paper_id for paper in papers} == {f"P{i:03d}" for i in range(1, 21)}
    assert papers[-1].review_status is ReviewStatus.PASS_WITH_REVIEW
    assert all(paper.dataset == "formal" for paper in papers)
    report = validate_corpus(papers)
    assert report.admissible == 20
    assert report.blocked == 0


def test_formal_directory_is_allowed_after_review():
    papers = load_corpus(PAPERS_META_DIR)
    report = validate_corpus(papers)
    assert report.admissible == len(papers)


def test_pass_with_review_is_admissible_now():
    paper = load_paper(PAPERS_META_DIR / "P001.json")
    assert paper.review_status is ReviewStatus.PASS_WITH_REVIEW
    result = validate_paper(paper)
    assert result.ok is True
    assert result.details["formally_admissible"] is True
    metadata = extract_metadata(paper)
    assert metadata["review_status"] == "PASS_WITH_REVIEW"


def test_fail_and_unreviewed_are_still_refused():
    base = load_paper(PAPERS_META_DIR / "P001.json").model_dump()
    for status in ("FAIL", "unreviewed"):
        paper = Paper.model_validate({**base, "review_status": status})
        assert validate_paper(paper).ok is False
        assert paper.formally_admissible() is False


def test_extraction_adapter_does_not_self_approve():
    payload = {
        "schema_version": "1.1.0",
        "paper": {
            "paper_id": "P001",
            "title": {"value": "Dense Passage Retrieval"},
            "authors": [{"order": 1, "name": "Karpukhin"}],
            "year": {"value": 2020},
            "abstract": {"value": "检索摘要"},
        },
        "quality_report": {"fields_complete": 14, "self_check": "看起来完整"},
    }
    paper = paper_from_extraction(payload, source_file=str(PROJECT_ROOT / "data" / "extraction" / "P001.json"))
    assert paper.review_status is ReviewStatus.UNREVIEWED
    assert paper.authors == ["Karpukhin"]
    assert paper.year == 2020
    assert paper.formally_admissible() is False
