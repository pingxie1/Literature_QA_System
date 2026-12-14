"""校验与批处理报告。不承载文献事实，也不能用来改写复核状态。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ValidationResult(BaseModel):
    """单次校验结论。``details`` 只放机器可读的附加信息。"""

    ok: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    details: dict = Field(default_factory=dict)


class CorpusReport(BaseModel):
    """语料校验汇总。``admissible`` 只统计 review_status 为 PASS 的文献。"""

    total: int
    admissible: int
    blocked: int
    results: list[ValidationResult] = Field(default_factory=list)


class GraphBuildReport(BaseModel):
    """图谱导入报告。重复执行不得把已有证据覆盖成另一条证据。"""

    entities_created: int = 0
    entities_unchanged: int = 0
    relations_created: int = 0
    relations_unchanged: int = 0
    relations_rejected: int = 0
    errors: list[str] = Field(default_factory=list)
