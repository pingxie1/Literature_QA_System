"""子块命中 → 父块上下文附随（FIX-4）。

三条不允许妥协的约束：

1. **不覆盖** ``child.content``：向量/BM25 只在子块上检索，分数与证据都以子块为准；
2. 同一父块被多个子块命中时，上下文**只渲染一份**（``dedup_by_parent``）；
3. ``enabled=False`` 或找不到父块时 ``Matched.parent is None``，不存在「猜一个父块」的路径。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from src.config.settings import ParentContextConfig
from src.logging_utils import get_logger
from src.retrieval.index_text import matches_retrieval_scope
from src.schemas.chunk import Chunk
from src.schemas.retrieval import Matched, RetrievalResult

PARENT_ID_FIELD = "parent_id"

logger = get_logger("retrieval.parent")


def parent_index(parents: Iterable[Chunk] | Mapping[str, Chunk]) -> dict[str, Chunk]:
    """把父块列表转成 ``chunk_id -> Chunk``。已是映射时原样返回浅拷贝。"""

    if isinstance(parents, Mapping):
        return dict(parents)
    return {parent.chunk_id: parent for parent in parents}


def expand_to_parents(
    matches: Sequence[RetrievalResult],
    parents: Iterable[Chunk] | Mapping[str, Chunk],
    config: ParentContextConfig | None = None,
    *,
    retrieval_scope: str | None = "default",
) -> list[Matched]:
    """给每条命中挂上父块。**条数与顺序不变**，只截断上下文份数。

    ``max_contexts`` 超限时新出现的父块不再渲染（``parent=None``），子块一条不丢——
    丢子块等于静默把 ``top_k`` 降额，与 S20 判据冲突。超限只记一条 warning。
    """

    cfg = config or ParentContextConfig()
    index = parent_index(parents) if cfg.enabled else {}
    contexts: dict[str, int] = {}
    expanded: list[Matched] = []
    dropped = 0
    for result in matches:
        parent: Chunk | None = None
        context_index: int | None = None
        if cfg.enabled:
            parent_id = result.metadata.get(PARENT_ID_FIELD)
            if isinstance(parent_id, str) and parent_id:
                candidate = index.get(parent_id)
                if candidate is not None and matches_retrieval_scope(candidate, retrieval_scope):
                    parent = candidate
        if parent is not None:
            # 去重键：默认按父块；关闭去重时同父块也各自编号（会重复渲染，仅用于对照）
            key = parent.chunk_id if cfg.dedup_by_parent else f"{parent.chunk_id}#{len(expanded)}"
            if key not in contexts:
                if len(contexts) >= cfg.max_contexts:
                    dropped += 1
                    expanded.append(Matched(child=result, parent=None, context_index=None))
                    continue
                contexts[key] = len(contexts) + 1
            context_index = contexts[key]
        expanded.append(Matched(child=result, parent=parent, context_index=context_index))
    if dropped:
        logger.warning("父块上下文超过 max_contexts=%s，%s 条子块不带上下文", cfg.max_contexts, dropped)
    return expanded


def collect_contexts(matches: Sequence[Matched]) -> list[tuple[int, Chunk, int]]:
    """按编号返回 ``(context_index, 父块, 命中子块数)``，供提示词按序渲染。"""

    ordered: dict[int, tuple[Chunk, int]] = {}
    for item in matches:
        if item.parent is None or item.context_index is None:
            continue
        parent, hits = ordered.get(item.context_index, (item.parent, 0))
        ordered[item.context_index] = (parent, hits + 1)
    return [(number, parent, hits) for number, (parent, hits) in sorted(ordered.items())]


def section_path_text(chunk: Chunk | None) -> str:
    """只返回章节路径文本；供提示词给模型“现在在论文哪一节”的定位，不带正文。"""

    if chunk is None:
        return ""
    path = chunk.metadata.get("section_path") or []
    if isinstance(path, str):
        return path.strip()
    if isinstance(path, Iterable):
        return " > ".join(str(item).strip() for item in path if str(item).strip())
    return ""
