"""文献是否满足正式处理条件。只检查，不修改对象。"""

from __future__ import annotations

from src.schemas.paper import FORMAL_REVIEW_STATUS, FORMAL_REVIEW_STATUSES, Paper, ReviewStatus
from src.schemas.validation import CorpusReport, ValidationResult


def validate_paper(paper: Paper) -> ValidationResult:
    """检查字段与复核状态。``PASS`` / ``PASS_WITH_REVIEW`` 允许进入正式流程。"""

    errors: list[str] = []
    warnings: list[str] = []
    if not paper.paper_id:
        errors.append("缺少 paper_id")
    if not paper.title:
        errors.append("缺少 title")
    if not paper.authors:
        warnings.append("作者列表为空")
    if paper.year is None:
        warnings.append("年份为空")
    if not paper.abstract:
        warnings.append("摘要为空")

    if paper.review_status is ReviewStatus.FAIL:
        errors.append("review_status=FAIL，禁止进入切块、向量化和图谱导入")
    elif paper.review_status is ReviewStatus.UNREVIEWED:
        errors.append("review_status=unreviewed，尚未复核")
    elif paper.review_status not in FORMAL_REVIEW_STATUSES:
        errors.append(f"无法识别的复核状态: {paper.review_status}")

    if paper.dataset == "mock":
        warnings.append("这是 Mock 文献，不能写入正式数据目录")

    return ValidationResult(
        ok=not errors and paper.review_status in FORMAL_REVIEW_STATUSES,
        errors=errors,
        warnings=warnings,
        details={
            "paper_id": paper.paper_id,
            "review_status": paper.review_status.value,
            "formally_admissible": paper.formally_admissible(),
        },
    )


def validate_corpus(papers: list[Paper]) -> CorpusReport:
    """汇总语料。不把任何文献标记为已审核。"""

    results = [validate_paper(paper) for paper in papers]
    admissible = sum(1 for paper in papers if paper.formally_admissible())
    return CorpusReport(
        total=len(papers),
        admissible=admissible,
        blocked=len(papers) - admissible,
        results=results,
    )
