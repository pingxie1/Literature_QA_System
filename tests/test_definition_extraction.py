from src.extraction.definition_channel import extract_entries
from src.schemas.chunk import Chunk


def sample(**updates):
    c = Chunk(chunk_id="P002:c0028", paper_id="P002", page=3, block_type="paragraph",
              section="2.2 Retriever: DPR",
              content="The retrieval component is based on DPR [26]. DPR follows a bi-encoder architecture:",
              metadata=dict(zone="body", chunk_uid="uid", pdf_pages=[3], block_id="P002:B0024",
                            parent_id="P002:p0010"))
    c.metadata.update(updates)
    return c


def test_located_definition_and_review():
    c = sample()
    graph = {"entities": [dict(entity_type="Method", entity_id="P002_M004", aliases=["DPR"],
                               canonical_name="Dense Passage Retrieval", evidence=[])]}
    entries, errors = extract_entries([c], graph, {})
    assert not errors and len(entries) == 1
    e = entries[0]
    assert e.definition_summary == "DPR → 双编码器检索器"
    assert e.evidence_text == c.content and e.entity_id == "P002_M004"
    assert e.pdf_pages == [3] and e.parent_id == "P002:p0010"
    assert extract_entries([c], graph, {})[0] == entries
    assert extract_entries([c], graph, {}, {e.entry_id: "human"})[0][0].verified_by == "human"
    assert not extract_entries([c], graph, {}, {e.entry_id: "reject"})[0]


def test_missing_anchor_and_non_body():
    for c in [sample(pdf_pages=[]), sample(chunk_uid=""), sample(block_id=None)]:
        entries, errors = extract_entries([c], {}, {})
        assert not entries and errors
    assert extract_entries([sample(zone="appendix")], {}, {}) == ([], [])

def test_strict_loader_binds_hash_version_and_live_uid(tmp_path):
    import hashlib
    import json

    import pytest

    from src.exceptions import CorpusNotReadyError
    from src.extraction.definition_channel import SCHEMA, corpus_digest, load_entries

    c = sample()
    entries, _ = extract_entries([c], {}, {})
    payload = entries[0].model_dump_json().encode()
    index = tmp_path / "term_definitions.jsonl"
    index.write_bytes(payload)
    manifest = dict(schema_version=SCHEMA, chunk_version="test", entry_count=1,
                    corpus_fingerprint=corpus_digest([c]), sha256=hashlib.sha256(payload).hexdigest())
    (tmp_path / "manifest.json").write_bytes(json.dumps(manifest).encode())
    assert load_entries(tmp_path, "test", [c]) == entries
    with pytest.raises(CorpusNotReadyError):
        load_entries(tmp_path, "other", [c])
    with pytest.raises(CorpusNotReadyError):
        load_entries(tmp_path, "test", [sample(chunk_uid="changed")])
    index.write_bytes(payload + b"\n")
    with pytest.raises(CorpusNotReadyError):
        load_entries(tmp_path, "test", [c])