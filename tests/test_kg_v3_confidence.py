import pytest

from src.extraction.merge import confidence
from src.extraction.validators import ValidationReport, _r5_enums


@pytest.mark.parametrize("origin,expected", [
    ("seed_structured", ("high", "high", "high")),
    ("citation_matched", ("medium", "high", "high")),
    ("agent_judged", ("medium", "high", "high")),
    ("cooccurrence", ("low", "medium", "high")),
])
def test_grades(origin, expected):
    assert tuple(confidence(origin, level) for level in ("none", "agent", "human")) == expected


def test_provenance_enums():
    report = ValidationReport("P001", "auto")
    _r5_enums(report, [], [{"origin": "invented", "verified_by": "unknown"}])
    assert [e.rule for e in report.errors] == ["R5", "R5"]
