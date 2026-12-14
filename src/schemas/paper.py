"""文献对象。

``review_status`` 与语料复核流程的判定对齐，见质量复核说明：

- ``unreviewed``：尚未进入统一验收
- ``FAIL``：自动检查失败，或仍有未解决的 A 级项
- ``PASS_WITH_REVIEW``：自动检查未失败，但仍有待处理的 B 级项或 NOT RUN
- ``PASS``：A 级为 0 且没有待处理的 B 级项

正式切块、向量化和图谱导入的门禁以复核结论为准：
``PASS`` 与 ``PASS_WITH_REVIEW`` 都可进入正式流程，``FAIL`` / ``unreviewed`` 拒绝。
本模型没有任何方法会改写复核状态。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class ReviewStatus(str, Enum):
    UNREVIEWED = "unreviewed"
    FAIL = "FAIL"
    PASS_WITH_REVIEW = "PASS_WITH_REVIEW"
    PASS = "PASS"


REVIEW_STATUSES = tuple(status.value for status in ReviewStatus)
# 门禁以复核结论为准：PASS 与 PASS_WITH_REVIEW 都允许进入正式流程。
FORMAL_REVIEW_STATUSES = (ReviewStatus.PASS, ReviewStatus.PASS_WITH_REVIEW)
FORMAL_REVIEW_STATUS = ReviewStatus.PASS_WITH_REVIEW  # 兼容旧引用；新代码用 FORMAL_REVIEW_STATUSES


class Paper(BaseModel):
    """一篇文献的交换对象。正文不放在这里，由 ``source_file`` 指向。"""

    paper_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    abstract: str | None = None
    source_file: str
    review_status: ReviewStatus
    dataset: str = "formal"

    @field_validator("paper_id", "title", "source_file")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("字段不能为空")
        return text

    @field_validator("dataset")
    @classmethod
    def _dataset_scope(cls, value: str) -> str:
        if value not in {"formal", "mock"}:
            raise ValueError("dataset 只能是 formal 或 mock")
        return value

    @field_validator("year")
    @classmethod
    def _year_range(cls, value: int | None) -> int | None:
        if value is None:
            return None
        if value < 1900 or value > 2100:
            raise ValueError("year 超出可接受范围")
        return value

    def formally_admissible(self) -> bool:
        """正式处理门禁：formal 数据集 + PASS/PASS_WITH_REVIEW 复核结论。"""

        return self.dataset == "formal" and self.review_status in FORMAL_REVIEW_STATUSES
