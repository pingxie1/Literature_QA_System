"""按配置把结构块切成 Chunk。特殊块不会并入普通段落。"""

from __future__ import annotations

import re

from src.schemas.chunk import BlockType, Chunk

#: 句末标点后不切分的常见缩写（小写、去掉尾部句点比较）。
_ABBREVIATIONS = {
    "al", "e.g", "i.e", "ie", "eg", "vs", "etc", "fig", "figs", "eq", "eqs",
    "sec", "secs", "tab", "no", "nos", "dr", "prof", "cf", "approx", "resp",
    "ref", "refs", "vol", "pp", "ch", "ed", "eds", "st", "mr", "ms", "jr",
    "sr", "inc", "ltd", "corp", "univ", "dept", "est", "viz", "ca", "w.r.t",
    "a.k.a", "min", "max", "avg", "resp", "supp", "app", "appx",
}

_CJK_END = "。！？；"
_EN_END = ".!?"
_CLOSERS = "\"'”’)）]】》"
_URL = re.compile(r"[a-z]+://\S+", re.IGNORECASE)


def _extend(text: str, index: int) -> int:
    """把句末紧跟的右引号、右括号一并算进本句。"""

    while index < len(text) and text[index] in _CLOSERS:
        index += 1
    return index


def _word_before(text: str, index: int) -> str:
    start = index
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] in ".-_/"):
        start -= 1
    return text[start:index].rstrip(".").lower()


def _inside_url(text: str, index: int) -> bool:
    start = max(text.rfind(" ", 0, index), text.rfind("\n", 0, index))
    return bool(_URL.match(text[start + 1 : index + 1]))


def _is_boundary(text: str, index: int) -> bool:
    """``index`` 处的英文句末标点是否构成句子边界。"""

    char = text[index]
    following = text[index + 1 : index + 2]

    if char == "." and text[max(0, index - 2) : index + 1] == "...":
        return False  # 省略号只在最后一点判断
    if char == "." and text[index : index + 3] == "...":
        index += 2
        following = text[index + 1 : index + 2]

    if following and not following.isspace() and following not in _CLOSERS:
        return False
    if _inside_url(text, index):
        return False

    word = _word_before(text, index)
    if char == ".":
        if word in _ABBREVIATIONS:
            return False
        if len(word) == 1 and word.isalpha():
            return False  # 人名缩写 "K. Lee"
        if word.endswith(".") or ".." in word:
            return False

    probe = index + 1
    while probe < len(text) and text[probe].isspace():
        probe += 1
    if probe >= len(text):
        return True
    nxt = text[probe]
    if nxt.islower():
        return False
    if word.isdigit():
        # 裸数字后不切：``1. Introduction`` 这类编号切开会造出 "1." 这种垃圾块；
        # 代价是句末年份（"...in 2019."）会与下句合并，影响粒度不影响正确性。
        return False
    return nxt.isupper() or nxt.isdigit() or nxt in "\"'“‘([#"


def split_sentences(text: str) -> list[str]:
    """按句边界切分，切出的片段按原顺序拼接**完全等于**输入文本。

    保护对象：LaTeX（``$...$`` / ``$$...$$``）、URL、括号内部、常见缩写、
    小数与 ``et al.`` 这类引用缩写。
    """

    if not text:
        return []

    boundaries: list[int] = []
    depth = 0
    in_math = False
    index = 0
    length = len(text)

    while index < length:
        char = text[index]
        if char == "$":
            in_math = not in_math
            index += 2 if text[index : index + 2] == "$$" else 1
            continue
        if not in_math:
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth = max(0, depth - 1)
            elif depth == 0 and char in _CJK_END:
                end = _extend(text, index + 1)
                boundaries.append(end)
                index = end
                continue
            elif depth == 0 and char in _EN_END:
                if _is_boundary(text, index):
                    end = _extend(text, index + 1)
                    boundaries.append(end)
                    index = end
                    continue
        index += 1

    pieces: list[str] = []
    start = 0
    for end in boundaries:
        if end <= start:
            continue
        pieces.append(text[start:end])
        start = end
    if start < length:
        pieces.append(text[start:])
    return pieces


def _windows(text: str, size: int, overlap: int) -> list[str]:
    if len(text) <= size:
        return [text]
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        pieces.append(text[start:end])
        if end >= len(text):
            break
        next_start = end - overlap
        if next_start <= start:
            next_start = end
        start = next_start
    return pieces


def split_text(blocks: list[dict], config: dict) -> list[Chunk]:
    """切分文本块。

    段落按 ``chunk_size`` / ``chunk_overlap`` 滑窗。
    表格、图注、公式、参考文献和标题各自成块，不与段落合并。
    """

    size = int(config.get("chunk_size", 500))
    overlap = int(config.get("chunk_overlap", 100))
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("分块参数非法")

    chunks: list[Chunk] = []
    for block in blocks:
        paper_id = str(block["paper_id"])
        block_type = BlockType(block["block_type"])
        content = str(block["content"]).strip()
        if not content:
            continue
        parts = [content]
        if block_type is BlockType.PARAGRAPH:
            parts = _windows(content, size, overlap)
        for part_index, part in enumerate(parts):
            index = len(chunks) + 1
            chunks.append(
                Chunk(
                    chunk_id=f"{paper_id}:c{index:04d}",
                    paper_id=paper_id,
                    content=part,
                    section=block.get("section"),
                    page=block.get("page"),
                    block_type=block_type,
                    metadata={
                        "order": block.get("order"),
                        "part_index": part_index,
                        "part_count": len(parts),
                    },
                )
            )
    return chunks
