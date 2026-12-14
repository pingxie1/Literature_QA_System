"""HTML 表格解析（G1 / FIX-11）。

语料里的表格是 HTML（全库 164 个），而旧解析器只认 ``|`` 开头的 Markdown 表，
所以 ``table`` 块恒为 0，整块表格被当普通段落吞掉。

本模块只做两件事：把 HTML 还原成矩形网格，并保留每个单元格的来源坐标
（``origin_row``/``origin_col``/``rowspan``/``colspan``），供 R1b 表格证据校验。

设计取舍：
- **网格必须矩形**。真实语料存在 ``colspan`` 与数据列数不符的表（P001 表 2 的
  ``Top-20`` 写 ``colspan=6``，实际数据占 10 列），此时补齐空串并记 ``warning``，
  绝不错位截断。
- **解析失败不丢表**。``ok=False`` 时仍返回 ``markdown`` 回落到原文文本。
- 两条解析路径（lxml / 标准库）输出必须一致，单测 ``test_lxml_and_stdlib_agree`` 锁定。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from src.text_utils import normalize_for_match

_MAX_COLUMNS = 64
_SPAN = re.compile(r"^\s*(\d+)\s*$")


@dataclass
class Cell:
    """原始单元格及其跨度。"""

    text: str
    rowspan: int = 1
    colspan: int = 1
    origin_row: int = 0
    origin_col: int = 0


@dataclass
class TableConversion:
    """一次表格转换的完整结果。"""

    grid: list[list[str]] = field(default_factory=list)
    cells: list[Cell] = field(default_factory=list)
    markdown: str = ""
    ok: bool = True
    warnings: list[str] = field(default_factory=list)
    used_parser: str = "stdlib"
    raw_html: str = ""

    @property
    def shape(self) -> tuple[int, int]:
        return (len(self.grid), len(self.grid[0]) if self.grid else 0)

    def cell_at(self, row: int, col: int) -> Cell | None:
        for cell in self.cells:
            if cell.origin_row == row and cell.origin_col == col:
                return cell
        return None


def _span_value(raw: str | None) -> int:
    if raw is None:
        return 1
    matched = _SPAN.match(raw)
    if not matched:
        return 1
    value = int(matched.group(1))
    return value if 1 <= value <= _MAX_COLUMNS else 1


class _StdlibTableParser(HTMLParser):
    """只提取 ``tr``/``td``/``th`` 的最小解析器。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[Cell]] = []
        self._row: list[Cell] | None = None
        self._cell: Cell | None = None
        self._buf: list[str] = []
        self._depth = 0  # 嵌套层数，只取最外层表格
        self.broken = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "table":
            self._depth += 1
            return
        if self._depth != 1:
            return
        attributes = dict(attrs)
        if tag == "tr":
            self._close_row()
            self._row = []
        elif tag in {"td", "th"}:
            self._close_cell()
            if self._row is None:
                self._row = []
            self._buf = []
            self._cell = Cell(
                text="",
                rowspan=_span_value(attributes.get("rowspan")),
                colspan=_span_value(attributes.get("colspan")),
            )
        elif tag == "br" and self._cell is not None:
            self._buf.append(" ")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "table":
            if self._depth == 1:
                self._close_cell()
                self._close_row()
            self._depth = max(0, self._depth - 1)
            return
        if self._depth != 1:
            return
        if tag == "tr":
            self._close_cell()
            self._close_row()
        elif tag in {"td", "th"}:
            self._close_cell()

    def handle_data(self, data: str) -> None:
        if self._depth == 1 and self._cell is not None:
            self._buf.append(data)

    def _close_cell(self) -> None:
        if self._cell is None:
            return
        self._cell.text = normalize_for_match("".join(self._buf))
        if self._row is None:
            self._row = []
        self._row.append(self._cell)
        self._cell = None
        self._buf = []

    def _close_row(self) -> None:
        if self._row:
            self.rows.append(self._row)
        self._row = None

    def finish(self) -> list[list[Cell]]:
        self._close_cell()
        self._close_row()
        return self.rows


def _rows_from_lxml(html: str) -> list[list[Cell]]:
    from lxml import html as lxml_html  # 可选加速路径

    tree = lxml_html.fromstring(html)
    rows: list[list[Cell]] = []
    for tr in tree.iter("tr"):
        cells: list[Cell] = []
        for node in tr:
            if node.tag not in {"td", "th"}:
                continue
            cells.append(
                Cell(
                    text=normalize_for_match(node.text_content()),
                    rowspan=_span_value(node.get("rowspan")),
                    colspan=_span_value(node.get("colspan")),
                )
            )
        if cells:
            rows.append(cells)
    return rows


def parse_rows(html: str, prefer: str = "lxml") -> tuple[list[list[Cell]], str]:
    """提取行/单元格。返回 ``(rows, used_parser)``。"""

    if prefer == "lxml":
        try:
            return _rows_from_lxml(html), "lxml"
        except Exception:  # noqa: BLE001 - 缺 lxml 或 HTML 坏掉都回退
            pass
    parser = _StdlibTableParser()
    parser.feed(html)
    return parser.finish(), "stdlib"


def expand_grid(rows: list[list[Cell]]) -> tuple[list[list[str]], list[Cell], list[str]]:
    """把带跨度的行展开成矩形网格。

    返回 ``(grid, cells, warnings)``。``cells`` 中每个单元格带真实 ``origin_row``/
    ``origin_col``；跨列展开出的复制格同样指向首个格子的坐标。
    """

    warnings: list[str] = []
    filled: list[dict[int, str]] = []
    flat: list[Cell] = []
    #: 每列还挂着几行未消费的 rowspan 值
    carry: dict[int, tuple[str, int]] = {}
    max_col = 0

    for row_index, row in enumerate(rows):
        line: dict[int, str] = {}
        cursor = 0
        col = 0
        while cursor < len(row) or any(occupied for occupied in _pending(carry, col)):
            if col >= _MAX_COLUMNS:
                warnings.append(f"row {row_index} 超过 {_MAX_COLUMNS} 列，已截断")
                break
            if col in carry:
                value, remaining = carry[col]
                line[col] = value
                if remaining <= 1:
                    carry.pop(col, None)
                else:
                    carry[col] = (value, remaining - 1)
                col += 1
                continue
            if cursor >= len(row):
                line[col] = ""
                col += 1
                continue
            cell = row[cursor]
            cursor += 1
            span = min(cell.colspan, _MAX_COLUMNS - col)
            if cell.colspan != span:
                warnings.append(f"row {row_index} colspan={cell.colspan} 超界，截为 {span}")
            cell.origin_row = row_index
            cell.origin_col = col
            flat.append(cell)
            line[col] = cell.text
            for offset in range(1, span):
                line[col + offset] = ""
            if cell.rowspan > 1:
                for offset in range(span):
                    carry[col + offset] = (cell.text, cell.rowspan - 1)
            col += span
        filled.append(line)
        max_col = max(max_col, max(line) + 1 if line else 0)

    width = max_col
    grid: list[list[str]] = []
    for row_index, line in enumerate(filled):
        expected = sum(1 for key in line if key < width)
        if expected < width:
            warnings.append(
                f"row {row_index} 有效跨度 {expected} < 表格宽度 {width}，已补空串"
            )
        grid.append([line.get(index, "") for index in range(width)])
    return grid, flat, warnings


def _pending(carry: dict[int, tuple[str, int]], col: int) -> list[bool]:
    """``col`` 及其之后是否还有 rowspan 需要消费。"""

    return [key >= col for key in carry]


def to_markdown(
    grid: list[list[str]], cells: list[Cell] | None = None, *, repeat_header_span: bool = True
) -> str:
    """渲染 Markdown。表头跨列时重复文字，便于关键词检索命中列语义。"""

    if not grid:
        return ""
    header = list(grid[0])
    if repeat_header_span and cells:
        for cell in cells:
            if cell.origin_row != 0 or cell.colspan <= 1 or not cell.text:
                continue
            for offset in range(1, cell.colspan):
                index = cell.origin_col + offset
                if index < len(header) and not header[index]:
                    header[index] = cell.text
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * len(header)) + " |"]
    for row in grid[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def convert_html_table(html: str, prefer: str = "lxml") -> TableConversion:
    """把一段 ``<table>...</table>`` 转成矩形网格与 Markdown。

    解析失败（无行、异常）时 ``ok=False`` 且 ``markdown`` 回落为纯文本，**不丢弃表格**。
    """

    raw = html or ""
    if "<table" not in raw.lower():
        return TableConversion(markdown=normalize_for_match(raw), ok=False,
                               warnings=["no <table> tag"], raw_html=raw)
    try:
        rows, used = parse_rows(raw, prefer=prefer)
    except Exception as exc:  # noqa: BLE001 - 任何解析异常都必须降级而不是中断
        return TableConversion(
            markdown=normalize_for_match(re.sub(r"<[^>]+>", " ", raw)),
            ok=False,
            warnings=[f"parse_error: {type(exc).__name__}"],
            raw_html=raw,
        )

    if not rows:
        return TableConversion(
            markdown=normalize_for_match(re.sub(r"<[^>]+>", " ", raw)),
            ok=False,
            warnings=["no rows"],
            used_parser=used,
            raw_html=raw,
        )

    grid, cells, warnings = expand_grid(rows)
    if not grid or not grid[0]:
        return TableConversion(
            markdown=normalize_for_match(re.sub(r"<[^>]+>", " ", raw)),
            ok=False,
            warnings=warnings + ["empty grid"],
            used_parser=used,
            raw_html=raw,
        )
    ok = not any("补空串" in item for item in warnings)
    return TableConversion(
        grid=grid,
        cells=cells,
        markdown=to_markdown(grid, cells),
        ok=ok,
        warnings=warnings,
        used_parser=used,
        raw_html=raw,
    )
