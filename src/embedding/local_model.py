"""本地 Embedding 模型适配器。

Stage 0 不下载、不加载正式模型。未配置路径时 ``load_model`` 直接失败。
"""

from __future__ import annotations

from src.embedding.base import BaseEmbedding
from src.exceptions import DependencyError
from src.paths import resolve_project_path


class LocalEmbedding(BaseEmbedding):
    """sentence-transformers 适配器。依赖留到真正加载时再导入。"""

    def __init__(
        self,
        model_name: str | None = None,
        model_path: str | None = None,
        batch_size: int = 16,
    ) -> None:
        self.model_name = model_name
        self.model_path = model_path
        self.batch_size = batch_size
        self._model = None
        self.dimension = 0

    def load_model(self) -> None:
        """加载本地目录中的模型。目录不存在或未配置时不会联网下载。"""

        if not self.model_path:
            raise DependencyError(
                "未配置 embedding.model_path。当前阶段不下载正式 Embedding 模型。"
            )
        path = resolve_project_path(self.model_path)
        if not path.exists():
            raise DependencyError(f"本地模型路径不存在，已停止加载: {path}")
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise DependencyError(
                "未安装 sentence-transformers。正式模型阶段再安装，不要为了 Mock 测试安装它。"
            ) from exc
        self._model = SentenceTransformer(str(path))
        sample = self._model.encode(["dimension probe"])
        self.dimension = len(list(sample[0]))

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._model is None:
            self.load_model()
        assert self._model is not None
        vectors = self._model.encode(list(texts), batch_size=self.batch_size)
        return [list(map(float, vector)) for vector in vectors]
