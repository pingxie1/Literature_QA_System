"""答案对象。引用必须由程序按真实证据映射，不能直接采用模型编造的编号。"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from src.schemas.runtime import RuntimeStatus


class AnswerStatus(str):
    ANSWERED = "answered"
    INSUFFICIENT = "insufficient_evidence"
    ERROR = "error"


class AnswerResult(BaseModel):
    question: str
    answer: str
    citations: list[dict] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    retrieval_results: list[dict] = Field(default_factory=list)
    status: str
    mode: str = "hybrid"
    notice: str | None = None
    #: 本次执行的检索通道 / 模型状态 / 缓存命中 / 降级标记。
    #: 新增字段，默认 ``None``：老调用方与旧序列化产物仍可解析。
    runtime: RuntimeStatus | None = None

    @field_validator("status")
    @classmethod
    def _known_status(cls, value: str) -> str:
        allowed = {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT, AnswerStatus.ERROR}
        if value not in allowed:
            raise ValueError(f"未知答案状态: {value}")
        return value

    @field_validator("mode")
    @classmethod
    def _known_mode(cls, value: str) -> str:
        if value not in {"vector", "hybrid", "hybrid_kg"}:
            raise ValueError(f"未知检索模式: {value}")
        return value
