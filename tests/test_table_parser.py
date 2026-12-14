"""HTML 表格解析（G1 / FIX-11）。P001 表 2 为真实最难样例。"""

from __future__ import annotations

import re

import pytest

from src.chunking.table_parser import convert_html_table, expand_grid, parse_rows
from src.paths import RAW_DIR

#: P001 表 2 原串：首行 3 个单元格（含 rowspan=2 与 colspan=6），第二行 11 个单元格，
#: 数据行 12 列。colspan 与真实列数不符，必须靠补齐 + warning 处理。
P001_TABLE_2 = (
    '<table><tr><td>Training</td><td rowspan="2">Retriever</td>'
    '<td colspan="6">Top-20</td></tr><tr><td></td><td>NQ</td><td>TriviaQA</td>'
    "<td>WQ</td><td>TREC</td><td>SQuAD</td><td>NQ</td><td>TriviaQA</td><td>WQ</td>"
    "<td>TREC</td><td>SQuAD</td></tr><tr><td>None</td><td>BM25</td><td>59.1</td>"
    "<td>$66.9$</td><td>55.0</td><td>70.9</td><td>$68.8$</td><td>73.7</td><td>76.7</td>"
    "<td>71.1</td><td>84.1</td><td>80.0</td></tr><tr><td rowspan=\"2\">Single</td>"
    "<td>DPR</td><td>78.4</td><td>79.4</td><td>73.2</td><td>79.8</td><td>$63.2$</td>"
    "<td>85.4</td><td>85.0</td><td>81.4</td><td>89.1</td><td>$77.2$</td></tr>"
    "<tr><td>BM25+DPR</td><td>76.6</td><td>79.8</td><td>71.0</td><td>85.2</td>"
    "<td>71.5</td><td>83.8</td><td>84.5</td><td>80.5</td><td>92.7</td><td>81.3</td></tr>"
    '<tr><td rowspan="2">Multi</td><td>DPR</td><td>79.4</td><td>78.8</td><td>75.0</td>'
    "<td>89.1</td><td>$51.6$</td><td>86.0</td><td>$84.7$</td><td>82.9</td><td>93.9</td>"
    "<td>$67.6$</td></tr><tr><td>BM25+DPR</td><td>78.0</td><td>79.9</td><td>74.7</td>"
    "<td>88.5</td><td>$66.2$</td><td>83.9</td><td>84.4</td><td>82.3</td><td>94.1</td>"
    "<td>78.6</td></tr></table>"
)


def test_simple_table_is_rectangular():
    result = convert_html_table("<table><tr><td>a</td><td>b</td></tr><tr><td>1</td><td>2</td></tr></table>")
    assert result.ok is True
    assert result.grid == [["a", "b"], ["1", "2"]]
    assert result.markdown.splitlines()[0] == "| a | b |"


def test_rowspan_colspan_p001_table2():
    """矩形网格 + 每行列数一致 + rowspan 向下填充。"""

    result = convert_html_table(P001_TABLE_2, prefer="stdlib")
    widths = {len(row) for row in result.grid}
    assert len(widths) == 1, f"网格不是矩形: {widths}"
    width = widths.pop()
    assert width == 12, f"P001 表 2 应为 12 列，实际 {width}"
    assert len(result.grid[3]) == len(result.grid[0])  # 验收条款原文

    # rowspan=2 的 "Single" 必须覆盖两行
    assert result.grid[3][0] == "Single"
    assert result.grid[4][0] == "Single"
    assert result.grid[5][0] == "Multi"
    assert result.grid[6][0] == "Multi"
    # 数据落点不能错位
    assert result.grid[3][2] == "78.4"
    assert result.grid[2][2] == "59.1"
    assert result.grid[3][1] == "DPR"


def test_span_shortfall_is_reported_not_hidden():
    """colspan=6 却占 10 列：必须补空串并留下 warning，不允许错位。"""

    result = convert_html_table(P001_TABLE_2, prefer="stdlib")
    assert result.ok is False
    assert any("有效跨度" in item for item in result.warnings)


def test_cell_origin_map_shares_origin_col():
    result = convert_html_table(P001_TABLE_2, prefer="stdlib")
    header = [cell for cell in result.cells if cell.origin_row == 0]
    top20 = next(cell for cell in header if cell.text == "Top-20")
    assert top20.colspan == 6
    assert top20.origin_col == 2
    # 展开出的第 2..7 列没有独立 Cell，原始坐标仍指向 origin_col
    assert result.cell_at(0, 2) is top20
    assert result.cell_at(0, 3) is None


def test_broken_html_degrades_without_raising():
    result = convert_html_table("<table><tr><td>未闭合<td>第二格")
    assert result.grid  # 仍拿到数据
    assert isinstance(result.markdown, str) and result.markdown


def test_no_table_tag_degrades():
    result = convert_html_table("这不是表格")
    assert result.ok is False
    assert result.markdown == "这不是表格"


def test_latex_cell_preserved():
    result = convert_html_table("<table><tr><td>$\\frac{1}{2}$</td></tr></table>")
    assert "$\\frac{1}{2}$" in result.grid[0][0]


def test_lxml_and_stdlib_agree():
    pytest.importorskip("lxml")
    left = convert_html_table(P001_TABLE_2, prefer="lxml")
    right = convert_html_table(P001_TABLE_2, prefer="stdlib")
    assert left.used_parser == "lxml"
    assert right.used_parser == "stdlib"
    assert left.grid == right.grid


def test_expand_grid_pads_short_rows():
    rows, _ = parse_rows("<table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table>")
    grid, _, warnings = expand_grid(rows)
    assert len(grid[1]) == len(grid[0]) == 2
    assert grid[1] == ["c", ""]
    assert warnings


def test_all_corpus_tables_produce_a_grid():
    """全库 164 个 <table> 都必须拿到非空网格（允许 ok=False，不允许丢失）。"""

    total = 0
    failed: list[str] = []
    for path in sorted(RAW_DIR.glob("P0*_clean.md")):
        text = path.read_text(encoding="utf-8")
        for index, chunk in enumerate(re.findall(r"<table.*?</table>", text, re.S)):
            total += 1
            result = convert_html_table(chunk)
            if not result.grid or not result.grid[0]:
                failed.append(f"{path.name}#{index}")
    assert total == 164, f"语料表格数应为 164，实际 {total}"
    assert not failed, f"以下表格未产出网格: {failed[:5]}"
