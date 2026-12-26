"""LLM 通道：一次调用 = 参数装配 + 请求 + 分类 + 解析 + 状态记录。

边界（只做这些）：不检索、不融合、不做引用校验，也不决定答案是否可信。
所以它返回的是「模型原始文本 + 调用状态」，不是 ``AnswerResult``。

失败必须分类，不能一律 "调用失败"：认证、限流、超时、网络、服务端、响应格式
在重试策略与对外说明上是四件事。密钥只存在于客户端内存里，通道的所有输出
（状态、异常说明、日志）都过一遍脱敏。
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from enum import Enum

from pydantic import BaseModel

from src.config.settings import validate_reasoning_effort, validate_thinking
from src.exceptions import (
    LLMAuthError,
    LLMEmptyResponseError,
    LLMNetworkError,
    LLMNotConfiguredError,
    LLMRateLimitError,
    LLMResponseError,
    LLMServerError,
    LLMTimeoutError,
    LLMTruncatedError,
)
from src.logging_utils import get_logger
from src.generation.llm_client import BaseLLM

logger = get_logger("llm.channel")

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9._\-]{4,}"),
    re.compile(r"(?i)(bearer\s+)\S+"),
    re.compile(r"(?i)(api[_-]?key\s*[:=]\s*)\S+"),
)


class LLMStatus(str, Enum):
    OK = "ok"
    NOT_CONFIGURED = "not_configured"
    AUTH_FAILED = "auth_failed"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    NETWORK_ERROR = "network_error"
    SERVER_ERROR = "server_error"
    RESPONSE_INVALID = "response_invalid"
    EMPTY_RESPONSE = "empty_response"
    TRUNCATED = "truncated"
    UNKNOWN_ERROR = "unknown_error"


#: 只有这些状态允许重试；认证、配置、响应格式重试一百次也一样。
_RETRYABLE = {
    LLMStatus.RATE_LIMITED,
    LLMStatus.TIMEOUT,
    LLMStatus.NETWORK_ERROR,
    LLMStatus.SERVER_ERROR,
}

_STATUS_OF: dict[type[BaseException], LLMStatus] = {
    LLMNotConfiguredError: LLMStatus.NOT_CONFIGURED,
    LLMAuthError: LLMStatus.AUTH_FAILED,
    LLMRateLimitError: LLMStatus.RATE_LIMITED,
    LLMTimeoutError: LLMStatus.TIMEOUT,
    LLMNetworkError: LLMStatus.NETWORK_ERROR,
    LLMServerError: LLMStatus.SERVER_ERROR,
    LLMResponseError: LLMStatus.RESPONSE_INVALID,
    LLMEmptyResponseError: LLMStatus.EMPTY_RESPONSE,
    LLMTruncatedError: LLMStatus.TRUNCATED,
}


def scrub(text: str | None) -> str | None:
    """把可能混进说明文字的密钥形态抹掉。错误信息可以给人看，但不能带凭据。"""

    if not text:
        return text
    cleaned = text
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(
            lambda match: f"{match.group(1) if match.groups() else ''}***",
            cleaned,
        )
    return cleaned


class LLMCallResult(BaseModel):
    status: LLMStatus
    text: str | None = None
    detail: str | None = None
    model_name: str | None = None
    latency_ms: int = 0
    attempts: int = 0
    retryable: bool = False
    max_tokens: int | None = None

    @property
    def ok(self) -> bool:
        return self.status is LLMStatus.OK and bool((self.text or "").strip())

    @property
    def cacheable(self) -> bool:
        """只有「成功且有内容」的响应能进缓存。降级与异常一律不入。"""

        return self.ok


class LLMChannel:
    """把 ``BaseLLM`` 包成带状态与有限重试的通道。"""

    def __init__(
        self,
        client: BaseLLM,
        *,
        model_name: str | None = None,
        thinking: str | None = None,
        reasoning_effort: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2000,
        max_retries: int = 2,
        base_delay: float = 0.5,
        max_delay: float = 4.0,
        truncation_max_tokens: int | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client = client
        self.model_name = model_name or getattr(client, "name", None)
        self.thinking = validate_thinking(
            thinking if thinking is not None else getattr(client, "thinking", None)
        )
        self.temperature = temperature
        self.reasoning_effort = validate_reasoning_effort(
            reasoning_effort if reasoning_effort is not None else getattr(client, "reasoning_effort", None)
        )
        self.max_tokens = max_tokens
        self.max_retries = max(0, max_retries)
        self.base_delay = max(0.0, base_delay)
        self.max_delay = max(0.0, max_delay)
        self.truncation_max_tokens = (
            truncation_max_tokens
            if truncation_max_tokens is not None
            else int(max_tokens * 1.5)
        )
        self._sleep = sleep

    def complete(self, messages: Sequence[dict]) -> LLMCallResult:
        """调用模型。重试只发生在限流 / 超时 / 网络 / 5xx，且次数有上限。"""

        started = time.monotonic()
        detail: str | None = None
        status = LLMStatus.UNKNOWN_ERROR
        attempts = 0
        normal_retries = 0
        truncation_retry_used = False
        current_max_tokens = self.max_tokens
        options: dict[str, object] = {"temperature": self.temperature}
        if self.thinking is not None or getattr(self.client, "thinking", None) is not None:
            options["thinking"] = self.thinking
        if self.reasoning_effort is not None or getattr(self.client, "reasoning_effort", None) is not None:
            options["reasoning_effort"] = self.reasoning_effort
        while True:
            attempts += 1
            try:
                text = self.client.generate(
                    list(messages),
                    max_tokens=current_max_tokens,
                    **options,
                )
                if not isinstance(text, str) or not text.strip():
                    raise LLMEmptyResponseError("模型返回空内容。")
                return LLMCallResult(
                    status=LLMStatus.OK,
                    text=text,
                    model_name=self.model_name,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    attempts=attempts,
                    max_tokens=current_max_tokens,
                )
            except Exception as exc:  # noqa: BLE001 — 分类后转成状态，不向外抛
                status = _classify(exc)
                detail = scrub(str(exc)) or status.value
                logger.warning(
                    "llm call failed status=%s attempt=%s/%s model=%s",
                    status.value,
                    attempts,
                    self.max_retries + 1,
                    self.model_name,
                )
                # 截断且正文为空：只再请求一次，提高一档额度；不走普通退避重试。
                if (
                    status is LLMStatus.TRUNCATED
                    and getattr(exc, "empty", False)
                    and not truncation_retry_used
                    and self.truncation_max_tokens > current_max_tokens
                ):
                    truncation_retry_used = True
                    current_max_tokens = self.truncation_max_tokens
                    continue
                if status not in _RETRYABLE or normal_retries >= self.max_retries:
                    break
                normal_retries += 1
                self._sleep(self._backoff(normal_retries))
        return LLMCallResult(
            status=status,
            detail=detail,
            model_name=self.model_name,
            latency_ms=int((time.monotonic() - started) * 1000),
            attempts=attempts,
            retryable=status in _RETRYABLE,
            max_tokens=current_max_tokens,
        )

    def _backoff(self, attempt: int) -> float:
        return min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))


def _classify(exc: BaseException) -> LLMStatus:
    for kind, status in _STATUS_OF.items():
        if isinstance(exc, kind):
            return status
    return LLMStatus.UNKNOWN_ERROR
