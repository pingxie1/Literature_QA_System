"""从清理阶段的 .pages.json 读取 PDF 物理页，按子块实际覆盖的字符区间定位。"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from src.schemas.chunk import Chunk

PAGE_KEYS = ("pdf_pages", "printed_pages", "page_methods")


def page_metadata(metadata: dict) -> dict:
    return {k: metadata[k] for k in PAGE_KEYS if k in metadata}


def _compact(text: str) -> str:
    return "".join(text.split())


def attach_pages(blocks: list[dict], source: Path, md: str, paper_id: str) -> None:
    path = source.with_suffix(".pages.json")
    if not path.is_file():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    if (data["schema"] != 1 or data["paper_id"] != paper_id
            or data["md_sha256"] != hashlib.sha256(md.encode()).hexdigest()):
        raise ValueError(f"{path} 与正文不匹配，请重新生成页码映射")
    # 格式符仍占字符位置。仅跳过明确标注且可从原行核实的纯围栏。
    formatting = set(data.get("format_only_lines", []))
    records = {row["line"]: row for row in data["lines"]}
    if len(records) != len(data["lines"]):
        raise ValueError(f"{path} 页码行重复")
    # 去掉与解析器相同的结构标记。未定位行保留占位，禁止将后续页码前移。
    strings = []
    spans = []
    position = 0
    for n, line in enumerate(md.splitlines(), 1):
        text = _compact(re.sub(r"^#{1,6}\s+", "", line))
        if not text or text.startswith("<!--") or text == "$$":
            continue
        strings.append(text)
        row = records.pop(n, None)
        if n in formatting:
            if row is not None or not re.fullmatch(r"\s*(?:```|~~~)[\w+-]*\s*", line):
                raise ValueError(f"{path} 第 {n} 行不符合纯围栏声明")
            formatting.remove(n)
            spans.append((position, position + len(text), ()))
            position += len(text)
            continue
        if row is None:
            spans.append((position, position + len(text), None))
            position += len(text)
            continue
        start = 0
        for end, page in row["spans"]:
            if (type(page) is not int or not 1 <= page <= data["pdf_page_count"]
                    or type(end) is not int or not start < end <= len(text)):
                raise ValueError(f"{path} 第 {n} 行页码或区间越界")
            printed = data.get("printed", {}).get(str(page))
            spans.append((position + start, position + end, (page, printed, row["method"])))
            start = end
        if start != len(text):
            raise ValueError(f"{path} 第 {n} 行页码区间不完整")
        position += len(text)
    if records or formatting:
        raise ValueError(f"{path} 页码行与正文不一致")
    stream = "".join(strings)
    cursor = 0
    index = 0
    for block in blocks:
        # 在 HTML 转 Markdown 之前的原表上定位，避免重复表头和单元格展开造成偏移。
        raw = (block.get("table") or {}).get("raw_html") or block["content"]
        text = _compact(raw)
        start = cursor
        if not stream.startswith(text, start):
            raise ValueError(f"{path} 无法定位 {block['block_id']}，请检查清理格式")
        cursor = start + len(text)
        segment = []
        while index < len(spans) and spans[index][0] < cursor:
            lo, hi, mark = spans[index]
            segment.append((max(lo - start, 0), min(hi, cursor) - start, mark))
            if hi > cursor:
                break
            index += 1
        block["_page_spans"] = segment
        marks = [mark for _, _, mark in segment if mark != ()]
        block["page"] = marks[0][0] if marks and all(marks) else None
    if cursor != len(stream):
        raise ValueError(f"{path} 剩余正文未定位")


def _set_pages(chunk: Chunk, marks: list) -> None:
    marks = [mark for mark in marks if mark != ()]
    if not marks or not all(marks):
        chunk.page = None
        return
    lookup = {p: printed for p, printed, _ in marks}
    pages = sorted(lookup)
    chunk.page = pages[0]
    chunk.metadata["pdf_pages"] = pages
    chunk.metadata["page_methods"] = sorted({m for _, _, m in marks})
    if all(lookup.values()):
        chunk.metadata["printed_pages"] = [lookup[p] for p in pages]


def locate_children(blocks: list[dict], children: list[Chunk]) -> None:
    """在合并短尾之后定位，重复句也计入实际覆盖范围。"""
    sources = {b["block_id"]: b for b in blocks if "_page_spans" in b}
    offsets = {}
    for chunk in children:
        key = chunk.metadata.get("block_id")
        if key not in sources:
            if chunk.page is not None:
                _set_pages(chunk, [(chunk.page, None, "marker")])
            continue
        b = sources[key]
        spans = b["_page_spans"]
        if b["block_type"] == "table":
            _set_pages(chunk, [s[2] for s in spans])
            continue
        overlap = int(chunk.metadata.get("overlap_prefix_chars", 0))
        start = offsets.get(key, 0) - len(_compact(chunk.content[:overlap]))
        end = start + len(_compact(chunk.content))
        if not spans or not 0 <= start <= end <= spans[-1][1]:
            raise ValueError(f"{chunk.chunk_id} 子块区间超出原文")
        _set_pages(chunk, [mark for lo, hi, mark in spans if lo < end and hi > start])
        offsets[key] = end


def locate_parent(parent: Chunk, children: list[Chunk]) -> None:
    if any(c.page is None for c in children):
        return
    marks = []
    for c in children:
        pages = c.metadata.get("pdf_pages") or [c.page]
        printed = c.metadata.get("printed_pages") or [None] * len(pages)
        for method in c.metadata.get("page_methods") or ["marker"]:
            marks.extend((p, number, method) for p, number in zip(pages, printed))
    _set_pages(parent, marks)
