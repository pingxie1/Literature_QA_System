"""证据 → 结构块 / 子块 / 单元格定位。

这是 FIX-3 的落地点，也是 S14（R1a/R1b）的输入件。三种命中模式，**不能混用**：

| 模式 | 何时用 | 返回 |
| --- | --- | --- |
| ``block`` | 引用落在单个结构块内（含跨子块边界：块比子块大） | ``block_ids`` + 覆盖该引用的全部 ``chunk_ids`` |
| ``join`` | 引用跨相邻段落（被空行/分页切断的句子） | 参与拼接的块与块 |
| ``table_cell`` | 表格证据：quote 在 markdown 里根本不存在 | ``table_cell`` 坐标 |

表格证据**不得**要求子串命中：`79,168  58,880` 与 `| 79,168 | 58,880 |` 永远匹配不上，
只能按单元格文本反查坐标（FINAL §4.3、§5.6）。
"""

from __future__ import annotations

import re
from functools import lru_cache
from dataclasses import dataclass, field

from src.schemas.chunk import Chunk
from src.text_utils import normalize_for_match

_CELL_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9\-]+|\d[\d,.\-]{2,}")
# 一篇文献的每条证据都反查同一批只读块。
_normalized_block = lru_cache(maxsize=2048)(normalize_for_match)
_HTML_TAG = re.compile(r"<[^>\n]{1,40}>")

MODE_BLOCK = "block"
MODE_JOIN = "join"
MODE_TABLE_CELL = "table_cell"
MODE_NONE = "none"


@dataclass
class Location:
    """一条引用的定位结果。

    ``near_miss`` 只在未命中时填：记录最接近的块与公共前缀长度，供校验器区分
    「截断后补标点」「改写」「原文根本不存在」三种情况，而不是一律报 not_found。
    """

    mode: str
    block_ids: list[str] = field(default_factory=list)
    chunk_ids: list[str] = field(default_factory=list)
    parent_id: str | None = None
    anchor: dict | None = None
    table_cell: dict | None = None
    near_miss: dict | None = None

    @property
    def found(self) -> bool:
        return self.mode != MODE_NONE


def _parts_of(block_id: str, children: list[Chunk]) -> list[Chunk]:
    parts = [c for c in children if str(c.metadata.get("block_id")) == block_id]
    return sorted(parts, key=lambda item: int(item.metadata.get("part_index", 1)))


def _coverage(parts: list[Chunk], start: int, end: int) -> list[Chunk]:
    """在归一化文本坐标系里，哪几个子块覆盖 ``[start, end)``。"""

    cursor = 0
    covered: list[Chunk] = []
    for chunk in parts:
        carry = int(chunk.metadata.get("overlap_prefix_chars", 0))
        piece = normalize_for_match(chunk.content[carry:])
        piece_start, piece_end = cursor, cursor + len(piece)
        if piece_start < end and piece_end > start:
            covered.append(chunk)
        cursor = piece_end
    return covered


def _locate_in_block(block: dict, quote: str, children: list[Chunk]) -> Location | None:
    normalized = _normalized_block(str(block.get("content", "")))
    if not normalized:
        return None
    index = normalized.find(quote)
    if index < 0:
        return None
    block_id = str(block["block_id"])
    parts = _parts_of(block_id, children)
    covered = _coverage(parts, index, index + len(quote))
    return Location(
        mode=MODE_BLOCK,
        block_ids=[block_id],
        chunk_ids=[chunk.chunk_id for chunk in covered] or [c.chunk_id for c in parts],
        parent_id=(covered[0].metadata.get("parent_id") if covered else None),
        anchor={
            "start": index,
            "end": index + len(quote),
            "unit": "block_char_normalized",
            "block_id": block_id,
        },
    )


def _locate_in_join(blocks: list[dict], quote: str, children: list[Chunk], max_join: int) -> Location | None:
    """相邻块拼接后命中：只允许同 zone、同章节实例。"""

    for start in range(len(blocks)):
        head = blocks[start]
        if head.get("block_type") == "heading":
            continue
        joined = ""
        used: list[dict] = []
        for offset in range(max_join):
            if start + offset >= len(blocks):
                break
            block = blocks[start + offset]
            if block.get("block_type") == "heading":
                break
            if offset:
                previous = blocks[start + offset - 1]
                same_zone = previous.get("zone") == block.get("zone")
                same_instance = previous.get("section_instance_id") == block.get("section_instance_id")
                if not (same_zone and same_instance):
                    break
            joined = normalize_for_match(joined + "\n" + str(block.get("content", "")))
            used.append(block)
            if quote in joined:
                chunk_ids: list[str] = []
                for item in used:
                    chunk_ids.extend(chunk.chunk_id for chunk in _parts_of(str(item["block_id"]), children))
                return Location(
                    mode=MODE_JOIN,
                    block_ids=[str(item["block_id"]) for item in used],
                    chunk_ids=chunk_ids,
                    parent_id=(children[0].metadata.get("parent_id") if chunk_ids else None),
                    anchor={"start": 0, "end": len(quote), "unit": "joined_char_normalized"},
                )
    return None


def _locate_in_table(block: dict, quote: str, children: list[Chunk]) -> Location | None:
    """表格证据按单元格文本反查坐标。

    判定要求**同一行内**的 token 覆盖率达到 ``min_coverage``，且引用里出现数字时
    该行必须命中数字。只按「任意 token 命中」会把书目标题错配到模型对比表。
    """

    table = block.get("table") or {}
    cells = table.get("cells") or []
    if not cells:
        return None
    # 有些表格证据的 quote 直接是 <td>...</td> 片段，标签会污染 token
    cleaned = _HTML_TAG.sub(" ", quote)
    tokens = [normalize_for_match(token) for token in _CELL_TOKEN.findall(cleaned)]
    tokens = [token for token in tokens if len(token) >= 2][:12]
    if len(tokens) < 2:
        return None
    has_digit = any(token[0].isdigit() for token in tokens)

    rows: dict[int, list[dict]] = {}
    for cell in cells:
        rows.setdefault(int(cell.get("row", 0)), []).append(cell)

    best: tuple[float, int, list[dict], set[str]] | None = None
    for row, row_cells in rows.items():
        texts = [normalize_for_match(str(cell.get("text", ""))) for cell in row_cells]
        matched = {token for token in tokens if any(token in text for text in texts if text)}
        if len(matched) < 2:
            continue
        if has_digit and not any(token[0].isdigit() for token in matched):
            continue
        coverage = len(matched) / len(tokens)
        if best is None or coverage > best[0]:
            best = (coverage, row, row_cells, matched)

    if best is None or best[0] < 0.6:
        return None
    coverage, row, row_cells, matched = best
    anchor_cell = next(
        (
            cell
            for cell in row_cells
            if any(token in normalize_for_match(str(cell.get("text", ""))) for token in matched)
        ),
        row_cells[0],
    )
    block_id = str(block["block_id"])
    parts = _parts_of(block_id, children)
    return Location(
        mode=MODE_TABLE_CELL,
        block_ids=[block_id],
        chunk_ids=[chunk.chunk_id for chunk in parts],
        parent_id=(parts[0].metadata.get("parent_id") if parts else None),
        anchor=None,
        table_cell={
            "table_index": table.get("index"),
            "row": int(anchor_cell.get("row", 0)),
            "col": int(anchor_cell.get("col", 0)),
            "rowspan": int(anchor_cell.get("rowspan", 1)),
            "colspan": int(anchor_cell.get("colspan", 1)),
            "matched_row_cells": len(row_cells),
            "matched_tokens": len(matched),
            "token_coverage": round(coverage, 2),
        },
    )


def _near_miss(quote: str, blocks: list[dict]) -> dict | None:
    """未命中时给出最接近的块与公共前缀长度，供校验器写可读 reject_reason。"""

    probe = quote[:40]
    best: dict | None = None
    for block in blocks:
        if block.get("block_type") == "heading":
            continue
        normalized = normalize_for_match(str(block.get("content", "")))
        index = normalized.find(probe) if len(probe) >= 8 else -1
        if index < 0:
            continue
        segment = normalized[index : index + len(quote)]
        matched = 0
        while matched < min(len(segment), len(quote)) and segment[matched] == quote[matched]:
            matched += 1
        if best is None or matched > best["matched_prefix_chars"]:
            best = {
                "block_id": str(block["block_id"]),
                "matched_prefix_chars": matched,
                "quote_chars": len(quote),
                "ratio": round(matched / max(1, len(quote)), 3),
                "source_excerpt": segment[matched : matched + 60],
            }
    return best


def locate_quote(
    quote: str,
    blocks: list[dict],
    children: list[Chunk],
    *,
    max_join: int = 3,
) -> Location:
    """定位一条引用。顺序：单块 → 相邻块拼接 → 表格单元格 → 未命中。"""

    normalized = normalize_for_match(quote)
    if not normalized:
        return Location(mode=MODE_NONE)

    for block in blocks:
        if block.get("block_type") == "heading":
            continue
        hit = _locate_in_block(block, normalized, children)
        if hit is not None:
            return hit

    joined = _locate_in_join(blocks, normalized, children, max_join)
    if joined is not None:
        return joined

    for block in blocks:
        if block.get("block_type") != "table":
            continue
        hit = _locate_in_table(block, normalized, children)
        if hit is not None:
            return hit

    return Location(mode=MODE_NONE, near_miss=_near_miss(normalized, blocks))
