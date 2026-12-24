"""检索结果。图谱结果允许没有 chunk_id。"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator

from src.schemas.chunk import Chunk


class SourceType(str, Enum):
    VECTOR = "vector"
    BM25 = "bm25"
    GRAPH = "graph"
    DEFINITION = "definition"


SOURCE_TYPES = tuple(item.value for item in SourceType)


class RetrievalResult(BaseModel):
    result_id: str
    source_type: SourceType
    content: str
    score: float
    paper_id: str
    chunk_id: str | None = None
    entity_ids: list[str] = Field(default_factory=list)
    evidence: str | None = None
    metadata: dict = Field(default_factory=dict)

    @field_validator("result_id", "content", "paper_id")
    @classmethod
    def _not_blank(cls, value: str, info) -> str:
        text = value.strip()
        if not text:
            raise ValueError("字段不能为空")
        if info.field_name == "content" and info.data.get("source_type") == SourceType.DEFINITION:
            return value
        return text


class Matched(BaseModel):
    """一次命中：``child`` 是检索单元（分数来自它），``parent`` 只作上下文附随。

    FIX-4 的硬约束：**不覆盖** ``child.content``（证据子串校验与引用定位都依赖它）。
    ``score`` / ``channel`` 是只读代理，保证与 ``child`` 不会出现两份真值。
    """

    child: RetrievalResult
    parent: Chunk | None = None
    #: 渲染用的上下文编号；同一父块去重后共享同一个编号
    context_index: int | None = None

    @property
    def result_id(self) -> str:
        return self.child.result_id

    @property
    def chunk_id(self) -> str | None:
        return self.child.chunk_id

    @property
    def paper_id(self) -> str:
        return self.child.paper_id

    @property
    def content(self) -> str:
        return self.child.content

    @property
    def score(self) -> float:
        return self.child.score

    @property
    def channel(self) -> str:
        return self.child.source_type.value

    @property
    def context_label(self) -> str | None:
        return f"C{self.context_index}" if self.context_index else None

