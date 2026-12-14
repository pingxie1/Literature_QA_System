"""证据可引用性判定（FIX-3）。"""

from __future__ import annotations

from src.config.settings import load_config
from src.schemas.evidence import (
    REJECT_DENIED_FIELD,
    REJECT_NOTE_TEXT,
    REJECT_NOT_WHITELISTED,
    REJECT_TOO_SHORT,
    Evidence,
    EvidencePolicy,
    canonical_field,
    is_quotable,
    reject_reason,
)

REAL_QUOTE = "We propose Dense Passage Retrieval, a simple and effective architecture."


def test_body_field_accepted():
    assert is_quotable(REAL_QUOTE, "paper.method.proposed[0]") is True


def test_bibliographic_field_rejected_even_with_real_text():
    """书目字段下即使放着看起来真实的句子，也不得作证据。"""

    for field in ("paper.doi", "paper.venue", "paper.year", "paper.arxiv_id"):
        assert is_quotable(REAL_QUOTE, field) is False
        assert reject_reason(REAL_QUOTE, field) == REJECT_DENIED_FIELD


def test_uncitable_note_filtered():
    notes = [
        "文本中 'doi' 出现次数为 0",
        "未检索到本文自身的 DOI 字符串",
        "全文未出现该字段",
        "无",
    ]
    for note in notes:
        assert is_quotable(note, "paper.abstract") is False
    assert reject_reason("文本中 'doi' 出现次数为 0", "paper.abstract") == REJECT_NOTE_TEXT


def test_too_short_rejected():
    assert reject_reason("DPR", "paper.title") == REJECT_TOO_SHORT
    assert reject_reason("", "paper.title") == REJECT_TOO_SHORT


def test_canonical_field_strips_index_and_prefix():
    assert canonical_field("paper.method.proposed[2]") == "method.proposed"
    assert canonical_field("method.used_not_proposed[0]") == "method.used_not_proposed"
    assert canonical_field(None) == ""


def test_unknown_field_allowed_by_default_strict_mode_rejects():
    policy = EvidencePolicy()
    assert is_quotable(REAL_QUOTE, "paper.some_new_field", policy) is True
    strict = EvidencePolicy(strict_whitelist=True)
    assert reject_reason(REAL_QUOTE, "paper.some_new_field", strict) == REJECT_NOT_WHITELISTED


def test_policy_comes_from_config():
    policy = load_config().evidence_policy()
    assert "method.proposed" in {canonical_field(item) for item in policy.source_whitelist}
    assert "doi" in {canonical_field(item) for item in policy.denylist_fields}
    assert policy.strict_whitelist is False


def test_evidence_model_defaults_and_match():
    evidence = Evidence(evidence_text=REAL_QUOTE, source_field="paper.method.proposed[0]")
    assert evidence.page is None  # C8：无法确认必须为 null
    assert evidence.chunk_ids == []
    assert evidence.representation == "raw_md"
    haystack = "Intro.  We  propose Dense\nPassage Retrieval, a simple and effective architecture. More."
    assert evidence.matches(haystack) is True
