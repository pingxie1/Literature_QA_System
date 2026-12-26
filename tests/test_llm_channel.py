"""S21-A：LLM 通道的状态分类、有限重试与脱敏。"""

from __future__ import annotations

import io
import json

import pytest

from src.exceptions import (
    DependencyError,
    GenerationError,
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
from src.generation.llm_channel import LLMChannel, LLMStatus, scrub
from src.generation.llm_client import (
    BaseLLM,
    OpenAICompatibleLLM,
    _empty_hint,
    _http_error,
    _parse_response,
)

MESSAGES = [{"role": "user", "content": "问题：DPR 用了什么数据集？"}]


@pytest.mark.parametrize("thinking", [None, "enabled", "disabled"])
def test_thinking_in_request_and_channel_override(monkeypatch, thinking):
    bodies = []

    def send(req, timeout):
        bodies.append(json.loads(req.data))
        return io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')

    monkeypatch.setattr("src.generation.llm_client.request.urlopen", send)
    client = OpenAICompatibleLLM(api_key="fixture", base_url="https://example.invalid",
                                 model_name="glm-5.3-flash", thinking=thinking)
    assert LLMChannel(client).complete(MESSAGES).ok
    if thinking is None:
        assert "thinking" not in bodies[0]
    else:
        assert bodies[0]["thinking"] == {"type": thinking}
    override = "enabled" if thinking != "enabled" else "disabled"
    channel = LLMChannel(client, thinking=override)
    assert channel.complete(MESSAGES).ok
    assert bodies[1]["thinking"] == {"type": override}
    channel.thinking = None
    assert channel.complete(MESSAGES).ok
    assert "thinking" not in bodies[2]


@pytest.mark.parametrize("effort", [None, "low", "high", "max"])
def test_reasoning_effort_payload(monkeypatch, effort):
    bodies = []

    def send(req, timeout):
        bodies.append(json.loads(req.data))
        return io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}],'
                          b'"usage":{"completion_tokens_details":{"reasoning_tokens":13}}}')

    monkeypatch.setattr("src.generation.llm_client.request.urlopen", send)
    client = OpenAICompatibleLLM(api_key="fixture", base_url="https://example.invalid",
                                 model_name="glm-5.3-flash", reasoning_effort=effort)
    channel = LLMChannel(client)
    assert channel.complete(MESSAGES).ok
    assert ("reasoning_effort" in bodies[0]) == (effort is not None)
    assert bodies[0].get("reasoning_effort") == effort and "thinking" not in bodies[0]
    assert client.last_usage["reasoning_tokens"] == 13
    channel.reasoning_effort = "max"
    assert channel.complete(MESSAGES).ok and bodies[1]["reasoning_effort"] == "max"


class _Static(BaseLLM):
    name = "static"

    def __init__(self, text: str) -> None:
        self.text = text

    def generate(self, messages, **kwargs) -> str:
        del messages, kwargs
        return self.text


class _Raising(BaseLLM):
    name = "raising"

    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def generate(self, messages, **kwargs) -> str:
        del messages, kwargs
        raise self.exc


class _Flaky(BaseLLM):
    """前 ``fail`` 次抛指定异常，然后成功。"""

    name = "flaky"

    def __init__(self, fail: int, exc_factory) -> None:
        self.fail = fail
        self.exc_factory = exc_factory
        self.calls = 0

    def generate(self, messages, **kwargs) -> str:
        del messages, kwargs
        self.calls += 1
        if self.calls <= self.fail:
            raise self.exc_factory()
        return '{"answer": "ok", "evidence_ids": [], "status": "insufficient_evidence"}'


def _channel(client: BaseLLM, **kwargs) -> LLMChannel:
    kwargs.setdefault("max_retries", 2)
    kwargs.setdefault("sleep", lambda _seconds: None)
    return LLMChannel(client, model_name="test-model", **kwargs)


def test_ok_returns_text_and_latency():
    result = _channel(_Static('{"answer": "x"}')).complete(MESSAGES)
    assert result.status is LLMStatus.OK
    assert result.ok and result.cacheable
    assert result.text == '{"answer": "x"}'
    assert result.attempts == 1
    assert result.latency_ms >= 0


def test_empty_response_is_not_success():
    result = _channel(_Static("   ")).complete(MESSAGES)
    assert result.status is LLMStatus.EMPTY_RESPONSE
    assert not result.ok and not result.cacheable
    assert result.attempts == 1  # 不重试


def test_auth_failure_is_not_retried():
    client = _Raising(LLMAuthError("认证失败"))
    result = _channel(client).complete(MESSAGES)
    assert result.status is LLMStatus.AUTH_FAILED
    assert result.attempts == 1
    assert not result.retryable


def test_rate_limit_retries_then_succeeds():
    client = _Flaky(1, lambda: LLMRateLimitError("限流"))
    result = _channel(client).complete(MESSAGES)
    assert result.status is LLMStatus.OK
    assert result.attempts == 2
    assert client.calls == 2


def test_rate_limit_exhausts_bounded_retries():
    sleeps: list[float] = []
    client = _Flaky(99, lambda: LLMRateLimitError("限流"))
    result = _channel(client, max_retries=2, base_delay=0.5, sleep=sleeps.append).complete(MESSAGES)
    assert result.status is LLMStatus.RATE_LIMITED
    assert result.attempts == 3  # 首次 + 2 次重试，不再多
    assert client.calls == 3
    assert sleeps == [0.5, 1.0]  # 指数退避，且有上限
    assert result.retryable


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (LLMTimeoutError("超时"), LLMStatus.TIMEOUT),
        (LLMNetworkError("断网"), LLMStatus.NETWORK_ERROR),
        (LLMServerError("500"), LLMStatus.SERVER_ERROR),
        (LLMResponseError("格式"), LLMStatus.RESPONSE_INVALID),
        (LLMEmptyResponseError("空"), LLMStatus.EMPTY_RESPONSE),
        (LLMTruncatedError("截断"), LLMStatus.TRUNCATED),
        (LLMNotConfiguredError("未配置"), LLMStatus.NOT_CONFIGURED),
    ],
)
def test_exception_classes_map_to_status(exc, expected):
    result = _channel(_Raising(exc), max_retries=0).complete(MESSAGES)
    assert result.status is expected
    assert not result.ok


@pytest.mark.parametrize(
    ("exc", "expected", "retried"),
    [
        (LLMTimeoutError("超时"), LLMStatus.TIMEOUT, True),
        (LLMNetworkError("断网"), LLMStatus.NETWORK_ERROR, True),
        (LLMServerError("500"), LLMStatus.SERVER_ERROR, True),
        (LLMTruncatedError("截断"), LLMStatus.TRUNCATED, False),
        (LLMResponseError("格式"), LLMStatus.RESPONSE_INVALID, False),
        (LLMNotConfiguredError("未配置"), LLMStatus.NOT_CONFIGURED, False),
    ],
)
def test_only_transient_failures_are_retried(exc, expected, retried):
    client = _Raising(exc)
    result = _channel(client, max_retries=2).complete(MESSAGES)
    assert result.status is expected
    assert (result.attempts == 3) is retried


def test_unknown_exception_is_not_reported_as_a_model_answer():
    result = _channel(_Raising(GenerationError("未知")), max_retries=2).complete(MESSAGES)
    assert result.status is LLMStatus.UNKNOWN_ERROR
    assert result.text is None
    assert not result.cacheable


def test_legacy_dependency_error_is_classified_as_unknown_not_success():
    result = _channel(_Raising(DependencyError("缺依赖")), max_retries=0).complete(MESSAGES)
    assert result.status is LLMStatus.UNKNOWN_ERROR


def test_scrub_removes_key_shapes():
    assert "sk-" not in scrub("bad key sk-abcdef123456")
    assert "abc123" not in scrub("Authorization: Bearer abc123")
    assert "hunter2" not in scrub("api_key=hunter2")
    assert scrub(None) is None


def test_channel_detail_is_scrubbed_before_leaving_the_layer():
    result = _channel(_Raising(GenerationError("失败 sk-secretvalue999")), max_retries=0).complete(MESSAGES)
    assert result.detail is not None
    assert "secretvalue999" not in result.detail
    assert "***" in result.detail


def test_http_status_mapping():
    assert isinstance(_http_error(401), LLMAuthError)
    assert isinstance(_http_error(403), LLMAuthError)
    assert isinstance(_http_error(429), LLMRateLimitError)
    assert isinstance(_http_error(408), LLMTimeoutError)
    assert isinstance(_http_error(500), LLMServerError)
    assert isinstance(_http_error(400), LLMResponseError)
    assert _http_error(429).retryable is True


def test_client_without_key_reports_not_configured_without_leaking():
    client = OpenAICompatibleLLM(api_key=None, base_url="https://example.invalid", model_name="m")
    with pytest.raises(LLMNotConfiguredError) as info:
        client.generate(MESSAGES)
    assert "未配置" in str(info.value)


def test_client_error_message_has_no_key():
    client = OpenAICompatibleLLM(api_key="sk-shouldnotappear", base_url="http://127.0.0.1:9", model_name="m")
    client.timeout_seconds = 0.5
    with pytest.raises(GenerationError) as info:
        client.generate(MESSAGES)
    assert "shouldnotappear" not in str(info.value)


def test_empty_hint_names_truncation_and_reasoning_tokens():
    """空正文要能看出是「额度被 reasoning 吃光」而不是模型真空回答。"""

    hint = _empty_hint(
        {
            "choices": [{"finish_reason": "length", "message": {"content": ""}}],
            "usage": {
                "completion_tokens": 2000,
                "completion_tokens_details": {"reasoning_tokens": 1994},
            },
        }
    )
    assert "finish_reason=length" in hint
    assert "reasoning_tokens=1994" in hint
    # 提示里不能出现任何凭据特征
    assert "sk-" not in hint and "Bearer" not in hint and "Authorization" not in hint


def test_empty_hint_tolerates_missing_usage():
    assert _empty_hint({}) == ""
    assert _empty_hint({"choices": []}) == ""
    assert "finish_reason=stop" in _empty_hint({"choices": [{"finish_reason": "stop"}]})


def test_response_parser_separates_truncation_from_empty_stop():
    truncated = {
        "choices": [{"finish_reason": "length", "message": {"content": ""}}],
        "usage": {"completion_tokens": 8000, "completion_tokens_details": {"reasoning_tokens": 7999}},
    }
    with pytest.raises(LLMTruncatedError) as info:
        _parse_response(truncated)
    assert "finish_reason=length" in str(info.value)
    assert "reasoning_tokens=7999" in str(info.value)

    # 有部分正文但已截断同样不能当成功响应（可能是半截 JSON）。
    partial = {
        "choices": [{"finish_reason": "length", "message": {"content": '{"answer": "半截'}}]
    }
    with pytest.raises(LLMTruncatedError):
        _parse_response(partial)

    with pytest.raises(LLMEmptyResponseError):
        _parse_response({"choices": [{"finish_reason": "stop", "message": {"content": ""}}]})
    assert _parse_response({"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}) == "ok"


def test_empty_truncated_response_retries_once_with_higher_max_tokens():
    class _TruncatesOnce(BaseLLM):
        name = "truncates-once"

        def __init__(self) -> None:
            self.max_tokens_seen: list[int] = []

        def generate(self, messages, **kwargs):
            del messages
            self.max_tokens_seen.append(kwargs.get("max_tokens"))
            if len(self.max_tokens_seen) == 1:
                raise LLMTruncatedError("输出被截断", empty=True)
            return '{"answer": "ok", "evidence_ids": [], "status": "insufficient_evidence"}'

    client = _TruncatesOnce()
    result = _channel(client, max_tokens=8000, max_retries=2).complete(MESSAGES)
    assert result.status is LLMStatus.OK
    assert result.attempts == 2
    assert client.max_tokens_seen == [8000, 12000]


def test_nonempty_truncation_is_not_retried():
    sleeps: list[float] = []
    client = _Flaky(99, lambda: LLMTruncatedError("截断"))
    result = _channel(client, max_retries=2, base_delay=0.5, sleep=sleeps.append).complete(MESSAGES)
    assert result.status is LLMStatus.TRUNCATED
    assert result.attempts == 1
    assert not result.retryable and not result.ok and not result.cacheable
    assert sleeps == []
