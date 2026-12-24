"""知识图谱关系。每条关系都必须能追溯到文献证据。"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class RelationType(str, Enum):
    AUTHORED_BY = "AUTHORED_BY"
    PROPOSES = "PROPOSES"
    USES = "USES"
    APPLIED_TO = "APPLIED_TO"
    USES_DATASET = "USES_DATASET"
    EVALUATES_WITH = "EVALUATES_WITH"
    CITES = "CITES"
    DEFINED_AS = "DEFINED_AS"


RELATION_TYPES = tuple(item.value for item in RelationType)

# 明确区分“本文提出”和“本文使用已有方法”，二者不能混用。
METHOD_ROLE_TYPES = frozenset({RelationType.PROPOSES, RelationType.USES})


class Relation(BaseModel):
    """Neo4j 导入管道的内存中转对象。

    **注意它不与磁盘上的图谱产物同形**，两者不要混用：

    | | ``data``/语料库里的 ``*_graph.json`` | 本类 |
    | --- | --- | --- |
    | 结构 | ``dict`` | ``pydantic`` 模型 |
    | 端点字段 | ``source_entity_id`` / ``target_entity_id`` | ``source_id`` / ``target_id`` |
    | 证据 | ``evidence: list[dict]``（可多条，带定位信息） | ``evidence: str``（单条文本） |

    ``R1–R13`` 校验器全程按 ``dict`` 操作，不实例化本类；A 种子通道（``seed_channel``）
    也必须产出与产物同形的 ``dict``。把本类当成产物格式用，会让所有规则读不到字段。

    目前**没有**把 ``*_graph.json`` 转成本类的适配层——``build_graph`` 的调用方负责
    构造 ``Relation``，而生产侧尚未接入，只有测试在用。接入前请先补转换层，
    而不是改动本类字段名（``graph_builder`` / ``neo4j_client`` 依赖现有签名）。
    """

    relation_id: str
    source_id: str
    target_id: str
    relation_type: RelationType
    evidence: str
    paper_id: str
    section: str | None = None
    page: int | None = None
    metadata: dict = Field(default_factory=dict)

    @field_validator("relation_id", "source_id", "target_id", "paper_id", "evidence")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("字段不能为空")
        return text
