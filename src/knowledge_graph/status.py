"""图谱能力状态。把「用户选了 hybrid_kg」与「本次真能用图谱」分开。

只用 ``mode == "hybrid_kg"`` 就宣称走了知识图谱，是这类系统最常见的虚报：
图的客户端连着、实体也在，但一条关系都没有，图谱检索必然返回空，
而链路照样能给出答案。所以能力状态由**实际装载量与数据集完整性**判定，
不由请求模式判定。
"""

from __future__ import annotations

from enum import Enum

from src.knowledge_graph.neo4j_client import Neo4jClient


class KGCapability(str, Enum):
    #: 已装载完整目标数据集，可做关系检索
    READY = "KG_READY"
    #: 客户端可用但目标数据集没有任何关系
    EMPTY = "KG_EMPTY"
    #: 客户端不可用 / 未连接 / 无法验证
    UNAVAILABLE = "KG_UNAVAILABLE"
    #: 只装载了部分关系（导入中断等），可用但不完整
    PARTIAL = "KG_PARTIAL"


def kg_capability(client: Neo4jClient | None) -> KGCapability:
    """按客户端实际状态判定，不猜。

    正式 Neo4j + dataset_id 时：
    - 未连接 / 计数失败 -> UNAVAILABLE
    - 0 关系 -> EMPTY
    - partial_load 或未通过数据集完整性验证且数量不匹配 -> PARTIAL
    - mock 后端即使有关系，也不把正式运行时报为 READY（由调用方决定）
    """

    if client is None:
        return KGCapability.UNAVAILABLE
    if not getattr(client, "connected", False) and not getattr(client, "_connected", False):
        return KGCapability.UNAVAILABLE
    count = client.relation_count()
    if count is None:
        return KGCapability.UNAVAILABLE
    if count == 0:
        return KGCapability.EMPTY
    if getattr(client, "partial_load", False):
        return KGCapability.PARTIAL
    # 真实后端且声明了 dataset_id：需要通过 verify 才 READY
    if not getattr(client, "is_mock", False) and getattr(client, "dataset_id", None):
        if getattr(client, "dataset_verified", False):
            return KGCapability.READY
        # 有关系但未验证完整：视为 PARTIAL，避免虚报 READY
        return KGCapability.PARTIAL
    return KGCapability.READY
