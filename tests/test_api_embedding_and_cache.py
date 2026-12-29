"""云端 Embedding 适配器、查询缓存、隔离索引路径与安全回退单测（全离线）。"""

from __future__ import annotations

import io
import json
import math
import socket
import threading
from pathlib import Path
from urllib import error

import pytest

import src.pipeline.qa_pipeline as qa_pipeline_mod
from src.chunking.store import active_version, load_artifacts
from src.config.settings import EmbeddingConfig, get_embedding_config, load_config
from src.embedding.api_model import (
    ApiEmbedding,
    FallbackEmbedding,
    TransientEmbeddingError,
    embedding_endpoint_digest,
    is_bge_m3_compatible,
    normalize_embeddings_url,
    validate_fallback_compatibility,
)
from src.embedding.base import BaseEmbedding
from src.embedding.factory import build_embedder
from src.embedding.query_cache import CachingEmbedding, EmbeddingQueryCache
from src.embedding.vector_store import (
    InMemoryVectorStore,
    build_index_manifest,
    embedding_manifest_identity,
)
from src.exceptions import ConfigError, CorpusNotReadyError, DependencyError, RetrievalError
from src.paths import vector_index_path
from src.retrieval.index_text import filter_indexable, render_index_text
from src.schemas.chunk import Chunk


class _FakeHTTPResponse:
    def __init__(self, payload: dict | bytes, status: int = 200) -> None:
        self._bytes = (
            payload
            if isinstance(payload, bytes)
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        self.status = status

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args) -> None:
        return None


def _http_error(code: int, body: str = "secret-body", headers: dict | None = None) -> error.HTTPError:
    return error.HTTPError(
        url="https://api.siliconflow.cn/v1/embeddings",
        code=code,
        msg="err",
        hdrs=headers or {},
        fp=io.BytesIO(body.encode("utf-8")),
    )


def test_normalize_url_and_bge_m3_compatibility():
    assert normalize_embeddings_url("https://api.siliconflow.cn/v1") == "https://api.siliconflow.cn/v1/embeddings"
    assert normalize_embeddings_url("https://api.siliconflow.cn/v1/") == "https://api.siliconflow.cn/v1/embeddings"
    assert (
        normalize_embeddings_url("https://api.siliconflow.cn/v1/embeddings")
        == "https://api.siliconflow.cn/v1/embeddings"
    )
    assert embedding_endpoint_digest("https://api.siliconflow.cn/v1") == embedding_endpoint_digest(
        "https://api.siliconflow.cn/v1/embeddings"
    )
    assert is_bge_m3_compatible("BAAI/bge-m3")
    assert is_bge_m3_compatible("bge-m3")
    assert is_bge_m3_compatible("Pro/BAAI/bge-m3")
    assert not is_bge_m3_compatible("Qwen/Qwen3-Embedding-8B")
    assert not is_bge_m3_compatible("text-embedding-3-large")
    with pytest.raises(ConfigError, match="同向量空间"):
        validate_fallback_compatibility("Qwen/Qwen3-Embedding-8B")


def test_api_embedding_batches_reorders_and_normalizes():
    seen_batches: list[list[str]] = []

    def fake_open(req, timeout=30.0):
        body = json.loads(req.data.decode("utf-8"))
        assert body["model"] == "BAAI/bge-m3"
        assert req.headers["Authorization"] == "Bearer test-secret-token"
        inputs = body["input"]
        seen_batches.append(list(inputs))
        # 故意倒序返回 index，验证按 index 还原
        data = []
        for idx in reversed(range(len(inputs))):
            vec = [3.0, 4.0] if idx % 2 == 0 else [0.0, 5.0]
            data.append({"index": idx, "embedding": vec})
        return _FakeHTTPResponse({"data": data})

    embedder = ApiEmbedding(
        api_key="test-secret-token",
        base_url="https://api.siliconflow.cn/v1",
        model_name="BAAI/bge-m3",
        batch_size=2,
        urlopen_fn=fake_open,
    )
    embedder.dimension = 0
    progress: list[tuple[int, int]] = []
    vectors = embedder.encode(["a", "b", "c"], on_batch=lambda d, t: progress.append((d, t)))
    assert seen_batches == [["a", "b"], ["c"]]
    assert progress == [(2, 3), (3, 3)]
    assert embedder.dimension == 2
    assert len(vectors) == 3
    assert math.isclose(vectors[0][0], 0.6, rel_tol=1e-9)
    assert math.isclose(vectors[0][1], 0.8, rel_tol=1e-9)
    assert math.isclose(vectors[1][0], 0.0, abs_tol=1e-9)
    assert math.isclose(vectors[1][1], 1.0, rel_tol=1e-9)
    assert math.isclose(vectors[2][0], 0.6, rel_tol=1e-9)


def test_api_embedding_retries_transient_errors_and_never_leaks_secret():
    secret = "sk-" + "secretkeyvalue123456789"
    sleeps: list[float] = []
    calls = {"n": 0}

    def fake_open(req, timeout=30.0):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _http_error(429, body=f"leak {secret}", headers={"Retry-After": "1.5"})
        if calls["n"] == 2:
            raise socket.timeout("timed out")
        return _FakeHTTPResponse({"data": [{"index": 0, "embedding": [1.0, 0.0]}]})

    embedder = ApiEmbedding(
        api_key=secret,
        base_url="https://api.siliconflow.cn/v1",
        model_name="BAAI/bge-m3",
        max_retries=2,
        retry_base_delay=0.5,
        sleep_fn=sleeps.append,
        urlopen_fn=fake_open,
    )
    embedder.dimension = 0
    out = embedder.encode(["hello"])
    assert len(out) == 1
    assert sleeps == [1.5, 1.0]

    # 认证错误 401 不重试、不回显密钥和响应体
    auth_calls = {"n": 0}

    def fake_auth_fail(req, timeout=30.0):
        auth_calls["n"] += 1
        raise _http_error(401, body=f"Bearer {secret} invalid")

    auth_embedder = ApiEmbedding(
        api_key=secret,
        base_url="https://api.siliconflow.cn/v1",
        model_name="BAAI/bge-m3",
        max_retries=2,
        sleep_fn=lambda _: None,
        urlopen_fn=fake_auth_fail,
    )
    with pytest.raises(RetrievalError) as exc_info:
        auth_embedder.encode(["hello"])
    assert auth_calls["n"] == 1
    assert secret not in str(exc_info.value)
    assert "invalid" not in str(exc_info.value)


def test_manifest_whitelist_preserves_local_compat_and_blocks_secret_leak():
    secret = "sk-" + "neverwritetomanifest9999"
    local_cfg = EmbeddingConfig(
        provider="local",
        model_name="bge-m3",
        model_path="models/embedding/bge-m3",
        api_key=secret,
        timeout_seconds=99.0,
    )
    local_id = embedding_manifest_identity(local_cfg)
    assert local_id == {
        "provider": "local",
        "model_name": "bge-m3",
        "model_path": "models/embedding/bge-m3",
        "batch_size": 16,
        "max_length": 512,
        "hash_dimension": 64,
    }
    assert secret not in json.dumps(local_id)

    api_cfg_a = EmbeddingConfig(
        provider="api",
        model_name="BAAI/bge-m3",
        base_url="https://api.siliconflow.cn/v1",
        api_key=secret,
        timeout_seconds=10.0,
        max_retries=1,
        api_batch_size=16,
        fallback_to_local=False,
    )
    api_cfg_b = EmbeddingConfig(
        provider="api",
        model_name="BAAI/bge-m3",
        base_url="https://api.siliconflow.cn/v1/embeddings",
        api_key="different-key",
        timeout_seconds=60.0,
        max_retries=5,
        api_batch_size=64,
        fallback_to_local=True,
    )
    id_a = embedding_manifest_identity(api_cfg_a)
    id_b = embedding_manifest_identity(api_cfg_b)
    assert id_a == id_b
    assert set(id_a.keys()) == {"provider", "model_name", "endpoint_digest"}
    blob = json.dumps(id_a)
    assert secret not in blob
    assert "siliconflow" not in blob

    chunk = Chunk(
        chunk_id="P001:c1",
        paper_id="P001",
        content="test",
        section="S",
        page=1,
        block_type="paragraph",
    )
    manifest = build_index_manifest(api_cfg_a.model_dump(), [chunk], ["test"])
    assert manifest["embedding"] == id_a
    assert secret not in json.dumps(manifest)


def test_vector_index_paths_are_isolated_by_model_and_endpoint(tmp_path):
    local_cfg = EmbeddingConfig(provider="local", model_name="bge-m3", model_path="models/embedding/bge-m3")
    api_bge = EmbeddingConfig(
        provider="api",
        model_name="BAAI/bge-m3",
        base_url="https://api.siliconflow.cn/v1",
    )
    api_qwen = EmbeddingConfig(
        provider="api",
        model_name="Qwen/Qwen3-Embedding-8B",
        base_url="https://api.siliconflow.cn/v1",
    )
    local_path = vector_index_path("v3_s30_pages_p020", local_cfg, base_dir=tmp_path)
    bge_path = vector_index_path("v3_s30_pages_p020", api_bge, base_dir=tmp_path)
    qwen_path = vector_index_path("v3_s30_pages_p020", api_qwen, base_dir=tmp_path)

    assert local_path == tmp_path / "indexes" / "v3_s30_pages_p020" / "vector_index.json"
    assert bge_path is not None and bge_path != local_path
    assert "api_baai_bge-m3_" in str(bge_path)
    assert qwen_path is not None and qwen_path != bge_path
    assert "api_qwen_qwen3-embedding-8b_" in str(qwen_path)


def test_query_cache_persists_hits_and_never_stores_secrets(tmp_path):
    class _CountingEmbedder(BaseEmbedding):
        dimension = 3

        def __init__(self) -> None:
            self.calls: list[list[str]] = []

        def encode(self, texts: list[str]) -> list[list[float]]:
            self.calls.append(list(texts))
            return [[float(len(t)), 1.0, 0.0] for t in texts]

    cache_file = tmp_path / "embedding_queries.json"
    inner = _CountingEmbedder()
    cache = EmbeddingQueryCache(
        enabled=True,
        model_id="BAAI/bge-m3",
        backend="api",
        extra={"endpoint_digest": embedding_endpoint_digest("https://api.siliconflow.cn/v1")},
        path=cache_file,
        max_entries=2,
    )
    wrapped = CachingEmbedding(inner, cache)
    v1 = wrapped.encode(["DPR retriever"])
    v2 = wrapped.encode(["DPR retriever"])
    assert v1 == v2
    assert len(inner.calls) == 1
    assert cache.stats.hits == 1 and cache.stats.misses == 1

    # 新实例重载同一缓存文件直接命中
    inner2 = _CountingEmbedder()
    cache2 = EmbeddingQueryCache(
        enabled=True,
        model_id="BAAI/bge-m3",
        backend="api",
        extra={"endpoint_digest": embedding_endpoint_digest("https://api.siliconflow.cn/v1")},
        path=cache_file,
        max_entries=2,
    )
    wrapped2 = CachingEmbedding(inner2, cache2)
    assert wrapped2.encode(["DPR retriever"]) == v1
    assert inner2.calls == []

    # 超过 max_entries 触发 FIFO 淘汰
    wrapped2.encode(["q2", "q3"])
    assert len(cache2) == 2

    raw_text = cache_file.read_text(encoding="utf-8").lower()
    for forbidden in ("authorization", "bearer", "api_key", "siliconflow"):
        assert forbidden not in raw_text


def test_fallback_embedding_only_on_transient_and_isolated_per_thread():
    class _FlakyPrimary(BaseEmbedding):
        dimension = 3

        def __init__(self) -> None:
            self.fail_mode: str | None = None

        def encode(self, texts: list[str]) -> list[list[float]]:
            if self.fail_mode == "transient":
                raise TransientEmbeddingError("云端向量触发限流（HTTP 429）。")
            if self.fail_mode == "auth":
                raise RetrievalError("云端向量认证失败（HTTP 401）。")
            return [[1.0, 0.0, 0.0] for _ in texts]

    class _LocalStub(BaseEmbedding):
        dimension = 3

        def __init__(self) -> None:
            self.calls = 0

        def encode(self, texts: list[str]) -> list[list[float]]:
            self.calls += 1
            return [[0.0, 1.0, 0.0] for _ in texts]

    primary = _FlakyPrimary()
    local_stub = _LocalStub()
    built = {"n": 0}

    def factory():
        built["n"] += 1
        return local_stub

    fb = FallbackEmbedding(primary, factory)
    # 正常走主后端时不加载本地
    assert fb.encode(["q1"]) == [[1.0, 0.0, 0.0]]
    assert built["n"] == 0
    assert fb.last_fallback_reason is None

    # 瞬时故障触发回退并记录原因
    primary.fail_mode = "transient"
    assert fb.encode(["q2"]) == [[0.0, 1.0, 0.0]]
    assert built["n"] == 1
    assert "429" in (fb.last_fallback_reason or "")

    # 并发线程隔离：另一线程走正常分支不会看到降级原因
    other_reason = {}

    def worker():
        primary.fail_mode = None
        fb.encode(["q3"])
        other_reason["value"] = fb.last_fallback_reason

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert other_reason["value"] is None
    assert "429" in (fb.last_fallback_reason or "")

    # 非瞬时认证错误不回退
    primary.fail_mode = "auth"
    with pytest.raises(RetrievalError, match="401"):
        fb.encode(["q4"])


def test_env_loading_redaction_and_heterogeneous_fallback_rejection(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(Path("config.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    secret = "sk-" + "envembeddingsecret123456"

    monkeypatch.setenv("EMBEDDING_PROVIDER", "api")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "https://api.siliconflow.cn/v1")
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "BAAI/bge-m3")
    monkeypatch.setenv("EMBEDDING_API_KEY", secret)
    monkeypatch.setenv("EMBEDDING_API_BATCH_SIZE", "24")
    monkeypatch.setenv("EMBEDDING_TIMEOUT_SECONDS", "15")
    monkeypatch.setenv("EMBEDDING_FALLBACK_TO_LOCAL", "true")
    monkeypatch.setenv("EMBEDDING_CACHE_ENABLED", "true")

    settings = load_config(config_path=cfg_file, env_path=tmp_path / "missing.env")
    assert settings.embedding.provider == "api"
    assert settings.embedding.model_name == "BAAI/bge-m3"
    assert settings.embedding.api_batch_size == 24
    assert settings.embedding.timeout_seconds == 15.0
    assert settings.embedding.fallback_to_local is True
    assert secret not in json.dumps(settings.redacted(), ensure_ascii=False)
    assert settings.redacted()["embedding"]["api_key"] == "***"

    # get_embedding_config 同样不暴露明文 key
    monkeypatch.setattr("src.config.settings.load_config", lambda: settings)
    emb_view = get_embedding_config()
    assert "api_key" not in emb_view
    assert emb_view["api_key_configured"] is True

    # 异构模型开启 fallback_to_local 在配置校验即拒绝
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "Qwen/Qwen3-Embedding-8B")
    with pytest.raises(ConfigError, match="同向量空间"):
        load_config(config_path=cfg_file, env_path=tmp_path / "missing.env")

    # build_embedder 缺少 key 时拒绝启动
    with pytest.raises(DependencyError, match="EMBEDDING_API_KEY"):
        build_embedder(
            EmbeddingConfig(
                provider="api",
                model_name="BAAI/bge-m3",
                base_url="https://api.siliconflow.cn/v1",
                api_key=None,
            )
        )


def test_backbone_refuses_silent_online_reindex_and_loads_persisted_api_index(tmp_path, monkeypatch):
    class _SpyApiEmbedder(BaseEmbedding):
        dimension = 4

        def __init__(self) -> None:
            self.encode_calls = 0

        def encode(self, texts: list[str]) -> list[list[float]]:
            self.encode_calls += 1
            return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    spy = _SpyApiEmbedder()
    monkeypatch.setattr(qa_pipeline_mod, "VECTOR_DB_DIR", tmp_path)
    monkeypatch.setattr(qa_pipeline_mod, "build_embedder", lambda *a, **kw: spy)

    settings = load_config()
    settings.embedding.provider = "api"
    settings.embedding.model_name = "BAAI/bge-m3"
    settings.embedding.base_url = "https://api.siliconflow.cn/v1"
    settings.embedding.api_key = "fixture-key"
    settings.embedding.fallback_to_local = False
    settings.retrieval.rerank.enabled = False
    settings.neo4j.uri = "mock://offline"
    settings.neo4j.user = None
    settings.neo4j.password = None

    # 1. 索引缺失时，必须直接报 CorpusNotReadyError，绝不在线全量 encode
    with pytest.raises(CorpusNotReadyError, match="禁止启动时在线全量重编码"):
        qa_pipeline_mod.build_shared_backbone(settings)
    assert spy.encode_calls == 0

    # 2. 在隔离路径写入匹配 manifest 的 NPZ 索引后，build_shared_backbone 直接加载且 0 次调用 encode
    version = active_version()
    children, _parents, _report = load_artifacts(version)
    chunks = filter_indexable(children)
    index_texts = [render_index_text(c) for c in chunks]
    target = vector_index_path(version, settings.embedding, base_dir=tmp_path)
    assert target is not None
    target.parent.mkdir(parents=True, exist_ok=True)
    store = InMemoryVectorStore()
    store.manifest = build_index_manifest(settings.embedding, chunks, index_texts)
    store.add_documents(chunks, [[1.0, 0.0, 0.0, 0.0] for _ in chunks])
    store.save(target, "npz")

    backbone = qa_pipeline_mod.build_shared_backbone(settings)
    assert spy.encode_calls == 0
    assert len(backbone.vector_searcher.store) == len(chunks)
