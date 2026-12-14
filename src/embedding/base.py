"""Embedding 统一接口。"""

from __future__ import annotations

from abc import ABC, abstractmethod


class BaseEmbedding(ABC):
    """把文本编成浮点向量。实现不得在导入时下载模型。"""

    dimension: int

    @abstractmethod
    def encode(self, texts: list[str]) -> list[list[float]]:
        """按输入顺序返回向量。空列表返回空列表。"""
