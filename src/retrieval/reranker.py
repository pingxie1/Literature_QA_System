"""重排器适配器（本地 BGE reranker / 云端标准 /rerank API）与只重排子块的纯函数。"""

from __future__ import annotations

import hashlib
import json
import math
import socket
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable
from urllib import error, request

from src.exceptions import DependencyError, RetrievalError
from src.paths import PROJECT_ROOT, resolve_project_path
from src.retrieval.index_text import render_context_text
from src.schemas.retrieval import RetrievalResult

if TYPE_CHECKING:
    from src.config.settings import RerankConfig


class BaseReranker(ABC):
    @abstractmethod
    def score(self, query: str, texts: list[str]) -> list[float]:
        """返回与 texts 等长的重排分数。"""


class BgeReranker(BaseReranker):
    """本地 bge-reranker-v2-m3；FlagEmbedding 延迟导入。"""

    def __init__(
        self,
        model_path: str | None,
        *,
        max_length: int = 512,
        batch_size: int = 8,
    ) -> None:
        self.model_path = model_path
        self.max_length = max_length
        self.batch_size = batch_size
        self._model: Any = None

    def load_model(self) -> None:
        if not self.model_path:
            raise DependencyError(
                "retrieval.rerank.enabled=true 但未配置 model_path，拒绝假装重排。"
            )
        path = resolve_project_path(self.model_path)
        if not path.is_dir():
            raise DependencyError(f"重排模型本地目录不存在: {path}")
        try:
            from FlagEmbedding import FlagReranker
        except ImportError as exc:
            raise DependencyError("未安装 FlagEmbedding，无法加载本地 BGE reranker。") from exc
        self._model = FlagReranker(str(path), use_fp16=False)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        if self._model is None:
            self.load_model()
        assert self._model is not None
        raw = self._model.compute_score(
            [[query, text] for text in texts],
            normalize=True,
            max_length=self.max_length,
            batch_size=self.batch_size,
        )
        scalar = _score_to_float(raw)
        if scalar is not None:
            scores = [scalar]
        else:
            scores = []
            for item in raw:
                value = _score_to_float(item)
                if value is None:
                    raise RetrievalError("重排模型返回的分数格式无法识别。")
                scores.append(value)
        if len(scores) != len(texts):
            raise RetrievalError(
                f"重排模型返回 {len(scores)} 个分数，预期 {len(texts)} 个。"
            )
        return scores


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def normalize_rerank_url(base_url: str) -> str:
    """规范化云端 Rerank URL：已以 ``/rerank`` 结尾则原样保留，否则补拼 ``/rerank``。"""

    cleaned = base_url.strip().rstrip("/")
    if not cleaned:
        return ""
    if cleaned.lower().endswith("/rerank"):
        return cleaned
    return f"{cleaned}/rerank"


def _parse_api_rerank_scores(raw: Any, expected_count: int) -> list[float]:
    """解析标准 /rerank 响应（兼容顶层 results、DashScope output.results 与 data）。"""

    if not isinstance(raw, dict):
        raise RetrievalError("云端重排响应不是 JSON 对象。")
    items = raw.get("results")
    if items is None and isinstance(raw.get("output"), dict):
        items = raw["output"].get("results")
    if items is None:
        items = raw.get("data")
    if not isinstance(items, list):
        raise RetrievalError("云端重排响应缺少 results 列表。")

    scores: list[float | None] = [None] * expected_count
    for entry in items:
        if not isinstance(entry, dict):
            raise RetrievalError("云端重排响应条目格式无法识别。")
        idx = entry.get("index")
        if not isinstance(idx, int) or isinstance(idx, bool) or not (0 <= idx < expected_count):
            raise RetrievalError("云端重排响应返回了非法文档索引。")
        if scores[idx] is not None:
            raise RetrievalError("云端重排响应存在重复文档索引。")
        raw_score = entry.get("relevance_score")
        if raw_score is None:
            raw_score = entry.get("score")
        val = _score_to_float(raw_score)
        if val is None or not math.isfinite(val):
            raise RetrievalError("云端重排响应返回了非数值分数。")
        scores[idx] = val

    if any(score is None for score in scores):
        got = sum(score is not None for score in scores)
        raise RetrievalError(
            f"云端重排仅返回 {got} 个分数，预期 {expected_count} 个。"
        )
    return [float(score) for score in scores]  # type: ignore[arg-type]


class ApiReranker(BaseReranker):
    """云端标准 /rerank HTTP 重排器（兼容 SiliconFlow / Jina / 智谱 / Cohere / vLLM 等）。

    绝不在异常或日志中回显 API Key、Authorization 请求头或原始响应体。
    """

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str | None,
        model_name: str | None,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        retry_base_delay: float = 1.0,
        max_documents: int | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        urlopen_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip() or None
        self.base_url = (base_url or "").strip() or None
        self.model_name = (model_name or "").strip() or None
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = max(0, int(max_retries))
        self.retry_base_delay = max(0.0, float(retry_base_delay))
        self.max_documents = max_documents
        self._sleep = sleep_fn
        self._urlopen = urlopen_fn
        self.last_http_status: int | None = None

    @property
    def endpoint_url(self) -> str:
        return normalize_rerank_url(self.base_url or "")

    def validate_config(self) -> None:
        missing = [
            name
            for name, val in (
                ("RERANK_API_KEY", self.api_key),
                ("RERANK_BASE_URL", self.base_url),
                ("RERANK_MODEL_NAME", self.model_name),
            )
            if not val
        ]
        if missing:
            raise DependencyError(
                f"retrieval.rerank.provider=api 但缺少必要配置（{', '.join(missing)}），拒绝假装重排。"
            )
        url = self.endpoint_url
        if not url.lower().startswith(("http://", "https://")):
            raise DependencyError("云端重排 RERANK_BASE_URL 必须以 http:// 或 https:// 开头。")

    def _score_batch(self, query: str, texts: list[str]) -> list[float]:
        payload = {
            "model": self.model_name,
            "query": query,
            "documents": list(texts),
            "top_n": len(texts),
            "return_documents": False,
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
            try:
                with opener(req, timeout=self.timeout_seconds) as response:
                    self.last_http_status = getattr(response, "status", 200)
                    payload_bytes = response.read()
                try:
                    raw = json.loads(payload_bytes.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise RetrievalError("云端重排响应不是合法 JSON。") from exc
                return _parse_api_rerank_scores(raw, len(texts))
            except error.HTTPError as exc:
                self.last_http_status = exc.code
                if exc.code in (401, 403):
                    raise RetrievalError(f"云端重排认证失败（HTTP {exc.code}）。") from None
                if exc.code == 429:
                    last_exc = RetrievalError("云端重排触发限流（HTTP 429）。")
                    retryable = True
                elif exc.code == 408:
                    last_exc = RetrievalError("云端重排请求超时（HTTP 408）。")
                    retryable = True
                elif exc.code >= 500:
                    last_exc = RetrievalError(f"云端重排服务端异常（HTTP {exc.code}）。")
                    retryable = True
                else:
                    raise RetrievalError(f"云端重排拒绝了请求（HTTP {exc.code}）。") from None
            except (socket.timeout, TimeoutError):
                last_exc = RetrievalError(
                    f"云端重排请求超时（>{self.timeout_seconds:g}s）。"
                )
                retryable = True
            except error.URLError as exc:
                if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)):
                    last_exc = RetrievalError(
                        f"云端重排请求超时（>{self.timeout_seconds:g}s）。"
                    )
                else:
                    last_exc = RetrievalError("云端重排网络不可达。")
                retryable = True
            except OSError:
                last_exc = RetrievalError("云端重排连接中断。")
                retryable = True

            if retryable and attempt + 1 < attempts:
                delay = self.retry_base_delay * (2**attempt)
                if delay > 0:
                    self._sleep(delay)
                continue
            break

        assert last_exc is not None
        raise last_exc

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        self.validate_config()
        if self.max_documents is None or len(texts) <= self.max_documents:
            return self._score_batch(query, texts)
        limit = max(1, int(self.max_documents))
        out: list[float] = []
        for start in range(0, len(texts), limit):
            out.extend(self._score_batch(query, texts[start : start + limit]))
        return out


def build_reranker(
    rerank_cfg: RerankConfig,
    *,
    project_root: Path | None = None,
) -> BaseReranker:
    """按配置构造本地或云端重排器，并按 ``cache_enabled`` 包裹持久化分数缓存。"""

    provider = (rerank_cfg.provider or "local").strip().lower()
    if provider == "api":
        inner: BaseReranker = ApiReranker(
            api_key=rerank_cfg.api_key,
            base_url=rerank_cfg.base_url,
            model_name=rerank_cfg.model_name,
            timeout_seconds=rerank_cfg.timeout_seconds,
            max_retries=rerank_cfg.max_retries,
            retry_base_delay=rerank_cfg.retry_base_delay,
        )
        inner.validate_config()
        endpoint_digest = hashlib.sha256(
            inner.endpoint_url.encode("utf-8")
        ).hexdigest()[:16]
        cache_meta = {
            "model_id": rerank_cfg.model_name or "unknown",
            "max_length": 0,
            "precision": "remote",
            "backend": "api",
            "normalize": True,
            "extra": {"endpoint_digest": endpoint_digest},
        }
    elif provider == "local":
        if not rerank_cfg.model_path:
            raise DependencyError(
                "retrieval.rerank.enabled=true 但未配置 model_path，拒绝假装重排。"
            )
        local = BgeReranker(
            rerank_cfg.model_path,
            max_length=rerank_cfg.max_length,
            batch_size=rerank_cfg.batch_size,
        )
        local.load_model()
        inner = local
        cache_meta = {
            "model_id": rerank_cfg.model_path.replace("\\", "/"),
            "max_length": rerank_cfg.max_length,
            "precision": "fp32",
            "backend": "flagembedding",
            "normalize": True,
            "extra": {},
        }
    else:
        raise DependencyError(f"不支持的重排后端: {provider}（仅支持 local 或 api）。")

    if not rerank_cfg.cache_enabled:
        return inner

    from src.retrieval.rerank_cache import CachingReranker, RerankScoreCache

    cache_path = Path(rerank_cfg.cache_path)
    if not cache_path.is_absolute():
        cache_path = (project_root or PROJECT_ROOT) / cache_path
    cache = RerankScoreCache(
        enabled=True,
        path=cache_path,
        max_entries=rerank_cfg.cache_max_entries,
        **cache_meta,
    )
    return CachingReranker(inner, cache)


def render_rerank_text(item: RetrievalResult) -> str:
    """重排输入与索引文本完全同源；不送父块，不送论文标题。"""

    return render_context_text(
        item.metadata,
        item.content,
        block_type=item.metadata.get("block_type"),
        caption=item.metadata.get("caption_text"),
    )


def _score_to_float(value: Any) -> float | None:
    """接受 float / numpy 标量 / 长度 1 的列表（FlagEmbedding 会返回这几种）。"""

    if isinstance(value, (str, bytes, bool)):
        return None
    if isinstance(value, (list, tuple)):
        if len(value) != 1:
            return None
        return _score_to_float(value[0])
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def rerank_results(
    query: str,
    results: list[RetrievalResult],
    reranker: BaseReranker,
) -> list[RetrievalResult]:
    """只重排有 chunk_id 的子块；无 chunk_id 的图谱命中保持原位置与顺序。

    可选缓存必须包在 CachingReranker 中且默认关闭；本函数语义不变。
    未送入重排器的图结果不会产生虚构分数。
    """

    slots = [index for index, item in enumerate(results) if item.chunk_id]
    if not slots:
        return list(results)
    chunk_items = [results[index] for index in slots]
    scores = reranker.score(query, [render_rerank_text(item) for item in chunk_items])
    ranked = sorted(
        zip(scores, range(len(chunk_items)), chunk_items),
        key=lambda entry: (-entry[0], entry[1]),
    )
    merged = list(results)
    for slot, (score, _index, item) in zip(slots, ranked):
        metadata = dict(item.metadata)
        metadata["rerank_score"] = float(score)
        merged[slot] = item.model_copy(update={"metadata": metadata})
    return merged
