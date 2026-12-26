"""最小连通性检查：一条最小请求，验证配置加载、认证、响应解析。

注意：对推理模型，``max_tokens`` 太小会被 reasoning 吃光，
返回 ``content=""``——通道会判成 ``empty_response`` 并拒绝当成答案，这里给 512 留余量。

不打印密钥、不打印请求头、不上传语料。失败时按通道状态分类说明，
便于区分「配置错 / 认证错 / 限流 / 网络不通 / 服务端故障」。
"""

from __future__ import annotations

import sys

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.generation.llm_channel import LLMChannel
from src.generation.llm_client import OpenAICompatibleLLM

MESSAGES = [
    {"role": "system", "content": "你只需要确认连通，回复两个字即可。"},
    {"role": "user", "content": "请回复：连通"},
]


def main() -> int:
    settings = load_config()
    llm = settings.llm
    if not llm.api_key:
        print("LLM_API_KEY 未配置：跳过真实调用（这是降级路径，不是失败）。")
        return 2
    client = OpenAICompatibleLLM(
        api_key=llm.api_key,
        base_url=llm.base_url,
        model_name=llm.model_name,
        thinking=llm.thinking,
        reasoning_effort=llm.reasoning_effort,
        temperature=0.0,
        max_tokens=512,
        timeout_seconds=min(llm.timeout_seconds, 30.0),
    )
    channel = LLMChannel(
        client,
        model_name=llm.model_name,
        temperature=0.0,
        max_tokens=512,
        max_retries=2,
        base_delay=2.0,
    )
    result = channel.complete(MESSAGES)
    print(
        f"model={llm.model_name} status={result.status.value} attempts={result.attempts} "
        f"latency_ms={result.latency_ms} chars={len(result.text or '')}"
    )
    if not result.ok:
        print(f"detail={result.detail}")
        return 1
    head = (result.text or "").strip().replace("\n", " ")[:20]
    print(f"reply_head={head!r}")
    print("连通性检查通过：配置加载、认证、请求、响应解析均正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
