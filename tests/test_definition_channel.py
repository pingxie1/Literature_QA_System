import json
from pathlib import Path

import pytest

from src.evaluation.result_identity import classify_result, recover_identity_from_historical_row
from src.exceptions import CorpusNotReadyError
from src.extraction.definition_channel import extract_entries, load_entries
from src.fusion.rank_fusion import rrf_fusion
from src.retrieval.graph_quota import restore_ranked_from_snapshot, snapshot_ranked
from src.generation.citation_validator import validate_citations
from src.paths import PROJECT_ROOT
from src.retrieval.definition_intent import classify_definition_intent
from src.retrieval.definition_quota import apply_definition_slots
from src.retrieval.definition_search import DefinitionSearcher
from src.schemas.answer import AnswerResult
from src.schemas.chunk import Chunk
from src.schemas.retrieval import SourceType


def fixture_index():
    c = Chunk(chunk_id="P002:c0028", paper_id="P002", page=3, block_type="paragraph",
              section="2.2 Retriever: DPR", content=" DPR follows a bi-encoder architecture: ",
              metadata=dict(zone="body", chunk_uid="uid", pdf_pages=[3], printed_pages=[3],
                            parent_id="P002:p0010", block_id="P002:B0024"))
    entries, _ = extract_entries([c], {}, {})
    return DefinitionSearcher(entries, {c.chunk_id: c})


def test_frozen_probes():
    for item in json.loads((PROJECT_ROOT / "eval/definition_probe_v1.json").read_bytes())["items"]:
        intent = classify_definition_intent(item["question"])
        assert intent.intent == item["intent"], item["id"]
        if intent.intent == "metric_definition":
            assert classify_definition_intent(item["question"], include_metrics=False).intent == "none"


def test_definition_scope_and_identity():
    index = fixture_index()
    assert not index.search("检索器是什么？")
    assert not index.search("DPR 是什么？", "P001")
    assert not index.search("P001 的 DPR 是什么？", "P002")
    assert not index.search("DPR 是什么？", min_score=10)
    hit, = index.search("DPR 是什么架构？")
    assert hit.content == hit.evidence == index.chunks_by_id[hit.chunk_id].content
    assert hit.metadata["parent_id"] == "P002:p0010"
    assert classify_result(hit)["kind"] == "TEXT"
    restored, = restore_ranked_from_snapshot(snapshot_ranked([hit]))
    assert restored.source_type == SourceType.DEFINITION
    assert restored.metadata["definition_entry_id"] == hit.metadata["definition_entry_id"]
    alt = "definition:P002:c0028"
    row, = recover_identity_from_historical_row(dict(final_result_ids=[alt], final_chunk_ids=[hit.chunk_id]))
    assert row["kind"] == "TEXT" and row["retrieval_path"] == "definition"
    answer = AnswerResult(question="DPR 是什么？", answer=f"DPR 采用双编码器 [{alt}]。",
                          evidence_ids=[alt], status="answered")
    result = validate_citations(answer, [hit])
    assert result.ok and result.details["answer"]["citations"][0]["pdf_pages"] == [3]


def test_definition_slots_protect_graph_and_merge_paths():
    intent = classify_definition_intent("DPR 是什么架构？")
    hit, = fixture_index().search("DPR 是什么架构？")
    graph = hit.model_copy(update=dict(result_id="graph:R", source_type=SourceType.GRAPH, chunk_id=None))
    text = hit.model_copy(update=dict(result_id="vector:x", source_type=SourceType.VECTOR,
                                      chunk_id="x", metadata={}))
    out, decision = apply_definition_slots([graph, text, hit], [hit, hit], top_k=2, intent=intent)
    assert out == [hit, graph] and decision.replaced_ids == ["vector:x"]
    same = text.model_copy(update=dict(chunk_id=hit.chunk_id))
    out, decision = apply_definition_slots([graph, same], [hit], top_k=2, intent=intent)
    assert decision.kept_chunk_ids == [hit.chunk_id] and not decision.injected_chunk_ids
    assert out[1].metadata["retrieval_paths"] == ["vector", "definition"]
    assert not same.metadata
    fused = rrf_fusion([[same]])
    original = fused[0].metadata["retrieval_paths"]
    out, decision = apply_definition_slots(fused, [hit], top_k=1, intent=intent)
    assert out[0].metadata["retrieval_paths"] == [*original, "definition"]
    assert original[0]["source_type"] == "vector" and len(original) == 1
    assert decision.kept_chunk_ids == [hit.chunk_id] and not decision.replaced_ids
    assert apply_definition_slots([graph], [hit], top_k=1, intent=intent)[0] == [graph]


def test_missing_and_mismatched_manifest(tmp_path: Path):
    with pytest.raises(CorpusNotReadyError):
        load_entries(tmp_path, "v1", [])
    (tmp_path / "manifest.json").write_text('{"chunk_version":"v2"}')
    (tmp_path / "term_definitions.jsonl").write_bytes(b"")
    with pytest.raises(CorpusNotReadyError):
        load_entries(tmp_path, "v1", [])