"""闸门：标识符内的数字不应再被拆成裸数字。"""

from src.generation.citation_validator import _atoms, _grounded_sentences, validate_citations
from src.generation.answer_parser import parse_answer
from src.schemas.answer import AnswerStatus
from src.schemas.retrieval import RetrievalResult
import json


def test_atoms_does_not_split_b1_rl_and_nway():
    text = "评价指标包括 Exact Match、B-1 和 R-L；Label Accuracy（3-way classification）。"
    atoms = _atoms(text)
    surfaces = [s for s, _ in atoms]
    assert "B-1" in surfaces or "b-1" in {s.casefold() for s in surfaces}
    assert "R-L" in surfaces or "r-l" in {s.casefold() for s in surfaces}
    assert "1" not in surfaces
    assert "3" not in surfaces


def test_atoms_still_extracts_real_percentages():
    atoms = _atoms("在 NQ 上达到 11.8% 的准确率。")
    assert ("11.8%", True) in atoms


def test_f93ae_bare_digits_no_longer_unsupported_when_3way_grounded():
    """引用块含 3-way 时，不应再因裸数字 3 / 1 删句；指标名仍按所引块校验。"""
    answer = (
        "在开放域问答任务上，评价指标包括 Exact Match、B-1 和 R-L；"
        "在 FEVER 事实核查任务上，评价指标为 Label Accuracy（3-way classification）。"
    )
    # 仅覆盖 3-way / Label Accuracy，不含 Exact Match / B-1 / R-L
    evidence = (
        "For 3-way classification, RAG scores are within 4.3% of state-of-the-art. "
        "In both cases we report label accuracy."
    )
    kept, _kept_sents, unsupported = _grounded_sentences(answer, evidence)
    assert "1" not in unsupported
    assert "3" not in unsupported
    # 指标名仍应未落地
    assert any(x.casefold() in {"exact match", "b-1", "r-l"} for x in unsupported)
    assert "3-way" in kept or "Label Accuracy" in kept or kept == ""


def test_904bb1_style_11_8_still_dropped_without_evidence():
    evidence = RetrievalResult(
        result_id="bm25:P002:c0057",
        source_type="bm25",
        content="RAG 的检索器使用 DPR 的检索器进行初始化。",
        score=1.0,
        paper_id="P002",
        chunk_id="P002:c0057",
        evidence="RAG 的检索器使用 DPR 的检索器进行初始化。",
        metadata={},
    )
    draft = parse_answer(
        json.dumps(
            {
                "answer": "RAG 相比 DPR QA 系统表现更优。即使正确答案不在检索文档中，在 NQ 上达到 11.8% 的准确率。",
                "evidence_ids": ["bm25:P002:c0057"],
                "status": "answered",
            },
            ensure_ascii=False,
        ),
        question="问",
        mode="hybrid",
    )
    grounded = validate_citations(draft, [evidence]).details["answer"]
    assert "11.8%" not in grounded["answer"]
