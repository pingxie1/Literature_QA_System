"""Embedding 适配器与内存向量库。"""

import pytest

from src.embedding.hash_model import DeterministicHashEmbedding
from src.embedding.local_model import LocalEmbedding
from src.embedding.vector_store import InMemoryVectorStore
from src.exceptions import DependencyError
from src.schemas.chunk import Chunk


def _chunk(chunk_id: str, paper_id: str, content: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        paper_id=paper_id,
        content=content,
        section="实验",
        page=3,
        block_type="paragraph",
    )


def test_hash_embedding_is_deterministic_and_not_a_local_model():
    embedder = DeterministicHashEmbedding(dimension=16)
    first = embedder.encode(["Natural Questions 检索"])
    second = embedder.encode(["Natural Questions 检索"])
    assert first == second
    assert len(first[0]) == 16
    with pytest.raises(DependencyError):
        LocalEmbedding().load_model()


def test_vector_store_searches_and_deletes_without_duplicates(tmp_path):
    embedder = DeterministicHashEmbedding(dimension=32)
    store = InMemoryVectorStore(tmp_path / "index.json")
    chunks = [
        _chunk("M001:c1", "M001", "DPR 在 Natural Questions 上评测"),
        _chunk("M003:c1", "M003", "HippoRAG 使用 OpenIE"),
    ]
    created = store.add_documents(chunks, embedder.encode([chunk.content for chunk in chunks]))
    again = store.add_documents(chunks, embedder.encode([chunk.content for chunk in chunks]))
    assert created == 2
    assert again == 0
    hits = store.search(embedder.encode(["Natural Questions"])[0], top_k=1)
    assert hits[0][0].chunk_id == "M001:c1"
    assert store.delete_by_paper_id("M001") == 1
    reloaded = InMemoryVectorStore(tmp_path / "index.json")
    assert all(chunk.paper_id != "M001" for chunk, _ in reloaded.search([0.0] * 32, top_k=5))
