"""三路检索都返回 RetrievalResult。"""

from src.embedding.hash_model import DeterministicHashEmbedding
from src.embedding.vector_store import InMemoryVectorStore
from src.retrieval.bm25_search import BM25Searcher, bm25_search
from src.retrieval.entity_matcher import EntityMatcher, match_entities
from src.retrieval.graph_search import graph_search
from src.retrieval.vector_search import VectorSearcher, vector_search
from src.schemas.chunk import Chunk
from src.schemas.entity import Entity
from src.schemas.retrieval import SourceType


def _chunk(chunk_id: str, content: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        paper_id=chunk_id.split(":")[0],
        content=content,
        section="实验",
        page=3,
        block_type="paragraph",
    )


def test_vector_and_bm25_return_unified_results():
    chunks = [
        _chunk("M001:c1", "DPR 在 Natural Questions 和 TriviaQA 上评测"),
        _chunk("M003:c1", "本文提出 HippoRAG，并使用 LLM OpenIE"),
    ]
    embedder = DeterministicHashEmbedding()
    store = InMemoryVectorStore()
    store.add_documents(chunks, embedder.encode([chunk.content for chunk in chunks]))
    vector_hits = vector_search("Natural Questions", top_k=1, searcher=VectorSearcher(embedder, store))
    bm25_hits = bm25_search("Natural Questions", top_k=1, searcher=BM25Searcher(chunks))
    assert vector_hits[0].source_type is SourceType.VECTOR
    assert bm25_hits[0].source_type is SourceType.BM25
    assert bm25_hits[0].chunk_id == "M001:c1"
    assert bm25_hits[0].paper_id == "M001"


def test_paper_filter_is_applied_before_top_k_on_both_channels():
    chunks = [
        _chunk("M001:c1", "DPR 在 Natural Questions 上评测 Natural Questions"),
        _chunk("M003:c1", "HippoRAG 评测 Natural Questions"),
    ]
    embedder = DeterministicHashEmbedding()
    store = InMemoryVectorStore()
    store.add_documents(chunks, embedder.encode([chunk.content for chunk in chunks]))
    vector_hits = vector_search(
        "Natural Questions",
        top_k=1,
        searcher=VectorSearcher(embedder, store),
        paper_id="M003",
    )
    bm25_hits = bm25_search(
        "Natural Questions",
        top_k=1,
        searcher=BM25Searcher(chunks),
        paper_id="M003",
    )
    assert [item.paper_id for item in vector_hits] == ["M003"]
    assert [item.paper_id for item in bm25_hits] == ["M003"]


def test_entity_matcher_does_not_merge_similar_names():
    entities = [
        Entity(entity_id="method:hippo", entity_type="Method", canonical_name="HippoRAG 方法", aliases=["HippoRAG"]),
        Entity(entity_id="paper:hippo", entity_type="Paper", canonical_name="HippoRAG", aliases=[]),
        Entity(entity_id="method:other", entity_type="Method", canonical_name="HippoRAG-Next", aliases=[]),
    ]
    matched = match_entities("HippoRAG 提出了什么？", matcher=EntityMatcher(entities))
    assert {item.entity_id for item in matched} == {"method:hippo", "paper:hippo"}


def test_graph_search_keeps_evidence_and_allows_empty_chunk(tmp_path):
    del tmp_path
    from src.knowledge_graph.graph_builder import build_graph
    from src.knowledge_graph.neo4j_client import Neo4jClient
    from src.schemas.relation import Relation

    entities = [
        Entity(entity_id="paper:M004", entity_type="Paper", canonical_name="KG2RAG", aliases=[]),
        Entity(entity_id="paper:M001", entity_type="Paper", canonical_name="DPR", aliases=[]),
    ]
    relations = [
        Relation(
            relation_id="rel:cite",
            source_id="paper:M004",
            target_id="paper:M001",
            relation_type="CITES",
            evidence="模拟正文写明 KG2RAG 引用了 DPR 的双编码器设置。",
            paper_id="M004",
            section="相关工作",
            page=4,
        )
    ]
    client = Neo4jClient(uri="mock://test")
    client.connect()
    build_graph(entities, relations, client)
    hits = graph_search(entities[:1], "谁引用了 DPR", client=client, top_k=3)
    assert hits
    assert hits[0].source_type is SourceType.GRAPH
    assert hits[0].chunk_id is None
    assert hits[0].evidence
    assert hits[0].metadata["page"] == 4
    assert hits[0].metadata["relation_type"] == "CITES"
