"""知识图谱关系检索。结果统一成 ``RetrievalResult``，``chunk_id`` 允许为空。"""

from __future__ import annotations

from src.knowledge_graph.neo4j_client import Neo4jClient
from src.schemas.entity import Entity
from src.schemas.retrieval import RetrievalResult, SourceType


def graph_search(
    entities: list[Entity],
    query: str,
    client: Neo4jClient | None = None,
    top_k: int = 5,
    max_hops: int = 2,
) -> list[RetrievalResult]:
    """从命中的实体出发，沿关系行走至多 ``max_hops`` 跳。

    v2 按意图选择固定模板，问题文本不参与 Cypher 拼接。
    没有实体或没有客户端时返回空结果，不猜测引用关系。
    """

    if client is None or not entities or top_k <= 0:
        return []
    start_ids = [entity.entity_id for entity in entities]
    # 正式检索沿真实 CITES 出边；不把反向遍历伪装成反向引用事实。
    neighbor_kwargs = {"max_hops": max_hops, "limit": top_k}
    v2 = getattr(client, "dataset_id", "") == "curated_v2"
    if v2:
        from src.retrieval.relation_search import search_v2
        rows = search_v2(client, entities, query, top_k)
    else:
        try:
            rows = client.neighbors(start_ids, direction="outgoing", **neighbor_kwargs)
        except TypeError:
            rows = client.neighbors(start_ids, **neighbor_kwargs)
    results: list[RetrievalResult] = []
    for rank, row in enumerate(rows, start=1):
        evidence = str(row["evidence"])
        results.append(
            RetrievalResult(
                result_id=f"graph:{row['relation_id']}",
                source_type=SourceType.GRAPH,
                content=_render_row(row),
                score=1.0 / rank,
                paper_id=str(row["paper_id"]),
                chunk_id=None,
                entity_ids=[str(row["source_id"]), str(row["target_id"])],
                evidence=evidence,
                metadata={
                    "rank": rank,
                    **({k: row.get(k) for k in ("pdf_pages", "evidence_text", "variant",
                                                "global_name", "source_variant")} if v2 else {}),
                    "relation_id": row["relation_id"],
                    "relation_type": row["relation_type"],
                    "source_id": row.get("source_id"),
                    "target_id": row.get("target_id"),
                    "source_name": row.get("source_name"),
                    "target_name": row.get("target_name"),
                    "section": row.get("section"),
                    "page": row.get("page"),
                    "hops": row.get("hops"),
                    "review_key": row.get("review_key"),
                    "evidence_json": row.get("evidence_json"),
                    "retrieval_path": "graph",
                    "query": query,
                },
            )
        )
    return results


def _render_row(row: dict) -> str:
    if row.get("relation_type") != "CITES" and "evidence_text" in row:
        return (f"图谱证据 {row['paper_id']} {row['source_name']} "
                f"-[{row['relation_type']}]-> {row['target_name']}。{row['evidence_text']}")
    return (
        f"{row['source_name']} -[{row['relation_type']}]-> {row['target_name']}. "
        f"证据：{row['evidence']}"
    )
