"""LLM 响应缓存：键由「模型 + 生成参数 + Prompt 版本 + 完整提示词」决定。

三条边界，缺一条就会给出「看起来对、实际是别的输入」的答案：

1. 键必须覆盖所有影响模型输出的输入。提示词里已经包含问题、证据子块、父块上下文，
   所以证据/上下文/父块开关一变，键就变——不需要再手工拼这些字段。
2. 只缓存成功且有内容的响应。降级、空响应、格式错误一律不入库：缓存命中不许
   把一次故障永久固化。
3. 命中后 **仍走解析与引用校验**。缓存的是模型原始文本，不是 ``AnswerResult``，
   所以引用能不能落地、证据够不够，每次都重新判。

不写入缓存的东西：API Key、Authorization 头、完整请求体、异常栈。
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from src.logging_utils import get_logger
from src.paths import CACHE_DIR, PROJECT_ROOT

logger = get_logger("llm.cache")

CACHE_SCHEMA_VERSION = 1


def _canonical(payload: object) -> str:
    """稳定序列化：键排序、不转义非 ASCII、去掉首尾空白差异以外的自由度。"""

    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def prompt_digest(messages: list[dict]) -> str:
    return hashlib.sha256(_canonical(messages).encode("utf-8")).hexdigest()


def cache_key(
    *,
    model_name: str | None,
    endpoint: str | None,
    temperature: float,
    max_tokens: int,
    prompt_version: str,
    messages: list[dict],
    thinking: str | None = None,
    reasoning_effort: str | None = None,
    strategy: str | None = None,
    prompt_style: str | None = None,
) -> str:
    """缓存键。``endpoint`` 只进哈希摘要，不落盘明文。

    ``strategy`` / ``prompt_style`` 为实验入口的可选隔离字段：省略时保持历史键
    完全不变；提供时同一提示词也不会在不同检索策略或提示词样式之间复用。
    """

    payload = {
        "schema": CACHE_SCHEMA_VERSION,
        "model": model_name,
        "endpoint_digest": hashlib.sha256((endpoint or "").encode("utf-8")).hexdigest()[:16],
        "temperature": round(float(temperature), 6),
        "max_tokens": int(max_tokens),
        "prompt_version": prompt_version,
        "prompt_sha256": prompt_digest(messages),
    }
    if thinking is not None:
        payload["thinking"] = thinking
    if reasoning_effort is not None:
        payload["reasoning_effort"] = reasoning_effort
    if strategy is not None:
        payload["strategy"] = str(strategy)
    if prompt_style is not None:
        payload["prompt_style"] = str(prompt_style)
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:32]


class CacheEntry(BaseModel):
    text: str
    model_name: str | None = None
    prompt_version: str = ""
    temperature: float = 0.0
    max_tokens: int = 0
    prompt_sha256: str = ""
    created_at: str = ""


_FILE_LOCK = threading.RLock()


class LLMResponseCache:
    """JSON 文件缓存。单文件、可读、可删，够本科项目用，不引入外部服务。"""

    def __init__(
        self,
        path: Path | str | None = None,
        *,
        enabled: bool = True,
        max_entries: int = 500,
    ) -> None:
        self.enabled = enabled
        self.max_entries = max(1, max_entries)
        self.path = Path(path) if path else (CACHE_DIR / "llm_responses.json")
        if not self.path.is_absolute():
            self.path = PROJECT_ROOT / self.path
        self._entries: dict[str, CacheEntry] = {}
        self._loaded = False

    # --- 读写 -------------------------------------------------------------

    def get(self, key: str) -> str | None:
        if not self.enabled:
            return None
        entry = self._load().get(key)
        return entry.text if entry else None

    def put(
        self,
        key: str,
        text: str,
        *,
        model_name: str | None = None,
        prompt_version: str = "",
        temperature: float = 0.0,
        max_tokens: int = 0,
        prompt_sha256: str = "",
        superseded_keys: tuple[str, ...] = (),
    ) -> bool:
        """写入成功返回 ``True``。空文本与未启用一律拒绝写入（返回 ``False``）。"""

        if not self.enabled or not text.strip():
            return False
        # 同一进程各会话独立持有缓存实例，写前合并最新落盘内容。
        with _FILE_LOCK:
            self._loaded = False
            self._entries = {}
            self._load()
            for old_key in superseded_keys:
                self._entries.pop(old_key, None)
            self._entries[key] = CacheEntry(
                text=text,
                model_name=model_name,
                prompt_version=prompt_version,
                temperature=temperature,
                max_tokens=max_tokens,
                prompt_sha256=prompt_sha256,
                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
            self._evict()
            self._flush()
            return True

    def clear(self) -> None:
        with _FILE_LOCK:
            self._entries = {}
            self._loaded = True
            self._flush()

    def __len__(self) -> int:
        return len(self._load())

    # --- 内部 -------------------------------------------------------------

    def _load(self) -> dict[str, CacheEntry]:
        if self._loaded:
            return self._entries
        self._loaded = True
        if not self.path.is_file():
            return self._entries
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("缓存文件不可读，按空缓存处理: %s", self.path)
            return self._entries
        raw = payload.get("entries") if isinstance(payload, dict) else None
        if not isinstance(raw, dict):
            return self._entries
        for key, value in raw.items():
            try:
                self._entries[key] = CacheEntry.model_validate(value)
            except Exception:  # noqa: BLE001 — 单条坏数据不该拖垮整个缓存
                continue
        return self._entries

    def _evict(self) -> None:
        if len(self._entries) <= self.max_entries:
            return
        ordered = sorted(self._entries.items(), key=lambda item: item[1].created_at)
        for key, _entry in ordered[: len(self._entries) - self.max_entries]:
            self._entries.pop(key, None)

    def _flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": CACHE_SCHEMA_VERSION,
            "entries": {key: entry.model_dump(mode="json") for key, entry in self._entries.items()},
        }
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)
