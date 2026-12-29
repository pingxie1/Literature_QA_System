"""按配置选择向量后端；不静默把哈希向量冒充语义向量，不跨空间静默回退。"""

from __future__ import annotations

from pathlib import Path

from src.config.settings import EmbeddingConfig
from src.embedding.api_model import (
    ApiEmbedding,
    FallbackEmbedding,
    embedding_endpoint_digest,
    validate_fallback_compatibility,
)
from src.embedding.base import BaseEmbedding
from src.embedding.bge_m3 import BGEM3Embedding
from src.embedding.hash_model import DeterministicHashEmbedding
from src.embedding.query_cache import CachingEmbedding, EmbeddingQueryCache
from src.exceptions import ConfigError, DependencyError
from src.paths import PROJECT_ROOT


def _with_query_cache(
    inner: BaseEmbedding,
    config: EmbeddingConfig,
    *,
    project_root: Path | None,
    model_id: str,
    backend: str,
    extra: dict[str, object] | None = None,
    cache_path_override: str | None = None,
) -> BaseEmbedding:
    cache_path = Path(cache_path_override or config.cache_path)
    if not cache_path.is_absolute():
        cache_path = (project_root or PROJECT_ROOT) / cache_path
    cache = EmbeddingQueryCache(
        enabled=True,
        model_id=model_id,
        backend=backend,
        normalize=True,
        extra=dict(extra or {}),
        path=cache_path,
        max_entries=config.cache_max_entries,
    )
    return CachingEmbedding(inner, cache)


def build_embedder(
    config: EmbeddingConfig,
    *,
    project_root: Path | None = None,
    use_query_cache: bool = True,
) -> BaseEmbedding:
    """按 ``provider`` 构造向量编码器。

    - ``local``：本地 BGE-M3，缺路径/目录/依赖直接失败；
    - ``api``：云端 OpenAI 兼容 ``/embeddings`` 接口，支持在线查询缓存与同空间安全回退；
    - ``hash``：仅测试显式使用。
    """

    provider = (config.provider or "local").strip().lower()
    if provider == "hash":
        return DeterministicHashEmbedding(config.hash_dimension)
    if provider == "local":
        if not config.model_path:
            raise DependencyError(
                "未配置 embedding.model_path，正式检索拒绝启动；"
                "禁止退回哈希向量。测试请显式使用 provider=hash。"
            )
        embedder = BGEM3Embedding(
            model_path=config.model_path,
            batch_size=config.batch_size,
            max_length=config.max_length,
        )
        embedder.load_model()
        return embedder
    if provider == "api":
        api_embedder = ApiEmbedding(
            api_key=config.api_key,
            base_url=config.base_url,
            model_name=config.model_name,
            batch_size=config.api_batch_size,
            timeout_seconds=config.timeout_seconds,
            max_retries=config.max_retries,
            retry_base_delay=config.retry_base_delay,
            retry_max_delay=config.retry_max_delay,
        )
        api_embedder.validate_config()
        primary: BaseEmbedding = api_embedder
        if use_query_cache and config.cache_enabled:
            primary = _with_query_cache(
                api_embedder,
                config,
                project_root=project_root,
                model_id=config.model_name or "unknown",
                backend="api",
                extra={"endpoint_digest": embedding_endpoint_digest(config.base_url)},
            )
        if config.fallback_to_local:
            validate_fallback_compatibility(config.model_name)
            local_cfg = config.model_copy(deep=True)
            local_cfg.provider = "local"
            local_cfg.fallback_to_local = False

            def _build_local_fallback() -> BaseEmbedding:
                local = build_embedder(
                    local_cfg,
                    project_root=project_root,
                    use_query_cache=False,
                )
                if use_query_cache and config.cache_enabled:
                    path = Path(config.cache_path)
                    local_cache_path = str(
                        path.with_name(path.stem + ".local" + path.suffix)
                    )
                    return _with_query_cache(
                        local,
                        config,
                        project_root=project_root,
                        model_id=(local_cfg.model_path or "local").replace("\\", "/"),
                        backend="local",
                        extra={"max_length": local_cfg.max_length},
                        cache_path_override=local_cache_path,
                    )
                return local

            return FallbackEmbedding(primary, _build_local_fallback)
        return primary
    raise ConfigError(
        f"不支持的 embedding.provider: {provider!r}（只能是 local、api 或 hash）"
    )
