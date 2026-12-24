import hashlib
import json

import pytest

from src.extraction.definition_channel import extract_entries
from src.extraction.definition_graph import append_definitions, same_sentence
from src.knowledge_graph.curated_import import CuratedImportError, load_curated_bundle
from src.knowledge_graph.curated_neo4j import import_bundle, verify_against_bundle
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.retrieval.definition_intent import classify_definition_intent
from src.retrieval.definition_search import DefinitionSearcher
from src.retrieval.entity_strategy import relation_intent
from src.retrieval.graph_search import bridge_definitions
from src.retrieval.relation_search import search_defined_as
from src.schemas.chunk import Chunk


def build_case(path):
    chunk = Chunk(chunk_id="P002:c0028", paper_id="P002", page=3, block_type="paragraph",
                  content="The retrieval component is based on DPR. DPR follows a bi-encoder architecture:",
                  section="Retriever: DPR", metadata=dict(zone="body", block_id="P002:B0024",
                  parent_id="P002:p0010", chunk_uid="uid", pdf_pages=[3], printed_pages=[3]))
    source = dict(entity_id="P002_M004", canonical_name="Dense Passage Retrieval", aliases=["DPR"],
                  entity_type="Method", evidence=[])
    doc = dict(paper_id="P002", entities=[source], relations=[], extraction_summary={})
    entries, _ = extract_entries([chunk], doc, {})
    append_definitions(doc, entries)
    assert not same_sentence("DPR works. A bi-encoder is used.", *doc["entities"])
    for e in doc["entities"]:
        e.update(global_id="G_METHOD_" + e["entity_id"], global_name=e["canonical_name"], paper_id="P002")
    doc["relations"][0]["paper_id"] = "P002"
    outputs = {}
    for key in ("entities", "relations", "review_item_resolutions"):
        data = json.dumps(doc.get(key, [])).encode()
        (path / f"{key}.json").write_bytes(data)
        outputs[f"{key}.json"] = dict(sha256=hashlib.sha256(data).hexdigest())
    for version in ("v2", "v3"):
        (path / "manifest.json").write_text(json.dumps(dict(dataset_version=version, output_files=outputs)))
        if version == "v2":
            with pytest.raises(CuratedImportError):
                load_curated_bundle(path, dataset_id="curated_v2")
    bundle = load_curated_bundle(path, dataset_id="curated_v3")
    client = Neo4jClient(uri="mock://definitions", dataset_id=bundle.dataset_id)
    client.connect()
    import_bundle(client, bundle)
    return bundle, client, DefinitionSearcher(entries, {chunk.chunk_id: chunk})


def test_projection_and_bridge(tmp_path):
    bundle, client, index = build_case(tmp_path)
    assert verify_against_bundle(client, bundle)["ok"]
    query = "RAG 使用什么检索器？"
    assert relation_intent(query) == "DEFINED_AS"
    assert not search_defined_as(client, paper_id="P001")
    assert not search_defined_as(client, paper_id="P002", roles=["generator"])
    row, = search_defined_as(client, ids=["P002_M004"], roles=["retriever"])
    assert row["chunk_ids"] == ["P002:c0028"] and row["pdf_pages"] == [3]
    hits = index.search(query, "P002")
    hit, = bridge_definitions(client, hits, index.chunks_by_id, classify_definition_intent(query))
    assert hit.metadata["retrieval_paths"] == ["graph", "definition"]
    assert hit.metadata["target_name"] == "Bi-Encoder"
    assert hit.content == hits[0].content and hit.metadata["parent_id"] == "P002:p0010"
    client.v2_edges[row["relation_id"]]["chunk_ids"] = ["P002:c0031"]
    assert not verify_against_bundle(client, bundle)["ok"]
    assert bridge_definitions(client, hits, index.chunks_by_id, classify_definition_intent(query)) == hits

def test_pipeline_bypass_fallback_and_answer_trace(tmp_path):
    from src.config.settings import Settings
    from src.generation.llm_cache import LLMResponseCache
    from src.generation.llm_client import MockLLM
    from src.pipeline.qa_pipeline import QAPipeline
    from src.retrieval.entity_matcher import EntityMatcher
    from src.schemas.retrieval import RetrievalResult

    class Text:
        def search(self, query, top_k, paper_id):
            return [RetrievalResult(result_id="vector:P002:c0031", source_type="vector", score=1.0,
                                    paper_id=paper_id, chunk_id="P002:c0031", content="Unrelated text.")]

    class Recorder:
        def score(self, query, texts):
            assert len(texts) == 1 and "DPR" not in texts[0]
            return [1.0]

    _, client, index = build_case(tmp_path)
    config = Settings()
    config.retrieval.rerank.enabled = True
    config.retrieval.definition_channel.enabled = True
    child = index.chunks_by_id["P002:c0028"]
    parent = child.model_copy(update=dict(chunk_id=child.metadata["parent_id"]))
    pipeline = QAPipeline(config, Text(), Text(), EntityMatcher([]), client, MockLLM(),
                          definition_searcher=index, reranker=Recorder(), parents={parent.chunk_id: parent},
                          cache=LLMResponseCache(enabled=False))
    q = "RAG 使用什么检索器？"
    for kwargs in ({"definition_channel": False}, {"definition_max_slots": 0}):
        assert pipeline.retrieve(q, "hybrid", 1, "P002", **kwargs)[0].chunk_id == "P002:c0031"
    hits = pipeline.retrieve(q, "hybrid_kg", 1, "P002", record_stages=True)
    assert hits[0].parent == parent and hits[0].child.metadata["graph_relation_id"]
    assert pipeline.last_retrieval_stages["after_rerank_ids"] == ["vector:P002:c0031"]
    assert pipeline.last_retrieval_stages["definition_decision"]["bypassed_rerank"]
    client.close()
    pipeline.answer_question(q, "hybrid_kg", 1, "P002")
    assert pipeline.last_answer_trace["definition_decision"]["injected_chunk_ids"] == ["P002:c0028"]
    assert "KG_UNAVAILABLE" in pipeline.last_graph_degradation
    assert pipeline.last_answer_trace["effective_evidence"][0]["metadata"]["retrieval_paths"] == ["definition"]
    assert pipeline.retrieve("准确率是多少？", "hybrid", 1, "P002")[0].chunk_id == "P002:c0031"
    assert not pipeline.last_definition_decision.enabled and not pipeline.last_graph_degradation