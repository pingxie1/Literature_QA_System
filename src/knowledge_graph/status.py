"""图谱能力状态。把「用户选了 hybrid_kg」与「本次真能用图谱」分开。

只用 ``mode == "hybrid_kg"`` 就宣称走了知识图谱，是这类系统最常见的虚报：
图的客户端连着、实体也在，但一条关系都没有，图谱检索必然返回空，
而链路照样能给出答案。所以能力状态由**实际装载量**判定，不由请求模式判定。
"""

from __future__ import annotations

from enum import Enum

from src.knowledge_graph.neo4j_client import Neo4jClient


class KGCapability(str, Enum):
    #: 已装载关系，可做关系检索
    READY = "KG_READY"
    #: 客户端可用但没有任何关系（当前运行时就是这一档）
    EMPTY = "KG_EMPTY"
    #: 客户端不可用 / 未连接
    UNAVAILABLE = "KG_UNAVAILABLE"
    #: 只装载了部分关系（导入中断等），可用但不完整
    PARTIAL = "KG_PARTIAL"


def kg_capability(client: Neo4jClient | None) -> KGCapability:
    """按客户端实际状态判定，不猜。"""

    if client is None:
        return KGCapability.UNAVAILABLE
    count = client.relation_count()
    if count is None:
        # 连不上或统计不出来：不能声称图谱可用
        return KGCapability.UNAVAILABLE
    if count == 0:
        return KGCapability.EMPTY
    if getattr(client, "partial_load", False):
        return KGCapability.PARTIAL
    return KGCapability.READY
