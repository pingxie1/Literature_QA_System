"""云端 ApiReranker、持久化 RerankScoreCache 与配置脱敏的单元测试（不访问真实网络）。"""

from __future__ import annotations

import io
import json
from urllib import error

import pytest

from src.config.settings import RerankConfig, load_config
from src.exceptions import ConfigError, DependencyError, RetrievalError
from src.retrieval.rerank_cache import CachingReranker, RerankScoreCache
from src.retrieval.reranker import (
    ApiReranker,
    BaseReranker,
    build_reranker,
    normalize_rerank_url,
    rerank_results,
)
from src.schemas.retrieval import RetrievalResult, SourceType


class _FakeHttpResponse:
    def __init__(self, payload: dict, status: int = 200):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_normalize_rerank_url_handles_base_and_full_path():
    assert normalize_rerank_url("https://api.siliconflow.cn/v1") == "https://api.siliconflow.cn/v1/rerank"
    assert normalize_rerank_url("https://api.siliconflow.cn/v1/") == "https://api.siliconflow.cn/v1/rerank"
    assert normalize_rerank_url("https://api.jina.ai/v1/rerank") == "https://api.jina.ai/v1/rerank"
    assert normalize_rerank_url("https://api.jina.ai/v1/rerank/") == "https://api.jina.ai/v1/rerank"


def test_api_reranker_reorders_by_index_and_supports_output_results():
    captured: list[dict] = []

    def fake_open(req, timeout=30.0):
        captured.append(
            {
                "url": req.full_url,
                "auth": req.get_header("Authorization"),
                "body": json.loads(req.data.decode("utf-8")),
                "timeout": timeout,
            }
        )
        # 故意乱序返回 index，并测试 DashScope 风格 output.results + score 字段
        if len(captured) == 1:
            return _FakeHttpResponse(
                {
                    "results": [
                        {"index": 2, "relevance_score": 0.91},
                        {"index": 0, "relevance_score": 0.12},
                        {"index": 1, "relevance_score": 0.55},
                    ]
                }
            )
        return _FakeHttpResponse(
            {
                "output": {
                    "results": [
                        {"index": 1, "score": 0.8},
                        {"index": 0, "score": 0.3},
                    ]
                }
            }
        )

    secret = "sk-" + "reranktestsecret1234"
    rr = ApiReranker(
        api_key=secret,
        base_url="https://example.invalid/v1",
        model_name="BAAI/bge-reranker-v2-m3",
        timeout_seconds=15.0,
        urlopen_fn=fake_open,
    )
    assert rr.score("q", ["d0", "d1", "d2"]) == pytest.approx([0.12, 0.55, 0.91])
    assert captured[0]["url"] == "https://example.invalid/v1/rerank"
    assert captured[0]["auth"] == f"Bearer {secret}"
    assert captured[0]["body"]["top_n"] == 3
    assert captured[0]["body"]["return_documents"] is False
    assert rr.score("q2", ["a", "b"]) == pytest.approx([0.3, 0.8])
    assert rr.score("q3", []) == []


def test_api_reranker_retries_429_and_500_but_not_401_and_never_leaks_key():
    secret = "sk-" + "neverleakrerankkey99"
    sleeps: list[float] = []
    attempts = {"n": 0}

    def flaky_open(req, timeout=30.0):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise error.HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b"rate limit"))
        if attempts["n"] == 2:
            raise error.HTTPError(req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b"busy"))
        return _FakeHttpResponse({"results": [{"index": 0, "relevance_score": 0.77}]})

    rr = ApiReranker(
        api_key=secret,
        base_url="https://example.invalid/v1",
        model_name="m",
        max_retries=2,
        retry_base_delay=0.5,
        sleep_fn=sleeps.append,
        urlopen_fn=flaky_open,
    )
    assert rr.score("q", ["doc"]) == pytest.approx([0.77])
    assert attempts["n"] == 3
    assert sleeps == [0.5, 1.0]

    # 401 认证失败不应重试，且异常绝不包含密钥
    auth_attempts = {"n": 0}

    def auth_fail(req, timeout=30.0):
        auth_attempts["n"] += 1
        raise error.HTTPError(
            req.full_url, 401, "Unauthorized", {}, io.BytesIO(secret.encode("utf-8"))
        )

    rr_auth = ApiReranker(
        api_key=secret,
        base_url="https://example.invalid/v1",
        model_name="m",
        max_retries=2,
        sleep_fn=sleeps.append,
        urlopen_fn=auth_fail,
    )
    with pytest.raises(RetrievalError, match="HTTP 401") as exc_info:
        rr_auth.score("q", ["doc"])
    assert auth_attempts["n"] == 1
    assert secret not in str(exc_info.value)


def test_api_reranker_rejects_missing_config_and_incomplete_response():
    with pytest.raises(DependencyError, match="RERANK_API_KEY"):
        ApiReranker(api_key=None, base_url="https://example.invalid/v1", model_name="m").validate_config()

    def incomplete_open(req, timeout=30.0):
        return _FakeHttpResponse({"results": [{"index": 0, "relevance_score": 0.5}]})

    rr = ApiReranker(
        api_key="k",
        base_url="https://example.invalid/v1",
        model_name="m",
        urlopen_fn=incomplete_open,
    )
    with pytest.raises(RetrievalError, match="预期 2 个"):
        rr.score("q", ["d0", "d1"])


class _CountingReranker(BaseReranker):
    def __init__(self):
        self.calls = 0
        self.pairs = 0

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.calls += 1
        self.pairs += len(texts)
        return [round(0.1 * (len(t) + len(query)), 4) for t in texts]


def test_rerank_score_cache_persists_across_instances_and_invalidates_on_backend_change(tmp_path):
    cache_file = tmp_path / "rerank_scores.json"
    items = [
        RetrievalResult(
            result_id="vector:c1",
            source_type=SourceType.VECTOR,
            content="first chunk",
            score=0.2,
            paper_id="P001",
            chunk_id="P001:c1",
            metadata={},
        ),
        RetrievalResult(
            result_id="graph:r1",
            source_type=SourceType.GRAPH,
            content="graph edge",
            score=0.9,
            paper_id="P001",
            chunk_id=None,
            metadata={},
        ),
        RetrievalResult(
            result_id="vector:c2",
            source_type=SourceType.VECTOR,
            content="second longer chunk",
            score=0.1,
            paper_id="P001",
            chunk_id="P001:c2",
            metadata={},
        ),
    ]

    inner1 = _CountingReranker()
    cache1 = RerankScoreCache(
        enabled=True,
        path=cache_file,
        model_id="BAAI/bge-reranker-v2-m3",
        backend="api",
        precision="remote",
        max_length=0,
        extra={"endpoint_digest": "aaa111"},
    )
    out1 = rerank_results("what is rag", items, CachingReranker(inner1, cache1))
    assert inner1.calls == 1 and inner1.pairs == 2
    assert cache_file.is_file()
    # 图槽位保持原位且不伪造 rerank_score
    assert out1[1].chunk_id is None
    assert "rerank_score" not in out1[1].metadata

    # 新实例（模拟进程重启）直接命中磁盘缓存，不再调用后端
    inner2 = _CountingReranker()
    cache2 = RerankScoreCache(
        enabled=True,
        path=cache_file,
        model_id="BAAI/bge-reranker-v2-m3",
        backend="api",
        precision="remote",
        max_length=0,
        extra={"endpoint_digest": "aaa111"},
    )
    out2 = rerank_results("what is rag", items, CachingReranker(inner2, cache2))
    assert inner2.calls == 0
    assert cache2.stats.hits == 2
    assert [x.chunk_id for x in out2] == [x.chunk_id for x in out1]
    assert out2[0].metadata["rerank_score"] == out1[0].metadata["rerank_score"]

    # 切换端点摘要必须失效重算，不能串用旧分
    inner3 = _CountingReranker()
    cache3 = RerankScoreCache(
        enabled=True,
        path=cache_file,
        model_id="BAAI/bge-reranker-v2-m3",
        backend="api",
        precision="remote",
        max_length=0,
        extra={"endpoint_digest": "bbb222"},
    )
    rerank_results("what is rag", items, CachingReranker(inner3, cache3))
    assert inner3.calls == 1 and inner3.pairs == 2

    # 缓存文件绝不包含密钥或明文 URL 标记
    raw_text = cache_file.read_text(encoding="utf-8").lower()
    for forbidden in ("authorization", "bearer", "sk-", "https://", "api_key"):
        assert forbidden not in raw_text


def test_rerank_score_cache_handles_corrupt_file_and_eviction(tmp_path):
    cache_file = tmp_path / "corrupt.json"
    cache_file.write_text("{broken json", encoding="utf-8")
    cache = RerankScoreCache(enabled=True, path=cache_file, max_entries=2, model_id="m")
    cache.put_many("q", ["a", "b", "c"], [0.1, 0.2, 0.3])
    assert len(cache) == 2
    reloaded = RerankScoreCache(enabled=True, path=cache_file, max_entries=2, model_id="m")
    found, missing = reloaded.get_many("q", ["a", "b", "c"])
    assert missing == [0]
    assert found[1:] == [0.2, 0.3]


def test_load_config_rerank_env_override_and_redaction(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("retrieval:\n  rerank:\n    enabled: true\n", encoding="utf-8")
    secret = "sk-" + "envreranksecret5678"
    monkeypatch.setenv("RERANK_PROVIDER", "api")
    monkeypatch.setenv("RERANK_BASE_URL", "https://api.siliconflow.cn/v1")
    monkeypatch.setenv("RERANK_MODEL_NAME", "BAAI/bge-reranker-v2-m3")
    monkeypatch.setenv("RERANK_API_KEY", secret)
    monkeypatch.setenv("RERANK_TIMEOUT_SECONDS", "25")
    monkeypatch.setenv("RERANK_CACHE_ENABLED", "true")
    monkeypatch.setenv("RERANK_CACHE_PATH", str(tmp_path / "rr.json"))

    settings = load_config(config_path=cfg, env_path=tmp_path / "missing.env")
    rr_cfg = settings.retrieval.rerank
    assert rr_cfg.provider == "api"
    assert rr_cfg.base_url == "https://api.siliconflow.cn/v1"
    assert rr_cfg.model_name == "BAAI/bge-reranker-v2-m3"
    assert rr_cfg.api_key == secret
    assert rr_cfg.timeout_seconds == 25.0
    assert rr_cfg.cache_enabled is True

    dumped = json.dumps(settings.redacted(), ensure_ascii=False)
    assert secret not in dumped
    assert settings.redacted()["retrieval"]["rerank"]["api_key"] == "***"

    built = build_reranker(rr_cfg, project_root=tmp_path)
    assert isinstance(built, CachingReranker)
    assert isinstance(built.inner, ApiReranker)
    assert built.cache.enabled is True
    assert built.cache.backend == "api"
    assert "endpoint_digest" in built.cache.extra


def test_load_config_rejects_invalid_rerank_provider(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("retrieval:\n  rerank:\n    enabled: true\n", encoding="utf-8")
    monkeypatch.setenv("RERANK_PROVIDER", "bogus")
    with pytest.raises(ConfigError, match="provider"):
        load_config(config_path=cfg, env_path=tmp_path / "missing.env")


@pytest.mark.parametrize("failure,allowed", [
    ("timeout", True), ("offline", True), (408, True), (429, True), (503, True),
    (400, False), (401, False), (403, False), (404, False),
])
def test_transient_only_lazy_fallback(failure, allowed):
    from urllib.error import HTTPError, URLError
    from unittest.mock import Mock
    from src.retrieval.reranker import FallbackReranker

    def offline(*args, **kwargs):
        if failure == "timeout":
            raise TimeoutError
        if failure == "offline":
            raise URLError("offline")
        raise HTTPError("https://example.invalid", failure, "unavailable", {}, None)

    api = ApiReranker(api_key="fixture", base_url="https://example.invalid", model_name="test",
                      max_retries=0, urlopen_fn=offline)
    factory = Mock(return_value=_CountingReranker())
    wrapped = FallbackReranker(api, factory)
    with pytest.raises(RetrievalError):
        api.score("x", ["a"])
    if allowed:
        assert wrapped.score("x", ["a"]) == wrapped.score("x", ["a"])
        factory.assert_called_once()
        assert "本地" in wrapped.last_fallback_reason
    else:
        with pytest.raises(RetrievalError):
            wrapped.score("x", ["a"])
        factory.assert_not_called()
        assert wrapped.last_fallback_reason is None


@pytest.mark.parametrize("k,expected", [(1, 1), (2, 2), (4, 3), (None, 3)])
@pytest.mark.parametrize("fallback", [True, False])
def test_local_cpu_fast_prefix_and_graph_slots(k, expected, fallback):
    from unittest.mock import Mock
    from src.retrieval.reranker import BgeReranker, FallbackReranker, TransientRerankError

    local = BgeReranker(None)
    local.score = Mock(side_effect=lambda q, texts: list(range(len(texts))))
    rr = local
    if fallback:
        primary = Mock()
        primary.score.side_effect = TransientRerankError("offline")
        rr = FallbackReranker(primary, lambda: local)
    items = [RetrievalResult(result_id=str(i), source_type="vector" if i else "graph",
                             content=str(i), score=1, paper_id="P001", chunk_id=str(i) if i else None)
             for i in (1, 0, 2, 3)]
    ranked = rerank_results("q", items, rr, local_fast_candidate_k=k)
    assert len(local.score.call_args.args[1]) == expected
    assert ranked[1] is items[1]
    texts = [x for x in ranked if x.chunk_id]
    assert [x.chunk_id for x in texts] == list("123"[:expected][::-1] + "123"[expected:])
    assert all("rerank_score" not in x.metadata for x in texts[expected:])
    if fallback:
        assert len(primary.score.call_args.args[1]) == 3
    local._model = Mock(target_devices=["cuda:0"])
    rerank_results("q", items, rr, local_fast_candidate_k=1)
    assert len(local.score.call_args.args[1]) == 3


def test_fallback_config_and_cache_separation(monkeypatch, tmp_path):
    from src.retrieval.reranker import BgeReranker, FallbackReranker
    from src.retrieval.rerank_cache import pair_cache_key
    from src.exceptions import ConfigError

    monkeypatch.setenv("RERANK_FALLBACK_TO_LOCAL", "true")
    monkeypatch.setenv("RERANK_LOCAL_FAST_CANDIDATE_K", "15")
    cfg = load_config().retrieval.rerank
    assert cfg.fallback_to_local and cfg.local_fast_candidate_k == 15
    monkeypatch.setenv("RERANK_LOCAL_FAST_CANDIDATE_K", "0")
    with pytest.raises(ConfigError):
        load_config()
    assert not RerankConfig().fallback_to_local
    cfg = RerankConfig(provider="api", model_path="offline", model_name="test", api_key="fixture",
                       base_url="https://example.invalid", max_retries=0,
                       cache_path=str(tmp_path / "scores.json"), fallback_to_local=True)
    rr = build_reranker(cfg)
    assert isinstance(rr, FallbackReranker)
    monkeypatch.setattr(BgeReranker, "load_model", lambda self: None)
    monkeypatch.setattr(BgeReranker, "score", lambda *args: [0.1])
    def fail(*args, **kwargs):
        raise TimeoutError
    rr.primary.inner._urlopen = fail
    assert rr.score("q", ["a"]) == [0.1]
    assert len(rr.primary.cache) == 0
    rr.primary.inner.score = lambda *args: [0.9]
    assert rr.score("q", ["a"]) == [0.9] and rr.last_fallback_reason is None
    keys = {pair_cache_key("q", "a", model_id="m", tokenizer_id=None, max_length=512,
                           precision=p, backend=b, normalize=True)
            for p in ("fp32", "int8") for b in ("api", "flagembedding")}
    assert len(keys) == 4
