"""S21 安全检查：源码、日志、缓存、异常与运行状态都不许带密钥。

这里不打印密钥，也不把密钥写进断言消息。检查方式是「读进来、只做包含判断」。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from src.config.settings import load_config
from src.exceptions import LLMTimeoutError
from src.generation.llm_cache import LLMResponseCache
from src.generation.llm_channel import LLMChannel, scrub
from src.generation.llm_client import BaseLLM, OpenAICompatibleLLM
from src.paths import PROJECT_ROOT

_KEY_PATTERN = re.compile(r"sk-[A-Za-z0-9]{16,}")
_SCAN_SUFFIXES = {".py", ".yaml", ".yml", ".md", ".toml", ".ini"}
_SCAN_DIRS = ["src", "scripts", "docs", "tests", "app.py", "config.yaml", "README.md"]
_SKIP_PARTS = {"__pycache__", ".pytest_cache"}


def _repo_texts() -> list[tuple[Path, str]]:
    texts: list[tuple[Path, str]] = []
    for entry in _SCAN_DIRS:
        path = PROJECT_ROOT / entry
        if path.is_file():
            texts.append((path, path.read_text(encoding="utf-8", errors="ignore")))
            continue
        if not path.is_dir():
            continue
        for file in path.rglob("*"):
            if not file.is_file() or file.suffix not in _SCAN_SUFFIXES:
                continue
            if _SKIP_PARTS & set(file.parts):
                continue
            texts.append((file, file.read_text(encoding="utf-8", errors="ignore")))
    return texts


def _env_key() -> str | None:
    path = PROJECT_ROOT / ".env"
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.strip().startswith("LLM_API_KEY="):
            value = line.split("=", 1)[1].strip()
            return value or None
    return None


def test_no_hardcoded_key_in_sources():
    hits = [str(path) for path, text in _repo_texts() if _KEY_PATTERN.search(text)]
    assert hits == [], f"源码中出现疑似硬编码密钥: {hits}"


def test_env_key_never_appears_in_repository_files():
    key = _env_key()
    if not key:
        pytest.skip("未配置 LLM_API_KEY，跳过「密钥泄漏到仓库」检查")
    leaks = [str(path) for path, text in _repo_texts() if key in text]
    assert leaks == [], f"密钥出现在以下文件中: {leaks}"


def test_config_never_contains_key():
    dumped = str(load_config().redacted())
    assert "api_key" in dumped  # 只保留「是否配置」的痕迹
    key = _env_key()
    if key:
        assert key not in dumped


def test_logs_do_not_contain_key(caplog):
    secret = "sk-" + "fakefakefakefake"  # 运行时拼接，避免本文件自己被判为硬编码
    client = OpenAICompatibleLLM(api_key=secret, base_url="http://127.0.0.1:9", model_name="m")
    client.timeout_seconds = 0.3
    channel = LLMChannel(client, model_name="m", max_retries=0)
    with caplog.at_level(logging.DEBUG):
        result = channel.complete([{"role": "user", "content": "hi"}])
    assert result.status.value != "ok"
    assert secret not in caplog.text
    assert secret not in (result.detail or "")


def test_cache_never_contains_key_or_auth_headers(tmp_path):
    path = tmp_path / "c.json"
    cache = LLMResponseCache(path)
    cache.put("k", "answer", model_name="m", prompt_version="v")
    blob = path.read_text(encoding="utf-8").lower()
    for marker in ("authorization", "bearer", "sk-", "api_key"):
        assert marker not in blob


def test_failure_reason_is_scrubbed_end_to_end(tmp_path):
    class _LeakyLLM(BaseLLM):
        name = "leaky"

        def generate(self, messages, **kwargs):
            del messages, kwargs
            raise LLMTimeoutError("请求头 Authorization: Bearer " + "sk-" + "live0123456789abcdef" + " 超时")

    from src.pipeline.qa_pipeline import build_runtime

    settings = load_config()
    settings.llm.max_retries = 0
    settings.embedding.provider = "hash"
    settings.retrieval.rerank.enabled = False
    pipeline = build_runtime(
        settings=settings,
        llm=_LeakyLLM(),
        cache=LLMResponseCache(tmp_path / "c.json"),
    )
    answer = pipeline.answer_question("DPR 用了什么数据集？", mode="vector", top_k=3)
    text = f"{answer.notice} {answer.runtime.failure_reason if answer.runtime else ''}"
    assert "live0123456789abcdef" not in text
    assert "***" in text


def test_scrub_helper_covers_common_shapes():
    assert "aaaaaaaaaaaa" not in scrub("key " + "sk-" + "aaaaaaaaaaaa")
    assert "topsecret" not in scrub("Authorization: Bearer topsecret")
    assert "topsecret" not in scrub("API_KEY=topsecret")
