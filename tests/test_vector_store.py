"""二进制快照必须可独立使用，不改写旧 JSON。"""
import json
import subprocess
import sys

import pytest

from src.embedding.vector_store import InMemoryVectorStore, snapshot_paths
from src.schemas.chunk import Chunk

np = pytest.importorskip("numpy")


def _chunks():
    return [Chunk(chunk_id=f"{pid}:c0001", paper_id=pid, block_type="paragraph", content=pid)
            for pid in ("P001", "P002", "P003")]


def test_convert_prefer_binary_and_fallback(tmp_path):
    path = tmp_path / "vector_index.json"
    old = InMemoryVectorStore(path, manifest={"model": "test"})
    old.add_documents(_chunks(), [[1.0, 0.2], [0.3, 1.0], [0, 0]])
    original = path.read_bytes()
    subprocess.run([sys.executable, "-X", "utf8", "scripts/build_vector_index.py",
                    "--convert-from", str(path)], check=True)
    _, meta, data = snapshot_paths(path)
    assert path.read_bytes() == original
    payload = json.loads(meta.read_bytes())
    assert payload["version"] == 3 and "entries" not in payload
    binary = InMemoryVectorStore(path)
    assert binary.format == "npz" and binary.manifest == old.manifest
    assert binary._cache["matrix"].dtype == binary._cache["norms"].dtype == np.float32
    assert [c.chunk_id for c, _ in old.search([1, 0], 3)] == [
        c.chunk_id for c, _ in binary.search([1, 0], 3)]
    assert binary.search([0, 0], 1)[0][1] == 0
    data.unlink()
    assert InMemoryVectorStore(path).format == "json"


def test_binary_only_reuse_delete_and_corruption(tmp_path):
    path = tmp_path / "vector_index.json"
    store = InMemoryVectorStore(path, format="npz", manifest={"model": "test"})
    store.add_documents(_chunks(), [[1, 0], [0, 1], [1, 1]])
    assert not path.exists()
    second = InMemoryVectorStore(tmp_path / "copy.json", format="npz")
    second.reuse_vectors(InMemoryVectorStore(path), _chunks(), {"model": "test"})
    assert second.delete_by_paper_id("P002") == 1
    assert not InMemoryVectorStore(second.persist_path).search([1, 1], 3, paper_id="P002")
    assert second.delete_by_paper_id("P001") == second.delete_by_paper_id("P003") == 1
    assert len(InMemoryVectorStore(second.persist_path)) == 0
    _, meta, data = snapshot_paths(path)
    data.write_bytes(b"broken")
    with pytest.raises(ValueError):
        InMemoryVectorStore(path)
    meta.unlink()
    with pytest.raises(ValueError):
        InMemoryVectorStore(path)
