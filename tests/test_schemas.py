"""数据结构约束。"""

import pytest
from pydantic import ValidationError

from src.schemas.entity import Entity
from src.schemas.paper import Paper, ReviewStatus
from src.schemas.relation import Relation, RelationType


def test_paper_pass_mock_is_not_formal():
    paper = Paper(
        paper_id="M001",
        title="模拟",
        authors=["甲"],
        year=2020,
        abstract="摘要",
        source_file="data/raw/M001_clean.md",
        review_status="PASS",
        dataset="mock",
    )
    assert paper.review_status is ReviewStatus.PASS
    assert paper.formally_admissible() is False


def test_formal_reviewed_statuses_are_admissible():
    for status in (ReviewStatus.PASS, ReviewStatus.PASS_WITH_REVIEW):
        paper = Paper(
            paper_id="P100",
            title="已确认",
            authors=["甲"],
            year=2024,
            abstract="摘要",
            source_file="data/raw/P100.md",
            review_status=status,
            dataset="formal",
        )
        assert paper.formally_admissible() is True
    for status in (ReviewStatus.FAIL, ReviewStatus.UNREVIEWED):
        blocked = Paper(
            paper_id="P101",
            title="未通过",
            authors=["甲"],
            year=2024,
            abstract="摘要",
            source_file="data/raw/P101.md",
            review_status=status,
            dataset="formal",
        )
        assert blocked.formally_admissible() is False


def test_relation_requires_evidence():
    with pytest.raises(ValidationError):
        Relation(
            relation_id="r",
            source_id="a",
            target_id="b",
            relation_type=RelationType.CITES,
            evidence="  ",
            paper_id="M001",
        )


def test_entity_keeps_distinct_ids():
    left = Entity(entity_id="method:a", entity_type="Method", canonical_name="HippoRAG", aliases=[])
    right = Entity(entity_id="method:b", entity_type="Method", canonical_name="HippoRAG v2", aliases=["HippoRAG"])
    assert left.entity_id != right.entity_id
    assert left.canonical_name != right.canonical_name
