"""BGE reranker 适配器与只重排子块的纯函数。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.exceptions import DependencyError, RetrievalError
from src.paths import resolve_project_path
from src.retrieval.index_text import render_context_text
from src.schemas.retrieval import RetrievalResult


class BaseReranker(ABC):
    @abstractmethod
    def score(self, query: str, texts: list[str]) -> list[float]:
        """返回与 texts 等长的重排分数。"""


class BgeReranker(BaseReranker):
    """本地 bge-reranker-v2-m3；FlagEmbedding 延迟导入。"""

    def __init__(
        self,
        model_path: str | None,
        *,
        max_length: int = 512,
        batch_size: int = 8,
    ) -> None:
        self.model_path = model_path
        self.max_length = max_length
        self.batch_size = batch_size
        self._model: Any = None

    def load_model(self) -> None:
        if not self.model_path:
            raise DependencyError(
                "retrieval.rerank.enabled=true 但未配置 model_path，拒绝假装重排。"
            )
        path = resolve_project_path(self.model_path)
        if not path.is_dir():
            raise DependencyError(f"重排模型本地目录不存在: {path}")
        try:
            from FlagEmbedding import FlagReranker
        except ImportError as exc:
            raise DependencyError("未安装 FlagEmbedding，无法加载本地 BGE reranker。") from exc
        self._model = FlagReranker(str(path), use_fp16=False)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        if self._model is None:
            self.load_model()
        assert self._model is not None
        raw = self._model.compute_score(
            [[query, text] for text in texts],
            normalize=True,
            max_length=self.max_length,
            batch_size=self.batch_size,
        )
        scalar = _score_to_float(raw)
        if scalar is not None:
            scores = [scalar]
        else:
            scores = []
            for item in raw:
                value = _score_to_float(item)
                if value is None:
                    raise RetrievalError("重排模型返回的分数格式无法识别。")
                scores.append(value)
        if len(scores) != len(texts):
            raise RetrievalError(
                f"重排模型返回 {len(scores)} 个分数，预期 {len(texts)} 个。"
            )
        return scores


def render_rerank_text(item: RetrievalResult) -> str:
    """重排输入与索引文本完全同源；不送父块，不送论文标题。"""

    return render_context_text(
        item.metadata,
        item.content,
        block_type=item.metadata.get("block_type"),
        caption=item.metadata.get("caption_text"),
    )


def _score_to_float(value: Any) -> float | None:
    """接受 float / numpy 标量 / 长度 1 的列表（FlagEmbedding 会返回这几种）。"""

    if isinstance(value, (str, bytes)):
        return None
    if isinstance(value, (list, tuple)):
        if len(value) != 1:
            return None
        return _score_to_float(value[0])
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def rerank_results(
    query: str,
    results: list[RetrievalResult],
    reranker: BaseReranker,
) -> list[RetrievalResult]:
    """只重排有 chunk_id 的子块；无 chunk_id 的图谱命中保持原位置与顺序。

    可选缓存必须包在 CachingReranker 中且默认关闭；本函数语义不变。
    未送入重排器的图结果不会产生虚构分数。
    """

    slots = [index for index, item in enumerate(results) if item.chunk_id]
    if not slots:
        return list(results)
    chunk_items = [results[index] for index in slots]
    scores = reranker.score(query, [render_rerank_text(item) for item in chunk_items])
    ranked = sorted(
        zip(scores, range(len(chunk_items)), chunk_items),
        key=lambda entry: (-entry[0], entry[1]),
    )
    merged = list(results)
    for slot, (score, _index, item) in zip(slots, ranked):
        metadata = dict(item.metadata)
        metadata["rerank_score"] = float(score)
        merged[slot] = item.model_copy(update={"metadata": metadata})
    return merged
