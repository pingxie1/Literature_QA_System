"""索引文本与存储文本分离（FINAL §5.7）。

``Chunk.content`` 永远是原文片段：证据子串校验（C9）依赖这一点，不能被
「标题 > 章节」前缀污染。索引（向量 / BM25）另渲染一份带上下文的文本。
"""

from __future__ import annotations

from src.schemas.chunk import BlockType, Chunk
from src.text_utils import normalize_for_match

_CAPTION_TYPES = {
    BlockType.TABLE,
    BlockType.TABLE_CAPTION,
    BlockType.FIGURE_CAPTION,
}


def render_context_text(
    metadata: dict,
    content: str,
    *,
    block_type: str | None = None,
    caption: str | None = None,
) -> str:
    """渲染「章节路径（表格类再加题注）+ 正文」。

    论文标题留在 metadata，不进 BM25 / 向量 / reranker（S22 实测标题重复进每个
    子块会淹没章节词）。存储的 ``content`` 不受影响。检索侧与重排侧必须共用本函数，
    否则两处输入不一致，重排会重新被标题词干扰。
    """

    title = normalize_for_match(
        str(metadata.get("paper_title") or "")
    ).casefold()
    path = metadata.get("section_path") or []
    parts: list[str] = []
    seen: set[str] = set()
    for raw in path:
        item = str(raw).strip()
        if not item:
            continue
        key = normalize_for_match(item).casefold()
        if key in seen or (title and key == title):
            continue
        seen.add(key)
        parts.append(item)
    head = " > ".join(parts)
    if block_type in {item.value for item in _CAPTION_TYPES} and caption:
        head = f"{head}\nCaption: {caption}".strip()
    return f"{head}\n{content}" if head else content


def render_index_text(chunk: Chunk) -> str:
    """章节路径（表格类再加题注）+ 原文；运行时 BM25 与向量脚本共用。"""

    return render_context_text(
        chunk.metadata,
        chunk.content,
        block_type=chunk.block_type.value,
        caption=chunk.metadata.get("caption_text"),
    )


def matches_retrieval_scope(chunk_or_meta: Chunk | dict, scope: str | None = "default") -> bool:
    """统一范围过滤：向量、BM25、父块回填共用同一口径。

    - 无 ``retrieval_scope`` 字段（旧版块）在 ``default``/``all`` 模式下向后兼容通过；
    - 有 ``retrieval_scope`` 字段时：``default`` 仅允许 ``default``，``separate`` 仅允许 ``separate``，
      ``all`` 允许 ``default`` 与 ``separate``；``excluded`` 和 ``unresolved`` 一律拒绝。
    """

    if scope is None:
        return True
    meta = chunk_or_meta.metadata if isinstance(chunk_or_meta, Chunk) else (chunk_or_meta or {})
    actual = meta.get("retrieval_scope")
    if actual is None:
        return scope in ("default", "all")
    if actual in ("excluded", "unresolved"):
        return False
    if scope == "all":
        return actual in ("default", "separate")
    return actual == scope


def filter_indexable(chunks: list[Chunk], *, scope: str = "default") -> list[Chunk]:
    """只保留进检索的块：标题、参考文献、公式与版式残渣不进索引。缺 indexable 字段时不入索引。"""

    if scope == "separate":
        return [
            chunk
            for chunk in chunks
            if chunk.metadata.get("separate_indexable") is True
            and matches_retrieval_scope(chunk, "separate")
        ]
    return [
        chunk
        for chunk in chunks
        if chunk.metadata.get("indexable") is True
        and matches_retrieval_scope(chunk, scope)
    ]
