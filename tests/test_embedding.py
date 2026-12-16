"""Embedding 适配器与内存向量库。"""

import random

import pytest

import src.embedding.vector_store as vector_store_module
from src.embedding.hash_model import DeterministicHashEmbedding
from src.embedding.local_model import LocalEmbedding
from src.embedding.vector_store import InMemoryVectorStore
from src.exceptions import DependencyError
from src.schemas.chunk import Chunk
from src.text_utils import cosine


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


def _reference_search(store: InMemoryVectorStore, query, top_k, paper_id=None):
    scored = [
        (chunk, cosine(query, vector))
        for chunk, vector in store._items.values()
        if paper_id is None or chunk.paper_id == paper_id
    ]
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


def test_vector_store_search_matches_reference_cosine_with_tolerance():
    rng = random.Random(20261216)
    chunks = [_chunk(f"P{index % 3}:c{index}", f"P{index % 3}", f"text {index}") for index in range(40)]
    vectors = [[rng.uniform(-1.0, 1.0) for _ in range(16)] for _ in chunks]
    store = InMemoryVectorStore()
    store.add_documents(chunks, vectors)
    query = [rng.uniform(-1.0, 1.0) for _ in range(16)]
    for paper_id in (None, "P0", "P2"):
        expected = _reference_search(store, query, 10, paper_id=paper_id)
        actual = store.search(query, 10, paper_id=paper_id)
        assert [chunk.chunk_id for chunk, _ in actual] == [
            chunk.chunk_id for chunk, _ in expected
        ]
        assert all(abs(a - e) <= 1e-12 for (_, a), (_, e) in zip(actual, expected))


def test_vector_store_preserves_tie_order_and_zero_scores():
    chunks = [_chunk(f"M001:c{index}", "M001", f"text {index}") for index in range(5)]
    store = InMemoryVectorStore()
    store.add_documents(
        chunks,
        [
            [1.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            [-1.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
        ],
    )
    expected = _reference_search(store, [2.0, 0.0, 0.0], 5)
    actual = store.search([2.0, 0.0, 0.0], 5)
    assert [chunk.chunk_id for chunk, _ in actual] == [
        chunk.chunk_id for chunk, _ in expected
    ] == ["M001:c0", "M001:c1", "M001:c4", "M001:c2", "M001:c3"]
    assert actual[3][1] == 0.0
    assert actual[4][1] == -1.0
    zero_query = store.search([0.0, 0.0, 0.0], 5)
    assert [chunk.chunk_id for chunk, _ in zero_query] == [
        "M001:c0",
        "M001:c1",
        "M001:c2",
        "M001:c3",
        "M001:c4",
    ]
    assert all(score == 0.0 for _, score in zero_query)


def test_vector_store_cache_is_invalidated_on_add_delete_and_reload(tmp_path):
    store = InMemoryVectorStore(tmp_path / "index.json")
    chunks = [
        _chunk("M001:c1", "M001", "one"),
        _chunk("M002:c1", "M002", "two"),
        _chunk("M003:c1", "M003", "three"),
    ]
    store.add_documents(chunks, [[1.0, 0.0], [0.8, 0.2], [0.0, 1.0]])
    query = [1.0, 0.0]
    assert [chunk.chunk_id for chunk, _ in store.search(query, 3)] == [
        "M001:c1",
        "M002:c1",
        "M003:c1",
    ]
    store.add_documents([_chunk("M004:c1", "M004", "four")], [[1.0, 0.0]])
    assert [chunk.chunk_id for chunk, _ in store.search(query, 4)] == [
        "M001:c1",
        "M004:c1",
        "M002:c1",
        "M003:c1",
    ]
    assert store.delete_by_paper_id("M001") == 1
    expected = _reference_search(store, query, 3)
    actual = store.search(query, 3)
    assert [(chunk.chunk_id, score) for chunk, score in actual] == [
        (chunk.chunk_id, score) for chunk, score in expected
    ]
    reloaded = InMemoryVectorStore(tmp_path / "index.json")
    expected_reloaded = _reference_search(reloaded, query, 3)
    actual_reloaded = reloaded.search(query, 3)
    assert [chunk.chunk_id for chunk, _ in actual_reloaded] == [
        chunk.chunk_id for chunk, _ in expected_reloaded
    ]


def test_vector_store_dimension_mismatch_and_mixed_dimensions_stay_compatible():
    chunks = [
        _chunk("M001:c1", "M001", "two dims"),
        _chunk("M001:c2", "M001", "two dims too"),
    ]
    store = InMemoryVectorStore()
    store.add_documents(chunks, [[1.0, 0.0], [0.0, 1.0]])
    hits = store.search([1.0, 0.0, 0.0], 2)
    assert [chunk.chunk_id for chunk, _ in hits] == ["M001:c1", "M001:c2"]
    assert all(score == 0.0 for _, score in hits)

    mixed = InMemoryVectorStore()
    mixed.add_documents(
        [
            _chunk("M001:c1", "M001", "two"),
            _chunk("M001:c2", "M001", "three"),
        ],
        [[1.0, 0.0], [1.0, 0.0, 0.0]],
    )
    mixed_hits = mixed.search([1.0, 0.0], 2)
    assert [(chunk.chunk_id, score) for chunk, score in mixed_hits] == [
        ("M001:c1", 1.0),
        ("M001:c2", 0.0),
    ]


def test_vector_store_pure_python_fallback_matches_reference(monkeypatch):
    monkeypatch.setattr(vector_store_module, "_np", None)
    rng = random.Random(7)
    chunks = [_chunk(f"P{index % 2}:c{index}", f"P{index % 2}", f"text {index}") for index in range(12)]
    vectors = [[rng.uniform(-1.0, 1.0) for _ in range(8)] for _ in chunks]
    store = InMemoryVectorStore()
    store.add_documents(chunks, vectors)
    query = [rng.uniform(-1.0, 1.0) for _ in range(8)]
    expected = _reference_search(store, query, 6)
    actual = store.search(query, 6)
    assert [chunk.chunk_id for chunk, _ in actual] == [
        chunk.chunk_id for chunk, _ in expected
    ]
    assert all(abs(a - e) <= 1e-12 for (_, a), (_, e) in zip(actual, expected))
