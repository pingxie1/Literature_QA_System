"""测试级隔离：所有 LLM 响应缓存落到临时目录。

不隔离的后果很实在：测试里的确定性替身会把「假模型回答」写进
``storage/cache/llm_responses.json``，键里带着真实的 `glm-4.7-flash`，
之后一次真实问答就会命中这些假答案。所以测试一律不碰正式缓存文件。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.generation.llm_cache import LLMResponseCache

_REAL_CACHE_DIR = (Path("storage") / "cache").as_posix()


@pytest.fixture(autouse=True)
def isolate_llm_cache(tmp_path, monkeypatch):
    original = LLMResponseCache.__init__
    counter = {"n": 0}

    def patched(self, path=None, **kwargs):
        resolved = str(path or "").replace("\\", "/")
        if not resolved or _REAL_CACHE_DIR in resolved:
            counter["n"] += 1
            path = tmp_path / f"isolated_cache_{counter['n']}.json"
        original(self, path, **kwargs)

    monkeypatch.setattr(LLMResponseCache, "__init__", patched)
    yield
