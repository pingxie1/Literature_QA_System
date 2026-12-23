"""把 Markdown 文献解析成带结构的块（Parser v3）。

与 v1 的差别：

1. **标记驱动**：``BODY`` / ``REFERENCES`` / ``TABLE`` / ``APPENDIX`` / ``FOOTNOTES`` 标记
   19 篇全覆盖，比靠标题正则猜区域可靠。
2. **HTML 表格真正被解析**：交给 :mod:`src.chunking.table_parser`，输出矩形网格并保留
   单元格坐标。v1 只认 ``|`` 开头的 Markdown 表，全库 164 张表全部漏掉。
3. **章节实例号**：正文与附录都可能有 ``Experiments``，仅靠标题路径会把两处并成一个父块。
   每个标题产生新的 ``section_instance_id``，父块按 ``(zone, section_instance_id)`` 分组。
4. **题注单列**：``Table N:`` 与 ``Figure N:`` 分别成块，不再混进段落。
5. **参考文献逐条**：``REFERENCES`` 区内按空行切成 ``reference_entry``，供 CITES 使用。
6. **附录建议向下继承**：``APPENDIX_SECTION`` 里的 ``建议: yes/no`` 传给该节所有块。

``heading`` 仍然成块（携带章节栈），但后续打包不再把它切成子块。
"""

from __future__ import annotations

import re
from pathlib import Path

from src.chunking.pages import attach_pages
from src.chunking.table_parser import convert_html_table
from src.paths import PROJECT_ROOT
from src.schemas.paper import Paper

_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_PAGE = re.compile(r"<!--\s*page:\s*(\d+)\s*-->", re.IGNORECASE)
_TABLE_CAPTION = re.compile(r"^table\s*\d+\s*[:.．]", re.IGNORECASE)
_FIGURE_CAPTION = re.compile(r"^(?:figure|fig\.?)\s*\d+\s*[:.．]|^[图表]\s*\d+", re.IGNORECASE)
_REFERENCE_HEADING = re.compile(r"^(references|bibliography|参考文献)\s*$", re.IGNORECASE)

_MARKER = re.compile(
    r"^<!--\s*(BODY_START|BODY_END|REFERENCES_START|REFERENCES_END|"
    r"TABLE_START|TABLE_END|APPENDIX_START|APPENDIX_END|FOOTNOTES_START|FOOTNOTES_END)\s*-->$"
)
_APPENDIX_SECTION = re.compile(r"^<!--\s*APPENDIX_SECTION:\s*(.*?)\s*-->$", re.DOTALL)
_SUGGESTION = re.compile(r"建议[:：]\s*([^\s|]+)")
_REASON = re.compile(r"理由[:：]\s*(.+?)(?:\s*\||$)")

ZONE_BODY = "body"
ZONE_REFERENCES = "references"
ZONE_APPENDIX = "appendix"
ZONE_FOOTNOTES = "footnotes"


def resolve_source(source_file: str) -> Path:
    """相对路径相对工程根目录，避免受当前工作目录影响。"""

    path = Path(source_file)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def _read_source(paper: Paper) -> str:
    path = resolve_source(paper.source_file)
    if not path.is_file():
        sibling = path.with_suffix(".md")
        if sibling.is_file():
            path = sibling
        else:
            raise FileNotFoundError(f"找不到文献正文: {paper.source_file}")
    return path.read_text(encoding="utf-8")


def _parse_appendix_header(payload: str) -> dict:
    """``A Distant Supervision | 建议: yes | 理由: ...`` → 结构化元数据。"""

    parts = [item.strip() for item in payload.split("|")]
    title = parts[0] if parts else payload.strip()
    suggestion_match = _SUGGESTION.search(payload)
    reason_match = _REASON.search(payload)
    return {
        "title": title,
        "suggestion": suggestion_match.group(1).strip().lower() if suggestion_match else None,
        "reason": reason_match.group(1).strip() if reason_match else None,
    }


class _Parser:
    def __init__(self, paper: Paper) -> None:
        self.paper = paper
        self.blocks: list[dict] = []
        self.zone = ZONE_BODY
        self.headings: list[tuple[int, str]] = []
        self.instance = 0
        self.page: int | None = None
        self.appendix: dict | None = None
        self.order = 0
        self.table_index = 0

        self.paragraph: list[str] = []
        self.table_lines: list[str] = []
        self.formula: list[str] = []
        self.in_table = False
        self.in_formula = False

    # ---- 输出 -------------------------------------------------------------

    def _section_path(self) -> list[str]:
        return [title for _, title in self.headings]

    def _emit(self, block_type: str, content: str, **extra) -> None:
        content = content.strip()
        if not content:
            return
        self.order += 1
        block = {
            "order": self.order,
            "block_type": block_type,
            "content": content,
            "section": self.headings[-1][1] if self.headings else None,
            "section_path": self._section_path(),
            "section_instance_id": f"s{self.instance:04d}",
            "zone": self.zone,
            "page": self.page,
            "paper_id": self.paper.paper_id,
            "paper_title": self.paper.title,
        }
        if self.appendix:
            block["appendix"] = dict(self.appendix)
        block.update(extra)
        self.blocks.append(block)

    def flush_paragraph(self) -> None:
        text = "\n".join(self.paragraph).strip()
        self.paragraph = []
        if not text:
            return
        if self.zone == ZONE_REFERENCES:
            self._emit("reference_entry", " ".join(line.strip() for line in text.splitlines()))
        else:
            self._emit("paragraph", text)

    def flush_table(self) -> None:
        raw = "\n".join(self.table_lines).strip()
        self.table_lines = []
        if not raw:
            return
        conversion = convert_html_table(raw) if "<table" in raw.lower() else None
        self.table_index += 1
        if conversion is None:  # Markdown 管道表：原文即表示
            self._emit("table", raw, table={"index": self.table_index, "shape": None, "ok": True,
                                            "warnings": ["markdown_table"], "raw_html": raw,
                                            "cells": []})
            return
        self._emit(
            "table",
            conversion.markdown or raw,
            table={
                "index": self.table_index,
                "shape": list(conversion.shape),
                "ok": conversion.ok,
                "warnings": list(conversion.warnings),
                "used_parser": conversion.used_parser,
                "raw_html": conversion.raw_html,
                "cells": [
                    {
                        "row": cell.origin_row,
                        "col": cell.origin_col,
                        "rowspan": cell.rowspan,
                        "colspan": cell.colspan,
                        "text": cell.text,
                    }
                    for cell in conversion.cells
                ],
            },
        )

    def flush_formula(self) -> None:
        content = "\n".join(self.formula).strip()
        self.formula = []
        if content:
            self._emit("formula", content)

    # ---- 行处理 -----------------------------------------------------------

    def feed(self, lines: list[str]) -> list[dict]:
        for line in lines:
            self.handle_line(line)
        self.flush_paragraph()
        self.flush_table()
        if self.in_formula:
            self.flush_formula()
        for index, block in enumerate(self.blocks, start=1):
            block["block_id"] = f"{self.paper.paper_id}:B{index:04d}"
        return self.blocks

    def handle_line(self, line: str) -> None:
        stripped = line.strip()

        marker = _MARKER.match(stripped)
        if marker:
            self.on_marker(marker.group(1))
            return

        appendix = _APPENDIX_SECTION.match(stripped)
        if appendix:
            self.flush_paragraph()
            self.appendix = _parse_appendix_header(appendix.group(1))
            self.instance += 1
            return

        page_match = _PAGE.search(line)
        if page_match:
            self.flush_paragraph()
            self.flush_table()
            self.page = int(page_match.group(1))
            return

        if stripped == "$$":
            self.flush_paragraph()
            if self.in_formula:
                self.flush_formula()
                self.in_formula = False
            else:
                self.in_formula = True
            return

        if self.in_formula:
            self.formula.append(line)
            return

        if self.in_table:
            # 题注写在 TABLE_START..TABLE_END 之间、表格之后，必须先拆出来单独成块
            if _TABLE_CAPTION.match(stripped):
                self.flush_table()
                self._emit("table_caption", stripped)
                return
            if _FIGURE_CAPTION.match(stripped):
                self.flush_table()
                self._emit("figure_caption", stripped)
                return
            if "</table>" in stripped.lower():
                head, _, tail = line.partition("</table>")
                self.table_lines.append(head + "</table>")
                self.flush_table()
                self.in_table = False
                if tail.strip():
                    self.handle_line(tail)
                return
            self.table_lines.append(line)
            return

        if "<table" in stripped.lower():
            self.flush_paragraph()
            self.in_table = True
            head, _, tail = line.partition("<table")
            self.table_lines.append("<table" + tail)
            if "</table>" in tail.lower():
                self.flush_table()
                self.in_table = False
            return

        if stripped.startswith("|"):
            self.flush_paragraph()
            self.table_lines.append(line)
            return
        if self.table_lines:
            self.flush_table()

        heading = _HEADING.match(line)
        if heading:
            self.flush_paragraph()
            level = len(heading.group(1))
            title = heading.group(2).strip()
            while self.headings and self.headings[-1][0] >= level:
                self.headings.pop()
            self.headings.append((level, title))
            self.instance += 1
            # 无标记的文献只靠标题判断参考文献区；有标记时这里不产生副作用
            if _REFERENCE_HEADING.match(title):
                self.zone = ZONE_REFERENCES
            self._emit("heading", title, level=level)
            return

        if not stripped:
            self.flush_paragraph()
            return

        if self.zone != ZONE_REFERENCES:
            if _TABLE_CAPTION.match(stripped):
                self.flush_paragraph()
                self._emit("table_caption", stripped)
                return
            if _FIGURE_CAPTION.match(stripped):
                self.flush_paragraph()
                self._emit("figure_caption", stripped)
                return

        self.paragraph.append(line)

    def on_marker(self, name: str) -> None:
        self.flush_paragraph()
        self.flush_table()
        if name == "BODY_START":
            self.zone = ZONE_BODY
        elif name == "BODY_END":
            self.zone = ZONE_BODY
        elif name == "REFERENCES_START":
            self.zone = ZONE_REFERENCES
        elif name == "REFERENCES_END":
            self.zone = ZONE_BODY
        elif name == "FOOTNOTES_START":
            self.zone = ZONE_FOOTNOTES
        elif name == "FOOTNOTES_END":
            self.zone = ZONE_BODY
        elif name == "APPENDIX_START":
            self.zone = ZONE_APPENDIX
        elif name == "APPENDIX_END":
            self.zone = ZONE_BODY
            self.appendix = None
        elif name == "TABLE_START":
            self.in_table = True
            self.table_lines = []
        elif name == "TABLE_END":
            self.flush_table()
            self.in_table = False


def parse_document(paper: Paper, text: str | None = None) -> list[dict]:
    """解析一篇文献。``text`` 仅用于测试注入，正式脚本应读取 ``source_file``。"""

    raw = text if text is not None else _read_source(paper)
    blocks = _Parser(paper).feed(raw.splitlines())
    if text is None:
        attach_pages(blocks, resolve_source(paper.source_file), raw, paper.paper_id)
    return blocks
