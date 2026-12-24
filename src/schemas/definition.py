"""可复核的术语索引。正文只能由 chunk_id 回取。"""
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, PositiveInt


class DefinitionRole(str, Enum):
    RETRIEVER = "retriever"
    GENERATOR = "generator"
    ARCHITECTURE = "architecture"
    COMPONENT = "component"
    METHOD = "method"
    METRIC = "metric"


class TermDefinitionEntry(BaseModel):
    entry_id: str
    paper_id: str
    term: str
    canonical_name: str
    aliases: list[str]
    role: DefinitionRole
    definition_target: str
    definition_summary: str
    evidence_text: str = Field(min_length=1)
    chunk_id: str
    chunk_uid: str = Field(min_length=1)
    block_id: str
    parent_id: str | None
    section: str | None
    section_path: list[str]
    page: int | None
    pdf_pages: list[PositiveInt] = Field(min_length=1)
    printed_pages: list[int]
    page_methods: list[str]
    entity_id: str | None = None
    global_id: str | None = None
    origin: Literal["corpus_pattern", "extraction_seed", "reviewed"]
    confidence: Literal["high", "medium"]
    verified_by: Literal["none", "Agent", "human"] = "none"