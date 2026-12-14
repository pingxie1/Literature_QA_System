"""按配置选择向量后端；不静默把哈希向量冒充语义向量。"""

from __future__ import annotations

from src.config.settings import EmbeddingConfig
from src.embedding.base import BaseEmbedding
from src.embedding.bge_m3 import BGEM3Embedding
from src.embedding.hash_model import DeterministicHashEmbedding
from src.exceptions import ConfigError, DependencyError

def build_embedder(config: EmbeddingConfig) -> BaseEmbedding:
    """``local`` 用 BGE-M3，缺路径/目录/依赖直接失败；``hash`` 仅测试显式使用。"""

    provider = config.provider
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
    raise ConfigError(f"不支持的 embedding.provider: {provider!r}（只能是 local 或 hash）")
