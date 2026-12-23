"""V2 使用独立版本，不能改变 K1 实际读取的块。"""
from src.chunking.store import load_artifacts, active_version
from src.config.settings import load_config
from src.pipeline.qa_pipeline import _load_or_build_chunks

VERSION = "v3_s30_pages_p020"


def test_v2_preserves_active_chunks_and_runtime():
    assert active_version() == "v3_s30_pages"
    old = load_artifacts("v3_s30_pages")
    new = load_artifacts(VERSION)
    assert new[2]["papers"] == 20
    for before, after in zip(old[:2], new[:2]):
        assert before == [c for c in after if c.paper_id != "P020"]
        assert all(c.page for c in after if c.paper_id == "P020")
    assert _load_or_build_chunks(load_config()) == old[:2]
