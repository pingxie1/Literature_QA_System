"""一次问答的运行时状态。用于事后判断「这次到底走了什么」。

不加这个字段，调用方只能靠 ``status`` 猜：一次 `answered` 可能来自缓存、
可能来自真实模型、也可能来自「模型失败但证据勉强够」的降级。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class RuntimeStatus(BaseModel):
    #: 用户请求的检索模式
    requested_mode: str
    #: 实际执行的检索通道（按执行顺序）。图谱通道被执行 ≠ 拿到图谱证据
    channels: list[str] = Field(default_factory=list)
    #: 本次进入证据列表的图谱关系条数
    graph_results: int = 0
    #: ``KG_READY`` / ``KG_EMPTY`` / ``KG_UNAVAILABLE`` / ``KG_PARTIAL``
    kg_capability: str = "KG_UNAVAILABLE"
    #: 是否真的发出了模型请求（缓存命中时为 ``False``）
    llm_called: bool = False
    #: ``LLMStatus`` 的值；未调用模型时为空串
    llm_status: str = ""
    llm_attempts: int = 0
    llm_latency_ms: int = 0
    cache_hit: bool = False
    #: 是否发生降级（模型失败，或请求了 hybrid_kg 但图谱不可用）
    degraded: bool = False
    #: 失败原因（已脱敏，不含任何凭据）
    failure_reason: str | None = None
