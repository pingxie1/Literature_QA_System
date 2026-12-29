"""读取 YAML 与环境变量。

密钥只从环境变量读取，不写入配置文件，也不出现在 ``redacted`` 视图中。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

from src.exceptions import ConfigError
from src.paths import PROJECT_ROOT
from src.schemas.evidence import (
    DEFAULT_DENYLIST_FIELDS,
    DEFAULT_SOURCE_WHITELIST,
    MIN_QUOTE_CHARS,
    EvidencePolicy,
)


class ProjectConfig(BaseModel):
    name: str = "Literature_QA_System"
    debug: bool = True


class EmbeddingConfig(BaseModel):
    #: local（本地 BGE-M3）| api（云端 OpenAI 兼容 /embeddings）| hash（仅测试显式使用）
    provider: str = "local"
    model_name: str | None = None
    model_path: str | None = None
    #: 云端 Embeddings 接口地址（如 https://api.siliconflow.cn/v1 或完整 .../embeddings）
    base_url: str | None = None
    #: 仅从环境变量 EMBEDDING_API_KEY 读取，不写入 config.yaml 或索引 manifest
    api_key: str | None = None
    batch_size: int = 16
    #: 云端批量编码每批条数（控制单次请求体积与限流）
    api_batch_size: int = 32
    max_length: int = 512
    timeout_seconds: float = 30.0
    max_retries: int = 2
    retry_base_delay: float = 1.0
    retry_max_delay: float = 30.0
    #: 仅同空间模型（如 BAAI/bge-m3）允许云端瞬时失败时回退本地 BGE-M3
    fallback_to_local: bool = False
    #: 在线查询向量持久化缓存（仅作用于在线检索，批量建库不写入）
    cache_enabled: bool = True
    cache_path: str = "storage/cache/embedding_queries.json"
    cache_max_entries: int = 5000
    hash_dimension: int = 64


def validate_thinking(value: str | None) -> str | None:
    if value not in (None, "enabled", "disabled"):
        raise ConfigError("llm.thinking 只能为 null、enabled 或 disabled")
    return value


def validate_reasoning_effort(value: str | None) -> str | None:
    if value not in (None, "low", "high", "max"):
        raise ConfigError("llm.reasoning_effort 只能为 null、low、high 或 max")
    return value


class LLMConfig(BaseModel):
    provider: str = "openai_compatible"
    model_name: str | None = None
    thinking: str | None = None
    _check_thinking = field_validator("thinking")(validate_thinking)
    reasoning_effort: str | None = None
    _check_effort = field_validator("reasoning_effort")(validate_reasoning_effort)
    base_url: str | None = None
    temperature: float = 0.2
    #: 推理模型需要给 reasoning 留额度：2000 会被吃光导致正文为空（S22 实测）
    max_tokens: int = 8000
    #: finish_reason=length 且正文为空时，只再请求一次，额度提高一档
    truncation_retry_max_tokens: int = 12000
    api_key: str | None = None
    timeout_seconds: float = 120.0
    #: 限流 / 超时 / 网络 / 5xx 的最大重试次数（不含首次调用）；认证与格式错误不重试
    max_retries: int = 3
    #: 退避基数（秒）：第 n 次重试等待 base * 2^(n-1)，封顶 retry_max_delay
    retry_base_delay: float = 10.0
    retry_max_delay: float = 60.0


class VectorStoreConfig(BaseModel):
    provider: str | None = None
    persist_directory: str = "storage/vector_db"


class Neo4jConfig(BaseModel):
    uri: str | None = None
    database: str = "neo4j"
    user: str | None = None
    password: str | None = None
    #: Curated 数据集命名空间；真实导入/查询默认 curated_v1
    dataset_id: str = "curated_v1"
    #: Curated 产物目录（相对项目根或绝对路径）
    curated_dir: str = "data/graph/curated/v1"


class ParentContextConfig(BaseModel):
    """FIX-4：子块命中后附随父块上下文，**不覆盖** ``child.content``。

    ``enabled=False`` 时 ``Matched.parent`` 恒为 ``None``，提示词与旧版逐字一致。
    """

    enabled: bool = True
    #: 同一父块被多个子块命中时只渲染一份上下文
    dedup_by_parent: bool = True
    #: 上下文份数上限：超出只丢上下文，**不丢子块**（丢子块等于静默降 top_k）
    max_contexts: int = 6
    #: 父块上下文硬上限，超出按句界截断并留标记
    parent_max_chars: int = 1800


class RerankConfig(BaseModel):
    """重排配置：支持本地 BGE reranker 与云端 Rerank API，可选持久化分数缓存。

    打开时缺少对应后端必备配置直接失败，拒绝假装重排。
    """

    enabled: bool = False
    #: local（本地 FlagEmbedding）| api（云端标准 /rerank HTTP 接口）
    provider: str = "local"
    model_path: str | None = None
    #: 云端 API 模型名（例如 BAAI/bge-reranker-v2-m3）；本地模式仅作元数据展示
    model_name: str | None = None
    #: 云端 Rerank 接口地址（如 https://api.siliconflow.cn/v1 或完整 .../rerank）
    base_url: str | None = None
    #: 仅从环境变量 RERANK_API_KEY 读取，不写入 config.yaml
    api_key: str | None = None
    timeout_seconds: float = 30.0
    max_retries: int = 2
    retry_base_delay: float = 1.0
    candidate_k: int = 30
    fallback_to_local: bool = False
    local_fast_candidate_k: int | None = Field(default=None, gt=0)
    max_length: int = 512
    batch_size: int = 8
    #: 持久化重排分数缓存（键含 query + candidate_text + 模型/精度/后端/端点摘要）
    cache_enabled: bool = True
    cache_path: str = "storage/cache/rerank_scores.json"
    cache_max_entries: int = 5000


class DefinitionChannelConfig(BaseModel):
    enabled: bool = False
    definitions_dir: str = "data/definitions"
    max_slots: int = Field(default=2, ge=0, le=2)
    min_score: float = Field(default=1.0, ge=0)
    include_metrics: bool = True
    use_kg_defined_as: bool = True


class RetrievalConfig(BaseModel):
    definition_channel: DefinitionChannelConfig = Field(default_factory=DefinitionChannelConfig)
    default_mode: str = "hybrid_kg"
    vector_top_k: int = 5
    bm25_top_k: int = 5
    graph_top_k: int = 5
    fusion_method: str = "rrf"
    rrf_k: int = 60
    graph_max_hops: int = 2
    parent_context: ParentContextConfig = Field(default_factory=ParentContextConfig)
    rerank: RerankConfig = Field(default_factory=RerankConfig)


class ChunkingConfig(BaseModel):
    """切块参数。``chunk_size``/``chunk_overlap`` 是 v1 遗留字段，仅 ``split_text`` 使用。"""

    chunk_size: int = 500
    chunk_overlap: int = 100
    #: 子块目标长度（句子级打包，FINAL §5.5）
    child_target: int = 400
    #: 子块下限：低于此值时同实例继续累积
    child_min: int = 180
    #: 子块硬上限，超出按句切、单句超限则退让硬切
    child_max: int = 600
    #: 携带到下一块的尾句最小长度，不足则取末两句
    child_overlap_min_chars: int = 40
    #: 父块目标长度
    parent_target: int = 1200
    #: 父块硬上限（兜 12 万字符的巨型 section）
    parent_max: int = 1800
    #: 父块下限：不足则并入同组上一个父块
    parent_min: int = 300
    #: 低于此长度的块保留原文但不进索引（版式残渣）
    min_indexable_chars: int = 180
    #: 表格/题注等结构化块的入索引下限（短题注常是答案锚）
    min_indexable_chars_structured: int = 60
    #: 正文区短段落按「实质内容」例外入索引的最小长度（S30；仍需完整句与实体锚点）
    substantive_short_min_chars: int = 90


class EvidenceFieldSettings(BaseModel):
    """哪些字段可以作为证据来源（FIX-3）。"""

    source_whitelist: list[str] = Field(
        default_factory=lambda: list(DEFAULT_SOURCE_WHITELIST)
    )
    denylist_fields: list[str] = Field(
        default_factory=lambda: list(DEFAULT_DENYLIST_FIELDS)
    )
    strict_whitelist: bool = False
    min_quote_chars: int = MIN_QUOTE_CHARS


class ProposesSettings(BaseModel):
    """正式抽取使用逐篇核验表。"""

    policy: str = "reviewed"


class AppliedToPolicySettings(BaseModel):
    """FIX-2：``APPLIED_TO`` 必须有方法名与任务名同句共现的证据。"""

    policy: str = "evidence_coupled"  # evidence_coupled | off
    window_chars: int = 400


class ExtractionSettings(BaseModel):
    evidence: EvidenceFieldSettings = Field(default_factory=EvidenceFieldSettings)
    proposes: ProposesSettings = Field(default_factory=ProposesSettings)
    applied_to: AppliedToPolicySettings = Field(default_factory=AppliedToPolicySettings)


class CacheConfig(BaseModel):
    """运行时缓存。LLM 响应缓存与「答案缓存」是两层，这里只开响应层。"""

    llm_responses_enabled: bool = True
    llm_responses_path: str = "storage/cache/llm_responses.json"
    llm_responses_max_entries: int = 500


class BatchConfig(BaseModel):
    """可恢复批处理的硬约束：单次请求预算、串行上限与限流熔断。"""

    #: 单次运行允许消耗的模型 HTTP 尝试次数（按题累加，单题内仍受 llm.max_retries 限制）
    max_requests_per_run: int = 10
    #: 连续多少题出现 429 就停止本次运行，避免持续消耗额度
    max_consecutive_rate_limited: int = 1
    #: 两道真实生成题之间的等待秒数（低峰、串行；0 仅用于离线/mock）
    interval_seconds: float = 60.0
    #: 并发上限：真实生成固定串行，>1 直接拒绝
    max_concurrency: int = 1
    #: 结果落盘位置（已忽略，不进版本库）
    output_path: str = "storage/batch/results.json"


class Settings(BaseModel):
    """运行期配置。``api_key`` 与 ``password`` 只存在于内存。"""

    project: ProjectConfig = Field(default_factory=ProjectConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    vector_store: VectorStoreConfig = Field(default_factory=VectorStoreConfig)
    neo4j: Neo4jConfig = Field(default_factory=Neo4jConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    extraction: ExtractionSettings = Field(default_factory=ExtractionSettings)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    batch: BatchConfig = Field(default_factory=BatchConfig)
    project_root: str = str(PROJECT_ROOT)

    def evidence_policy(self) -> EvidencePolicy:
        """把配置转成 ``is_quotable`` 可直接使用的策略对象。"""

        return EvidencePolicy(
            source_whitelist=list(self.extraction.evidence.source_whitelist),
            denylist_fields=list(self.extraction.evidence.denylist_fields),
            strict_whitelist=self.extraction.evidence.strict_whitelist,
            min_quote_chars=self.extraction.evidence.min_quote_chars,
        )

    def redacted(self) -> dict[str, Any]:
        """可写入日志的视图。"""

        data = self.model_dump()
        data["embedding"]["api_key"] = "***" if self.embedding.api_key else None
        data["llm"]["api_key"] = "***" if self.llm.api_key else None
        data["retrieval"]["rerank"]["api_key"] = (
            "***" if self.retrieval.rerank.api_key else None
        )
        data["neo4j"]["password"] = "***" if self.neo4j.password else None
        data["neo4j"]["user"] = "***" if self.neo4j.user else None
        return data


def _env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _env_bool(name: str) -> bool | None:
    raw = _env(name)
    if raw is None:
        return None
    lowered = raw.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"环境变量 {name} 必须是布尔值（true/false/1/0）")


def load_config(config_path: Path | None = None, env_path: Path | None = None) -> Settings:
    """读取 ``config.yaml``，再用环境变量覆盖连接信息。"""

    root = PROJECT_ROOT
    file_path = config_path or (root / "config.yaml")
    if not file_path.is_file():
        raise ConfigError(f"找不到配置文件: {file_path}")

    dotenv_file = env_path if env_path is not None else root / ".env"
    if dotenv_file.is_file():
        load_dotenv(dotenv_file, override=False)

    raw = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml 顶层必须是映射")

    settings = Settings.model_validate(raw)
    settings.project_root = str(root)

    if uri := _env("NEO4J_URI"):
        settings.neo4j.uri = uri
    if user := _env("NEO4J_USER"):
        settings.neo4j.user = user
    if password := _env("NEO4J_PASSWORD"):
        settings.neo4j.password = password
    if database := _env("NEO4J_DATABASE"):
        settings.neo4j.database = database
    if dataset_id := _env("NEO4J_DATASET_ID"):
        settings.neo4j.dataset_id = dataset_id
    if curated_dir := _env("NEO4J_CURATED_DIR"):
        settings.neo4j.curated_dir = curated_dir

    if model_name := _env("LLM_MODEL_NAME"):
        settings.llm.model_name = model_name
    if thinking := _env("LLM_THINKING"):
        settings.llm.thinking = validate_thinking(thinking)
    if effort := _env("LLM_REASONING_EFFORT"):
        settings.llm.reasoning_effort = validate_reasoning_effort(effort)
    if base_url := _env("LLM_BASE_URL"):
        settings.llm.base_url = base_url
    if api_key := _env("LLM_API_KEY"):
        settings.llm.api_key = api_key

    if embedding_provider := _env("EMBEDDING_PROVIDER"):
        settings.embedding.provider = embedding_provider.lower()
    if embedding_name := _env("EMBEDDING_MODEL_NAME"):
        settings.embedding.model_name = embedding_name
    if embedding_path := _env("EMBEDDING_MODEL_PATH"):
        settings.embedding.model_path = embedding_path
    if embedding_url := _env("EMBEDDING_BASE_URL"):
        settings.embedding.base_url = embedding_url
    if embedding_key := _env("EMBEDDING_API_KEY"):
        settings.embedding.api_key = embedding_key
    if embedding_batch := _env("EMBEDDING_API_BATCH_SIZE"):
        try:
            settings.embedding.api_batch_size = int(embedding_batch)
        except ValueError as exc:
            raise ConfigError("EMBEDDING_API_BATCH_SIZE 必须是正整数") from exc
    if embedding_timeout := _env("EMBEDDING_TIMEOUT_SECONDS"):
        try:
            settings.embedding.timeout_seconds = float(embedding_timeout)
        except ValueError as exc:
            raise ConfigError("EMBEDDING_TIMEOUT_SECONDS 必须是数字") from exc
    if embedding_retries := _env("EMBEDDING_MAX_RETRIES"):
        try:
            settings.embedding.max_retries = int(embedding_retries)
        except ValueError as exc:
            raise ConfigError("EMBEDDING_MAX_RETRIES 必须是非负整数") from exc
    emb_fallback = _env_bool("EMBEDDING_FALLBACK_TO_LOCAL")
    if emb_fallback is not None:
        settings.embedding.fallback_to_local = emb_fallback
    emb_cache_enabled = _env_bool("EMBEDDING_CACHE_ENABLED")
    if emb_cache_enabled is not None:
        settings.embedding.cache_enabled = emb_cache_enabled
    if emb_cache_path := _env("EMBEDDING_CACHE_PATH"):
        settings.embedding.cache_path = emb_cache_path

    if rerank_provider := _env("RERANK_PROVIDER"):
        settings.retrieval.rerank.provider = rerank_provider.lower()
    if rerank_model := _env("RERANK_MODEL_NAME"):
        settings.retrieval.rerank.model_name = rerank_model
    if rerank_url := _env("RERANK_BASE_URL"):
        settings.retrieval.rerank.base_url = rerank_url
    if rerank_key := _env("RERANK_API_KEY"):
        settings.retrieval.rerank.api_key = rerank_key
    if rerank_timeout := _env("RERANK_TIMEOUT_SECONDS"):
        try:
            settings.retrieval.rerank.timeout_seconds = float(rerank_timeout)
        except ValueError as exc:
            raise ConfigError("RERANK_TIMEOUT_SECONDS 必须是数字") from exc
    fallback = _env_bool("RERANK_FALLBACK_TO_LOCAL")
    if fallback is not None:
        settings.retrieval.rerank.fallback_to_local = fallback
    if fast := _env("RERANK_LOCAL_FAST_CANDIDATE_K"):
        try:
            settings.retrieval.rerank.local_fast_candidate_k = int(fast)
        except ValueError as exc:
            raise ConfigError("RERANK_LOCAL_FAST_CANDIDATE_K 必须是正整数") from exc
    rerank_cache_enabled = _env_bool("RERANK_CACHE_ENABLED")
    if rerank_cache_enabled is not None:
        settings.retrieval.rerank.cache_enabled = rerank_cache_enabled
    if rerank_cache_path := _env("RERANK_CACHE_PATH"):
        settings.retrieval.rerank.cache_path = rerank_cache_path

    _validate_ranges(settings)
    return settings


def _validate_ranges(settings: Settings) -> None:
    if settings.chunking.chunk_size <= 0:
        raise ConfigError("chunk_size 必须大于 0")
    if settings.chunking.chunk_overlap < 0:
        raise ConfigError("chunk_overlap 不能为负")
    if settings.chunking.chunk_overlap >= settings.chunking.chunk_size:
        raise ConfigError("chunk_overlap 必须小于 chunk_size")
    chunking = settings.chunking
    if not 0 < chunking.child_target <= chunking.child_max:
        raise ConfigError("child_target 必须落在 (0, child_max]")
    if chunking.child_min < 0:
        raise ConfigError("child_min 不能为负")
    if not 0 < chunking.parent_target <= chunking.parent_max:
        raise ConfigError("parent_target 必须落在 (0, parent_max]")
    if chunking.parent_min < 0:
        raise ConfigError("parent_min 不能为负")
    if chunking.min_indexable_chars < 0:
        raise ConfigError("min_indexable_chars 不能为负")
    if chunking.min_indexable_chars_structured < 0:
        raise ConfigError("min_indexable_chars_structured 不能为负")
    if chunking.substantive_short_min_chars < 0:
        raise ConfigError("substantive_short_min_chars 不能为负")
    if settings.retrieval.default_mode not in {"vector", "hybrid", "hybrid_kg"}:
        raise ConfigError("retrieval.default_mode 非法")
    if settings.retrieval.fusion_method != "rrf":
        raise ConfigError("当前只实现 rrf 融合")
    for name in ("vector_top_k", "bm25_top_k", "graph_top_k"):
        if getattr(settings.retrieval, name) <= 0:
            raise ConfigError(f"{name} 必须大于 0")
    if settings.extraction.proposes.policy != "reviewed":
        raise ConfigError("extraction.proposes.policy 仅支持 reviewed")
    if settings.extraction.applied_to.policy not in {"evidence_coupled", "off"}:
        raise ConfigError("extraction.applied_to.policy 只能是 evidence_coupled 或 off")
    if settings.extraction.evidence.min_quote_chars < 1:
        raise ConfigError("extraction.evidence.min_quote_chars 必须大于 0")
    parent = settings.retrieval.parent_context
    if parent.max_contexts <= 0:
        raise ConfigError("retrieval.parent_context.max_contexts 必须大于 0")
    if parent.parent_max_chars <= 0:
        raise ConfigError("retrieval.parent_context.parent_max_chars 必须大于 0")
    if not settings.llm.timeout_seconds > 0:
        raise ConfigError("llm.timeout_seconds 必须大于 0")
    if settings.llm.max_retries < 0:
        raise ConfigError("llm.max_retries 不能为负")
    if settings.llm.retry_base_delay < 0 or settings.llm.retry_max_delay < settings.llm.retry_base_delay:
        raise ConfigError("llm 退避参数非法（max_delay 必须 >= base_delay）")
    if settings.llm.truncation_retry_max_tokens <= settings.llm.max_tokens:
        raise ConfigError("llm.truncation_retry_max_tokens 必须大于 max_tokens")
    if settings.embedding.provider not in {"local", "api", "hash"}:
        raise ConfigError("embedding.provider 只能是 local、api 或 hash")
    if settings.embedding.hash_dimension <= 0:
        raise ConfigError("embedding.hash_dimension 必须大于 0")
    if settings.embedding.max_length not in {512, 1024}:
        raise ConfigError("embedding.max_length 只能是 512 或 1024")
    if settings.embedding.api_batch_size <= 0:
        raise ConfigError("embedding.api_batch_size 必须大于 0")
    if not settings.embedding.timeout_seconds > 0:
        raise ConfigError("embedding.timeout_seconds 必须大于 0")
    if settings.embedding.max_retries < 0:
        raise ConfigError("embedding.max_retries 不能为负")
    if (
        settings.embedding.retry_base_delay < 0
        or settings.embedding.retry_max_delay < settings.embedding.retry_base_delay
    ):
        raise ConfigError("embedding 退避参数非法（retry_max_delay 必须 >= retry_base_delay）")
    if settings.embedding.cache_max_entries <= 0:
        raise ConfigError("embedding.cache_max_entries 必须大于 0")
    if settings.embedding.provider == "api" and settings.embedding.fallback_to_local:
        from src.embedding.api_model import validate_fallback_compatibility

        validate_fallback_compatibility(settings.embedding.model_name)
    rerank = settings.retrieval.rerank
    if rerank.provider not in {"local", "api"}:
        raise ConfigError("retrieval.rerank.provider 只能是 local 或 api")
    if rerank.local_fast_candidate_k is not None and rerank.local_fast_candidate_k <= 0:
        raise ConfigError("RERANK_LOCAL_FAST_CANDIDATE_K 必须是正整数")
    if rerank.candidate_k <= 0:
        raise ConfigError("retrieval.rerank.candidate_k 必须大于 0")
    if not rerank.timeout_seconds > 0:
        raise ConfigError("retrieval.rerank.timeout_seconds 必须大于 0")
    if rerank.max_retries < 0:
        raise ConfigError("retrieval.rerank.max_retries 不能为负")
    if rerank.retry_base_delay < 0:
        raise ConfigError("retrieval.rerank.retry_base_delay 不能为负")
    if rerank.cache_max_entries <= 0:
        raise ConfigError("retrieval.rerank.cache_max_entries 必须大于 0")
    batch = settings.batch
    if batch.max_requests_per_run <= 0:
        raise ConfigError("batch.max_requests_per_run 必须大于 0")
    if batch.max_consecutive_rate_limited <= 0:
        raise ConfigError("batch.max_consecutive_rate_limited 必须大于 0")
    if batch.interval_seconds < 0:
        raise ConfigError("batch.interval_seconds 不能为负")
    if batch.max_concurrency != 1:
        raise ConfigError("batch.max_concurrency 只支持 1（真实生成必须串行）")


def get_embedding_config() -> dict[str, Any]:
    """返回不含密钥的 Embedding 配置，API 密钥以是否存在的布尔值代替。"""

    config = load_config().embedding.model_dump()
    config["api_key_configured"] = bool(config.pop("api_key", None))
    return config


def get_llm_config() -> dict[str, Any]:
    """返回大模型配置，API 密钥以是否存在的布尔值代替。"""

    config = load_config().llm.model_dump()
    config["api_key_configured"] = bool(config.pop("api_key"))
    return config


def get_neo4j_config() -> dict[str, Any]:
    """返回 Neo4j 配置，不包含用户名和密码明文。"""

    config = load_config().neo4j.model_dump()
    config["user_configured"] = bool(config.pop("user"))
    config["password_configured"] = bool(config.pop("password"))
    return config
