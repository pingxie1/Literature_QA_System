"""云端 OpenAI 兼容 /embeddings 适配器与同空间安全回退。

绝不在异常或日志中回显 API Key、Authorization 请求头或原始响应体。
"""

from __future__ import annotations

import hashlib
import json
import math
import socket
import threading
import time
from contextvars import ContextVar
from typing import Any, Callable
from urllib import error, request

from src.embedding.base import BaseEmbedding
from src.embedding.bge_m3 import BGE_M3_DIMENSION, _normalize
from src.exceptions import ConfigError, DependencyError, RetrievalError

_BGE_M3_COMPATIBLE_MODELS = frozenset(
    {
        "bge-m3",
        "baai/bge-m3",
        "pro/baai/bge-m3",
    }
)


class TransientEmbeddingError(RetrievalError):
    """重试耗尽的瞬时故障，消息仅由适配器生成，不含密钥或响应体。"""


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def normalize_embeddings_url(base_url: str) -> str:
    """规范化云端 Embeddings URL：已以 ``/embeddings`` 结尾则原样保留，否则补拼。"""

    cleaned = base_url.strip().rstrip("/")
    if not cleaned:
        return ""
    if cleaned.lower().endswith("/embeddings"):
        return cleaned
    return f"{cleaned}/embeddings"


def embedding_endpoint_digest(base_url: str | None) -> str:
    """端点摘要（16 位 hex），避免把原始 URL 或潜在查询参数写入索引/缓存。"""

    url = normalize_embeddings_url(base_url or "")
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def is_bge_m3_compatible(model_name: str | None) -> bool:
    """判断云端模型名是否与本地 BGE-M3 属于同一向量空间。"""

    canonical = (model_name or "").strip().lower()
    return canonical in _BGE_M3_COMPATIBLE_MODELS


def validate_fallback_compatibility(model_name: str | None) -> None:
    """仅允许同向量空间模型开启 ``fallback_to_local``，禁止异构模型静默混算。"""

    if not is_bge_m3_compatible(model_name):
        raise ConfigError(
            "仅同向量空间模型（如 BAAI/bge-m3）允许启用 embedding.fallback_to_local，"
            f"异构模型 {model_name!r} 禁止回退本地 BGE-M3。"
        )


def _parse_api_embeddings(
    raw: Any,
    expected_count: int,
    *,
    expected_dimension: int = 0,
) -> list[list[float]]:
    """解析 OpenAI 兼容 /embeddings 响应并做 L2 归一化与维度一致性校验。"""

    if not isinstance(raw, dict):
        raise RetrievalError("云端向量响应不是 JSON 对象。")
    items = raw.get("data")
    if not isinstance(items, list):
        raise RetrievalError("云端向量响应缺少 data 列表。")

    vectors: list[list[float] | None] = [None] * expected_count
    dim = expected_dimension
    for pos, entry in enumerate(items):
        if not isinstance(entry, dict):
            raise RetrievalError("云端向量响应条目格式无法识别。")
        idx = entry.get("index", pos)
        if not isinstance(idx, int) or isinstance(idx, bool) or not (0 <= idx < expected_count):
            raise RetrievalError("云端向量响应返回了非法文本索引。")
        if vectors[idx] is not None:
            raise RetrievalError("云端向量响应存在重复文本索引。")
        raw_vec = entry.get("embedding")
        if not isinstance(raw_vec, list) or not raw_vec:
            raise RetrievalError("云端向量响应缺少非空 embedding 向量。")
        parsed: list[float] = []
        for value in raw_vec:
            if isinstance(value, (bool, str, bytes)):
                raise RetrievalError("云端向量响应包含非数值元素。")
            try:
                num = float(value)
            except (TypeError, ValueError) as exc:
                raise RetrievalError("云端向量响应包含非数值元素。") from exc
            if not math.isfinite(num):
                raise RetrievalError("云端向量响应包含 NaN 或无穷大元素。")
            parsed.append(num)
        if dim == 0:
            dim = len(parsed)
        elif len(parsed) != dim:
            raise RetrievalError(
                f"云端向量维度不一致：收到 {len(parsed)}，预期 {dim}。"
            )
        vectors[idx] = _normalize(parsed)

    if any(vec is None for vec in vectors):
        got = sum(vec is not None for vec in vectors)
        raise RetrievalError(
            f"云端向量仅返回 {got} 条结果，预期 {expected_count} 条。"
        )
    return [vec for vec in vectors if vec is not None]


def _retry_after_seconds(exc: error.HTTPError, max_delay: float) -> float | None:
    headers = getattr(exc, "headers", None)
    if headers is None:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    try:
        value = float(str(raw).strip())
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return min(value, max_delay)


class ApiEmbedding(BaseEmbedding):
    """云端 OpenAI 兼容 /embeddings 向量适配器（支持 SiliconFlow 等标准端点）。"""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str | None,
        model_name: str | None,
        batch_size: int = 32,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        retry_base_delay: float = 1.0,
        retry_max_delay: float = 30.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        urlopen_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip() or None
        self.base_url = (base_url or "").strip() or None
        self.model_name = (model_name or "").strip() or None
        self.batch_size = max(1, int(batch_size))
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = max(0, int(max_retries))
        self.retry_base_delay = max(0.0, float(retry_base_delay))
        self.retry_max_delay = max(self.retry_base_delay, float(retry_max_delay))
        self._sleep = sleep_fn
        self._urlopen = urlopen_fn
        self._status = ContextVar("embedding_http_status", default=None)
        self.dimension = BGE_M3_DIMENSION if is_bge_m3_compatible(self.model_name) else 0

    @property
    def last_http_status(self) -> int | None:
        return self._status.get()

    @last_http_status.setter
    def last_http_status(self, value: int | None) -> None:
        self._status.set(value)

    @property
    def endpoint_url(self) -> str:
        return normalize_embeddings_url(self.base_url or "")

    def validate_config(self) -> None:
        missing = [
            name
            for name, val in (
                ("EMBEDDING_API_KEY", self.api_key),
                ("EMBEDDING_BASE_URL", self.base_url),
                ("EMBEDDING_MODEL_NAME", self.model_name),
            )
            if not val
        ]
        if missing:
            raise DependencyError(
                f"embedding.provider=api 但缺少必要配置（{', '.join(missing)}），拒绝启动。"
            )
        url = self.endpoint_url
        if not url.lower().startswith(("http://", "https://")):
            raise DependencyError(
                "云端向量 EMBEDDING_BASE_URL 必须以 http:// 或 https:// 开头。"
            )

    def _encode_batch(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": self.model_name,
            "input": list(texts),
            "encoding_format": "float",
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            self.endpoint_url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        opener = self._urlopen or request.build_opener(_NoRedirect()).open
        attempts = self.max_retries + 1
        last_exc: Exception | None = None

        for attempt in range(attempts):
            self.last_http_status = None
            retryable = False
            retry_after: float | None = None
            try:
                with opener(req, timeout=self.timeout_seconds) as response:
                    self.last_http_status = getattr(response, "status", 200)
                    payload_bytes = response.read()
                try:
                    raw = json.loads(payload_bytes.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise RetrievalError("云端向量响应不是合法 JSON。") from exc
                vectors = _parse_api_embeddings(
                    raw,
                    len(texts),
                    expected_dimension=self.dimension,
                )
                if vectors and self.dimension == 0:
                    self.dimension = len(vectors[0])
                return vectors
            except error.HTTPError as exc:
                self.last_http_status = exc.code
                if exc.code in (401, 403):
                    raise RetrievalError(f"云端向量认证失败（HTTP {exc.code}）。") from None
                if exc.code == 429:
                    last_exc = TransientEmbeddingError("云端向量触发限流（HTTP 429）。")
                    retry_after = _retry_after_seconds(exc, self.retry_max_delay)
                    retryable = True
                elif exc.code == 408:
                    last_exc = TransientEmbeddingError("云端向量请求超时（HTTP 408）。")
                    retryable = True
                elif 500 <= exc.code < 600:
                    last_exc = TransientEmbeddingError(f"云端向量服务端异常（HTTP {exc.code}）。")
                    retry_after = _retry_after_seconds(exc, self.retry_max_delay)
                    retryable = True
                else:
                    raise RetrievalError(f"云端向量拒绝了请求（HTTP {exc.code}）。") from None
            except (socket.timeout, TimeoutError):
                last_exc = TransientEmbeddingError(
                    f"云端向量请求超时（>{self.timeout_seconds:g}s）。"
                )
                retryable = True
            except error.URLError as exc:
                if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)):
                    last_exc = TransientEmbeddingError(
                        f"云端向量请求超时（>{self.timeout_seconds:g}s）。"
                    )
                else:
                    last_exc = TransientEmbeddingError("云端向量网络不可达。")
                retryable = True
            except OSError:
                last_exc = TransientEmbeddingError("云端向量连接中断。")
                retryable = True

            if retryable and attempt + 1 < attempts:
                delay = (
                    retry_after
                    if retry_after is not None
                    else min(self.retry_max_delay, self.retry_base_delay * (2**attempt))
                )
                if delay > 0:
                    self._sleep(delay)
                continue
            break

        assert last_exc is not None
        raise last_exc

    def encode(
        self,
        texts: list[str],
        *,
        on_batch: Callable[[int, int], None] | None = None,
    ) -> list[list[float]]:
        if not texts:
            return []
        self.validate_config()
        total = len(texts)
        out: list[list[float]] = []
        for start in range(0, total, self.batch_size):
            batch = texts[start : start + self.batch_size]
            out.extend(self._encode_batch(batch))
            if on_batch is not None:
                on_batch(len(out), total)
        return out


class FallbackEmbedding(BaseEmbedding):
    """同空间安全回退：仅当云端遭遇瞬时故障时，延迟加载本地 BGE-M3 接管。"""

    def __init__(
        self,
        primary: BaseEmbedding,
        fallback_factory: Callable[[], BaseEmbedding],
    ) -> None:
        self.primary = primary
        self._factory = fallback_factory
        self._fallback: BaseEmbedding | None = None
        self._lock = threading.Lock()
        self._reason: ContextVar[str | None] = ContextVar("embedding_fallback", default=None)
        self.dimension = getattr(primary, "dimension", BGE_M3_DIMENSION) or BGE_M3_DIMENSION

    @property
    def last_fallback_reason(self) -> str | None:
        return self._reason.get()

    def encode(self, texts: list[str]) -> list[list[float]]:
        self._reason.set(None)
        if not texts:
            return []
        try:
            vectors = self.primary.encode(texts)
            if vectors and self.dimension == 0:
                self.dimension = len(vectors[0])
            return vectors
        except TransientEmbeddingError as exc:
            self._reason.set(f"{exc} 已切换至本地向量模型。")
        with self._lock:
            if self._fallback is None:
                self._fallback = self._factory()
        vectors = self._fallback.encode(texts)
        if vectors and self.dimension and len(vectors[0]) != self.dimension:
            raise RetrievalError(
                f"回退本地向量维度（{len(vectors[0])}）与主模型维度（{self.dimension}）不一致。"
            )
        return vectors
