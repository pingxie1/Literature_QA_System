"""项目内异常。调用方据此区分配置、语料门禁、依赖和外部服务故障。"""

from __future__ import annotations


class LiteratureQAError(Exception):
    """所有业务异常的基类。"""


class ConfigError(LiteratureQAError):
    """配置缺失、非法或与当前阶段冲突。"""


class CorpusNotReadyError(LiteratureQAError):
    """正式语料尚未复核完成，拒绝进入下游处理。"""


class DataValidationError(LiteratureQAError):
    """数据结构或关系约束校验失败。"""


class DependencyError(LiteratureQAError):
    """可选依赖或本地模型未安装。不是正式检索失败。"""


class RetrievalError(LiteratureQAError):
    """检索索引未配置或检索过程失败。"""


class GraphQueryError(LiteratureQAError):
    """图谱查询非法（含未白名单的标签或关系类型）。"""


class GenerationError(LiteratureQAError):
    """大模型调用或答案解析失败。"""


class LLMCallError(GenerationError):
    """LLM 调用失败的基类。``retryable`` 决定通道是否允许有限重试。"""

    retryable = False


class LLMNotConfiguredError(LLMCallError):
    """缺少密钥 / 地址 / 模型名。降级，不重试，不缓存。"""


class LLMAuthError(LLMCallError):
    """401 / 403：认证或权限失败。重试无意义。"""


class LLMRateLimitError(LLMCallError):
    """429：限流。可退避重试。"""

    retryable = True


class LLMTimeoutError(LLMCallError):
    """请求超时。可重试。"""

    retryable = True


class LLMNetworkError(LLMCallError):
    """DNS / 连接 / TLS 等网络故障。可重试。"""

    retryable = True


class LLMServerError(LLMCallError):
    """5xx：服务端故障。可重试。"""

    retryable = True


class LLMResponseError(LLMCallError):
    """响应结构无法识别（缺 choices / message / content）。不重试，不缓存。"""


class LLMEmptyResponseError(LLMCallError):
    """响应内容为空或全空白。不重试，不缓存。"""


class LLMTruncatedError(LLMCallError):
    """响应被 max_tokens 截断（finish_reason=length）。不缓存。"""

    def __init__(self, message: str, *, empty: bool = False) -> None:
        super().__init__(message)
        self.empty = empty
