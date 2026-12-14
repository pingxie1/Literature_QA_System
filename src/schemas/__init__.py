"""统一数据结构。模块之间只通过这些对象交换数据。"""

from src.schemas.answer import AnswerResult
from src.schemas.chunk import BLOCK_TYPES, BlockType, Chunk
from src.schemas.entity import ENTITY_TYPES, Entity, EntityType
from src.schemas.paper import FORMAL_REVIEW_STATUS, REVIEW_STATUSES, Paper, ReviewStatus
from src.schemas.relation import RELATION_TYPES, Relation, RelationType
from src.schemas.retrieval import SOURCE_TYPES, Matched, RetrievalResult, SourceType
from src.schemas.validation import CorpusReport, GraphBuildReport, ValidationResult

__all__ = [
    "AnswerResult",
    "BLOCK_TYPES",
    "BlockType",
    "Chunk",
    "CorpusReport",
    "ENTITY_TYPES",
    "Entity",
    "EntityType",
    "FORMAL_REVIEW_STATUS",
    "GraphBuildReport",
    "Matched",
    "Paper",
    "RELATION_TYPES",
    "REVIEW_STATUSES",
    "Relation",
    "RelationType",
    "RetrievalResult",
    "ReviewStatus",
    "SOURCE_TYPES",
    "SourceType",
    "ValidationResult",
]
