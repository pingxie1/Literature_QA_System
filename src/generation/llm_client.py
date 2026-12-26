"""大模型客户端。在线 API 与 Mock 生成器都实现 ``BaseLLM``。"""

from __future__ import annotations

import json
import re
import socket
from abc import ABC, abstractmethod
from urllib import error, request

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
from src.schemas.retrieval import RetrievalResult


class BaseLLM(ABC):
    @abstractmethod
    def generate(self, messages: list[dict], **kwargs) -> str:
        """返回模型文本。不要在日志中输出密钥。"""


class MockLLM(BaseLLM):
    """确定性替身。它只复述提示词里的证据，不是在线大模型。"""

    name = "mock"

    def generate(self, messages: list[dict], **kwargs) -> str:
        user = next((item["content"] for item in reversed(messages) if item.get("role") == "user"), "")
        count_match = re.search(r"EVIDENCE_COUNT:\s*(\d+)", user)
        count = int(count_match.group(1)) if count_match else 0
        ids = re.findall(r"^\[(.+?)\] paper=", user, flags=re.MULTILINE)
        question = ""
        question_match = re.search(r"问题：(.+)$", user, flags=re.MULTILINE)
        if question_match:
            question = question_match.group(1).strip()
        if count == 0 or not ids:
            return json.dumps(
                {
                    "answer": "根据当前检索证据，无法确定。",
                    "evidence_ids": [],
                    "status": "insufficient_evidence",
                },
                ensure_ascii=False,
            )
        if _asks_for_unsupported_formal_claim(question):
            return json.dumps(
                {
                    "answer": "当前证据不能支持正式实验结论，无法确定。",
                    "evidence_ids": [],
                    "status": "insufficient_evidence",
                },
                ensure_ascii=False,
            )
        snippets = _snippets(user, ids)
        sentences = [f"{text} [{item_id}]" for item_id, text in snippets]
        answer = "根据模拟证据：" + "".join(sentences)
        return json.dumps(
            {"answer": answer, "evidence_ids": [item_id for item_id, _ in snippets], "status": "answered"},
            ensure_ascii=False,
        )


def _asks_for_unsupported_formal_claim(question: str) -> bool:
    markers = ("正式实验结论", "最终系统效果", "毕业论文实验数据", "完整语料上的指标")
    return any(marker in question for marker in markers)


def _snippets(user: str, ids: list[str]) -> list[tuple[str, str]]:
    snippets: list[tuple[str, str]] = []
    for item_id in ids:
        match = re.search(rf"^\[{re.escape(item_id)}\] paper=.*\n(.+)$", user, flags=re.MULTILINE)
        if not match:
            continue
        text = match.group(1).strip()
        sentence = re.split(r"(?<=[。.])\s*", text)[0]
        snippets.append((item_id, sentence[:180]))
    return snippets[:3]


class OpenAICompatibleLLM(BaseLLM):
    """OpenAI 兼容 HTTP 接口。没有密钥时拒绝调用，不会退回编造答案。"""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str | None,
        model_name: str | None,
        temperature: float = 0.2,
        max_tokens: int = 8000,
        timeout_seconds: float = 120.0,
        thinking: str | None = None,
        reasoning_effort: str | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = (base_url or "").rstrip("/")
        self.model_name = model_name
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout_seconds = timeout_seconds
        self.thinking = validate_thinking(thinking)
        self.reasoning_effort = validate_reasoning_effort(reasoning_effort)
        self.before_request = None
        self.last_usage = {}
        self.last_http_status = None
        self.last_error_code = None

    def generate(self, messages: list[dict], **kwargs) -> str:
        """发一次请求。失败按「认证 / 限流 / 超时 / 网络 / 服务端 / 响应格式」分类抛错。

        异常消息只写分类与状态码，**不回显密钥、请求头或响应体**。
        """

        self.last_usage = {}
        self.last_http_status = self.last_error_code = None
        if not self.api_key or not self.base_url or not self.model_name:
            raise LLMNotConfiguredError(
                "在线大模型未配置（缺少 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL_NAME）。"
            )
        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": kwargs.get("temperature", self.temperature),
            "max_tokens": kwargs.get("max_tokens", self.max_tokens),
        }
        thinking = validate_thinking(kwargs.get("thinking", self.thinking))
        if thinking is not None:
            payload["thinking"] = {"type": thinking}
        effort = validate_reasoning_effort(kwargs.get("reasoning_effort", self.reasoning_effort))
        if effort is not None:
            payload["reasoning_effort"] = effort
        url = f"{self.base_url}/chat/completions"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            url,
            data=body,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        # Batch reservations must succeed before *each* send, including retries.
        send = request.urlopen
        if self.before_request is not None:
            send = request.build_opener(_NoRedirect()).open
            self.before_request(payload)
        try:
            with send(req, timeout=self.timeout_seconds) as response:
                self.last_http_status = getattr(response, "status", 200)
                payload_bytes = response.read()
        except error.HTTPError as exc:
            self.last_http_status = exc.code
            try:
                code = str(json.loads(exc.read(8192))["error"]["code"])
                if re.fullmatch(r"\d{1,8}", code):
                    self.last_error_code = code
            except Exception:
                pass
            raise _http_error(exc.code) from None
        except (socket.timeout, TimeoutError):
            raise LLMTimeoutError(f"在线大模型请求超时（>{self.timeout_seconds:g}s）。") from None
        except error.URLError as exc:
            if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)):
                raise LLMTimeoutError(f"在线大模型请求超时（>{self.timeout_seconds:g}s）。") from None
            raise LLMNetworkError("在线大模型网络不可达。") from None
        except OSError:
            raise LLMNetworkError("在线大模型连接中断。") from None
        try:
            raw = json.loads(payload_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise LLMResponseError("在线大模型响应不是合法 JSON。") from None
        usage = raw.get("usage") if isinstance(raw, dict) else None
        if isinstance(usage, dict):
            self.last_usage = {k: usage[k] for k in (
                "prompt_tokens", "completion_tokens", "total_tokens"
            ) if isinstance(usage.get(k), int)}
            details = usage.get("completion_tokens_details")
            if isinstance(details, dict) and isinstance(details.get("reasoning_tokens"), int):
                self.last_usage["reasoning_tokens"] = details["reasoning_tokens"]
        return _parse_response(raw)


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _parse_response(raw: dict) -> str:
    """校验 choices 结构、finish_reason 与正文；截断与真空回答分开报错。"""

    try:
        choice = raw["choices"][0]
        text = choice["message"]["content"]
        finish = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError):
        raise LLMResponseError("在线大模型返回格式无法识别。") from None
    if finish in {"length", "max_tokens"}:
        # 正文可能为空也可能是一段被截断的 JSON；都不能当成功响应解析/缓存。
        empty = not isinstance(text, str) or not text.strip()
        raise LLMTruncatedError(
            f"在线大模型输出被截断{_empty_hint(raw)}。",
            empty=empty,
        )
    if not isinstance(text, str) or not text.strip():
        raise LLMEmptyResponseError(f"在线大模型返回空内容{_empty_hint(raw)}。")
    return text


def _empty_hint(raw: dict) -> str:
    """空正文的原因提示：``finish_reason=length`` 说明额度被耗尽（推理模型常见）。

    只拼状态字段，不含请求头、密钥或正文。
    """

    try:
        choice = raw["choices"][0]
        finish = choice.get("finish_reason")
        usage = raw.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}
        reasoning = details.get("reasoning_tokens")
        completion = usage.get("completion_tokens")
    except (KeyError, IndexError, TypeError):
        return ""
    parts = [f"finish_reason={finish}"] if finish else []
    if reasoning is not None:
        parts.append(f"reasoning_tokens={reasoning}")
    if completion is not None:
        parts.append(f"completion_tokens={completion}")
    return f"（{'，'.join(parts)}）" if parts else ""


def _http_error(code: int) -> Exception:
    """HTTP 状态码 → 分类异常。消息只带状态码。"""

    if code in (401, 403):
        return LLMAuthError(f"在线大模型认证失败（HTTP {code}）。")
    if code == 429:
        return LLMRateLimitError("在线大模型触发限流（HTTP 429）。")
    if code == 408:
        return LLMTimeoutError("在线大模型请求超时（HTTP 408）。")
    if code >= 500:
        return LLMServerError(f"在线大模型服务端异常（HTTP {code}）。")
    return LLMResponseError(f"在线大模型拒绝了请求（HTTP {code}）。")


def evidence_payload(results: list[RetrievalResult]) -> list[dict]:
    return [item.model_dump(mode="json") for item in results]
