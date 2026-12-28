"""知识图谱关系检索。结果统一成 ``RetrievalResult``，``chunk_id`` 允许为空。"""

from __future__ import annotations

import json

from src.knowledge_graph.curated_import import is_projected_dataset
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

    投影数据集按意图选择固定模板，问题文本不参与 Cypher 拼接。
    没有实体或没有客户端时返回空结果，不猜测引用关系。
    """

    if client is None or not entities or top_k <= 0:
        return []
    start_ids = [entity.entity_id for entity in entities]
    # 正式检索沿真实 CITES 出边；不把反向遍历伪装成反向引用事实。
    neighbor_kwargs = {"max_hops": max_hops, "limit": top_k}
    projected = is_projected_dataset(getattr(client, "dataset_id", None))
    if projected:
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
        ref = row.get("reference")
        rid = row["relation_id"]
        if ref:
            rid = f"{ref['relation_id']}+{rid}"
        results.append(
            RetrievalResult(
                result_id=f"graph:{rid}",
                source_type=SourceType.GRAPH,
                content=_render_row(row),
                score=1.0 / rank,
                paper_id=str(row["paper_id"]),
                chunk_id=None,
                entity_ids=[str(row["source_id"]), str(row["target_id"])],
                evidence=evidence,
                metadata={
                    "rank": rank,
                    **({"reference": ref, "concept": row["concept"]} if ref else {}),
                    **({k: row.get(k) for k in ("pdf_pages", "evidence_text", "variant",
                                                "global_name", "source_variant")} if projected else {}),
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


def restore_graph_sections(rows, chunks_by_id):
    """只从同篇、原文一致且章节唯一的图边锚点还原缺失的章节。"""
    for row in rows:
        meta = row.metadata
        if meta.get("section") or meta.get("reference") or not meta.get("evidence_json"):
            continue
        try:
            evidence = json.loads(meta["evidence_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(evidence, list):
            continue
        sections = {chunk.section for item in evidence if isinstance(item, dict)
                    for cid in item.get("chunk_ids") or []
                    if (chunk := chunks_by_id.get(cid)) and chunk.paper_id == row.paper_id
                    and item.get("evidence_text") and item["evidence_text"] in chunk.content}
        if len(sections) == 1:
            meta["section"] = sections.pop()


def bridge_definitions(client, candidates, chunks_by_id, intent):
    """图中已确认的定义优先。同一个条目必须仍指向当前语料的同一原文。"""
    from src.retrieval.relation_search import search_defined_as

    pids = {hit.paper_id for hit in candidates}
    ids = sorted({eid for hit in candidates for eid in hit.entity_ids})
    roles = intent.roles if intent.intent == "component_identity" else ()
    rows = search_defined_as(client, paper_id=next(iter(pids)) if len(pids) == 1 else None,
                             ids=ids, roles=roles, limit=max(10, len(candidates)))
    anchored = {}
    for row in rows:
        for cid in row.get("chunk_ids") or []:
            c = chunks_by_id.get(cid)
            if (c and c.paper_id == row["paper_id"] and row.get("evidence_text")
                    and row["evidence_text"] in c.content and row["pdf_pages"] == c.metadata.get("pdf_pages")):
                anchored[cid, row["definition_entry_id"]] = row
    graph, local = [], []
    for hit in candidates:
        row = anchored.get((hit.chunk_id, hit.metadata["definition_entry_id"]))
        if not row or row["source_id"] not in hit.entity_ids or row["role"] != hit.metadata["matched_role"]:
            local.append(hit)
            continue
        c = chunks_by_id[hit.chunk_id]
        metadata = dict(hit.metadata, graph_relation_id=row["relation_id"], relation_type="DEFINED_AS",
                        source_name=row["source_name"], target_name=row["target_name"],
                        definition_summary=row["definition_summary"], retrieval_paths=["graph", "definition"])
        graph.append(hit.model_copy(update=dict(content=c.content, evidence=c.content, metadata=metadata,
                                               entity_ids=[row["source_id"], row["target_id"]])))
    return graph + local


def _render_row(row: dict) -> str:
    if ref := row.get("reference"):
        return (f"共享概念 {row['concept']}（{row['relation_type']}）\n"
                f"{ref['paper_id']} {ref['target_name']}：{ref['evidence_text']}\n"
                f"{row['paper_id']} {row['target_name']}：{row['evidence_text']}")
    if row.get("relation_type") != "CITES" and "evidence_text" in row:
        return (f"图谱证据 {row['paper_id']} {row['source_name']} "
                f"-[{row['relation_type']}]-> {row['target_name']}。{row['evidence_text']}")
    return (
        f"{row['source_name']} -[{row['relation_type']}]-> {row['target_name']}. "
        f"证据：{row['evidence']}"
    )
