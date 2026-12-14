"""文本块。必须带来源，不能只保留正文。"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class BlockType(str, Enum):
    PARAGRAPH = "paragraph"
    HEADING = "heading"
    TABLE = "table"
    TABLE_CAPTION = "table_caption"
    FIGURE_CAPTION = "figure_caption"
    FORMULA = "formula"
    REFERENCE = "reference"
    REFERENCE_ENTRY = "reference_entry"
    OTHER = "other"


BLOCK_TYPES = tuple(item.value for item in BlockType)


class Chunk(BaseModel):
    chunk_id: str
    paper_id: str
    content: str
    section: str | None = None
    page: int | None = None
    block_type: BlockType
    metadata: dict = Field(default_factory=dict)

    @field_validator("chunk_id", "paper_id")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("字段不能为空")
        return text

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, value: str) -> str:
        """只校验非空，**不改写内容**。

        子块内容是按 ``overlap_prefix_chars`` 去重后必须逐字符重建原文的切片，
        ``strip()`` 会吞掉块边界的空格，让「可重建」失去意义。
        """

        if not value.strip():
            raise ValueError("字段不能为空")
        return value
