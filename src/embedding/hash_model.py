"""确定性哈希向量。

只用于 Mock 测试和页面演示，让检索接口在没有正式模型时能跑通。
它不是语义 Embedding，不能用来报告检索效果。
"""

from __future__ import annotations

from src.embedding.base import BaseEmbedding
from src.text_utils import l2_normalize, sha_bucket, tokenize


class DeterministicHashEmbedding(BaseEmbedding):
    """按词面哈希到固定维度。相同文本得到相同向量。"""

    def __init__(self, dimension: int = 64) -> None:
        if dimension <= 0:
            raise ValueError("dimension 必须大于 0")
        self.dimension = dimension

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            values = [0.0] * self.dimension
            for token in tokenize(text):
                index, sign = sha_bucket(token, self.dimension)
                values[index] += sign
            vectors.append(l2_normalize(values))
        return vectors
