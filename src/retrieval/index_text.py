"""索引文本与存储文本分离（FINAL §5.7）。

``Chunk.content`` 永远是原文片段：证据子串校验（C9）依赖这一点，不能被
「标题 > 章节」前缀污染。索引（向量 / BM25）另渲染一份带上下文的文本。
"""

from __future__ import annotations

from src.schemas.chunk import BlockType, Chunk

_CAPTION_TYPES = {
    BlockType.TABLE,
    BlockType.TABLE_CAPTION,
    BlockType.FIGURE_CAPTION,
}


def render_index_text(chunk: Chunk) -> str:
    """标题 + 章节路径（表格类再加题注）+ 原文。"""

    title = str(chunk.metadata.get("paper_title") or "").strip()
    path = chunk.metadata.get("section_path") or []
    head = " > ".join([title, *[str(item) for item in path]]) if title else " > ".join(path)
    if chunk.block_type in _CAPTION_TYPES:
        caption = chunk.metadata.get("caption_text")
        if caption:
            head = f"{head}\nCaption: {caption}".strip()
    return f"{head}\n{chunk.content}" if head else chunk.content


def filter_indexable(chunks: list[Chunk]) -> list[Chunk]:
    """只保留进检索的块：标题、参考文献、公式与版式残渣不进索引。"""

    return [chunk for chunk in chunks if chunk.metadata.get("indexable")]
