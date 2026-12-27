"""本地 BGE-M3 稠密向量适配器（延迟导入，不联网、不加载稀疏/多向量）。"""

from __future__ import annotations

import math
import threading
from typing import Any

from src.embedding.base import BaseEmbedding
from src.exceptions import DependencyError
from src.paths import resolve_project_path

BGE_M3_DIMENSION = 1024


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [value / norm for value in vector]


class BGEM3Embedding(BaseEmbedding):
    """只接受本地目录；``FlagEmbedding`` 在真正加载时才导入。"""

    def __init__(
        self,
        model_path: str | None,
        *,
        batch_size: int = 16,
        max_length: int = 512,
    ) -> None:
        if max_length not in {512, 1024}:
            raise ValueError("BGE-M3 max_length 只能是 512 或 1024")
        self.model_path = model_path
        self.batch_size = batch_size
        self.max_length = max_length
        self.dimension = BGE_M3_DIMENSION
        self._model: Any = None
        self._lock = threading.Lock()

    def load_model(self) -> None:
        if not self.model_path:
            raise DependencyError(
                "未配置 embedding.model_path，正式检索拒绝启动；"
                "禁止退回哈希向量。测试请显式使用 provider=hash。"
            )
        path = resolve_project_path(self.model_path)
        if not path.is_dir():
            raise DependencyError(f"BGE-M3 本地模型目录不存在，已停止加载: {path}")
        try:
            from FlagEmbedding import BGEM3FlagModel
        except ImportError as exc:
            raise DependencyError(
                "未安装 FlagEmbedding，无法加载本地 BGE-M3 模型。"
            ) from exc
        # 只传本地目录，禁止传 'BAAI/bge-m3' 这种会触发联网下载的模型名。
        self._model = BGEM3FlagModel(str(path), use_fp16=False)

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        with self._lock:
            if self._model is None:
                self.load_model()
            assert self._model is not None
            output = self._model.encode(
                list(texts),
                batch_size=self.batch_size,
                max_length=self.max_length,
                return_dense=True,
                return_sparse=False,
                return_colbert_vecs=False,
            )
        dense = output.get("dense_vecs") if isinstance(output, dict) else output
        if dense is None:
            raise DependencyError("BGE-M3 没有返回 dense_vecs。")
        vectors: list[list[float]] = []
        for vector in dense:
            values = [float(value) for value in vector]
            if len(values) != self.dimension:
                raise DependencyError(
                    f"BGE-M3 稠密向量维度为 {len(values)}，预期 {self.dimension}。"
                )
            vectors.append(_normalize(values))
        return vectors
