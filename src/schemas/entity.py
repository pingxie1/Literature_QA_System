"""知识图谱实体。名称相似不会在这里被自动合并。"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class EntityType(str, Enum):
    PAPER = "Paper"
    AUTHOR = "Author"
    METHOD = "Method"
    TASK = "Task"
    DATASET = "Dataset"
    METRIC = "Metric"


ENTITY_TYPES = tuple(item.value for item in EntityType)


class Entity(BaseModel):
    entity_id: str
    entity_type: EntityType
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)

    @field_validator("entity_id", "canonical_name")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("字段不能为空")
        return text
