"""从清理映射、切块、检索到引用的跨页回归。"""
import hashlib
import json

import pytest

from app import page_label
from src.chunking.packer import pack_children, pack_parents
from src.chunking.parser import parse_document
from src.embedding.vector_store import InMemoryVectorStore, build_index_manifest
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.prompt_builder import build_prompt
from src.retrieval.bm25_search import BM25Searcher
from src.retrieval.vector_search import VectorSearcher
from src.schemas.paper import Paper


def _paper(tmp_path):
    path = tmp_path / "P001_clean.md"
    return Paper(paper_id="P001", title="Test", source_file=str(path), review_status="PASS")


def test_markers_propagate_to_references_and_parents(tmp_path):
    blocks = parse_document(_paper(tmp_path), text=(
        "<!-- page: 7 -->\nBody.\n<!-- page: 8 -->\nContinuation.\n"
        "<!-- page: 9 -->\n# References\n[1] Citation."
    ))
    kids = pack_children(blocks)
    assert [c.page for c in kids] == [7, 8, 9]
    assert pack_parents(kids)[0].metadata["pdf_pages"] == [7, 8]


def test_page_sidecar_and_retrieval(tmp_path):
    paper = _paper(tmp_path)
    path = tmp_path / "P001_clean.md"
    md = "Dense retrieval continues.\n\nUnknown.\n"
    path.write_text(md, encoding="utf8")
    data = dict(schema=1, paper_id="P001", pdf_page_count=3,
                md_sha256=hashlib.sha256(md.encode()).hexdigest(),
                printed={"1": 99, "2": 100},
                lines=[dict(line=1, spans=[[5, 1], [24, 2]], method="joined")])
    mapping = path.with_suffix(".pages.json")
    mapping.write_text(json.dumps(data), encoding="utf8")
    kids = pack_children(parse_document(paper))
    assert kids[1].page is None and pack_parents(kids)[0].page is None
    store = InMemoryVectorStore()
    store.add_documents(kids[:1], [[1.]])
    hits = BM25Searcher(kids).search("Dense") + VectorSearcher(None, store).search_by_vector([1.])
    assert len(hits) == 2
    for hit in hits:
        assert "page=1,2" in build_prompt("问题", [hit])[1]["content"]
        draft = parse_answer(json.dumps(dict(answer=f"检索 [{hit.result_id}]",
                            evidence_ids=[hit.result_id], status="answered")), question="问", mode="hybrid")
        citation = validate_citations(draft, [hit]).details["answer"]["citations"][0]
        assert citation["page"] == 1 and citation["pdf_pages"] == [1, 2]
        assert page_label(citation) == "PDF 第 1、2 页（印刷页 99、100）"
    path.write_text(md + "changed", encoding="utf8")
    with pytest.raises(ValueError, match="与正文不匹配"):
        parse_document(paper)
    path.write_text(md, encoding="utf8")
    data["lines"][0]["spans"] = [[24, 4]]
    mapping.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match="越界"):
        parse_document(paper)


def test_vector_metadata_refresh_requires_same_index_text(tmp_path):
    kid = pack_children(parse_document(_paper(tmp_path), text="original"))[0]
    manifest = build_index_manifest({}, [kid], ["original"])
    source = InMemoryVectorStore(manifest=manifest)
    source.add_documents([kid], [[1.0]])
    target = InMemoryVectorStore()
    changed = kid.model_copy(update={"page": 4})
    refreshed = build_index_manifest({}, [changed], ["original"])
    assert manifest != refreshed
    target.reuse_vectors(source, [changed], refreshed)
    assert target.search([1.0], 1)[0][0].page == 4
    with pytest.raises(ValueError):
        target.reuse_vectors(source, [changed], build_index_manifest({}, [changed], ["different"]))
