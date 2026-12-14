"""图谱导入脚本：用正式复核文献的题录建立最小内存图谱。

复核数据中没有实体/关系抽取产物，因此这里只建立 Paper 节点，
不臆造 PROPOSES / USES 等关系。导入内存客户端，不连接正式 Neo4j。
"""

from __future__ import annotations

import sys

from _bootstrap import ROOT  # noqa: F401
from src.corpus.loader import load_corpus
from src.knowledge_graph.graph_builder import build_graph
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.exceptions import CorpusNotReadyError
from src.paths import GRAPH_DIR, PAPERS_META_DIR
from src.schemas.entity import Entity, EntityType


def main() -> int:
    try:
        papers = load_corpus(PAPERS_META_DIR)
    except CorpusNotReadyError as exc:
        print(exc)
        return 2

    entities = [
        Entity(
            entity_id=f"paper:{paper.paper_id}",
            entity_type=EntityType.PAPER,
            canonical_name=paper.title,
            aliases=[],
        )
        for paper in papers
    ]

    client = Neo4jClient(uri="mock://reviewed-corpus")
    client.connect()
    first = build_graph(entities, [], client)
    second = build_graph(entities, [], client)
    print("第一次", first.model_dump())
    print("第二次", second.model_dump())
    if second.entities_created or second.relations_created:
        print("重复导入产生了新节点或新关系")
        return 1

    GRAPH_DIR.mkdir(parents=True, exist_ok=True)
    print(f"已建立 {len(entities)} 个 Paper 节点（内存图，未连接 Neo4j）。")
    print("复核数据无实体关系抽取产物，未导入任何关系。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
