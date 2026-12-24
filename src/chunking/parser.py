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
        self.paragraph_lines: list[int] = []
        self.table_lines: list[str] = []
        self.table_line_nums: list[int] = []
        self.formula: list[str] = []
        self.formula_line_nums: list[int] = []
        self.in_table = False
        self.in_formula = False
        self.current_line = 0
        self._block_spans: list[tuple[int, int]] = []

    # ---- 输出 -------------------------------------------------------------

    def _section_path(self) -> list[str]:
        return [title for _, title in self.headings]

    def _emit(self, block_type: str, content: str, *, _span: tuple[int, int] | None = None, **extra) -> None:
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
        span = _span if _span is not None else (self.current_line, self.current_line)
        self._block_spans.append(span)

    def flush_paragraph(self) -> None:
        text = "\n".join(self.paragraph).strip()
        span = (self.paragraph_lines[0], self.paragraph_lines[-1]) if self.paragraph_lines else None
        self.paragraph = []
        self.paragraph_lines = []
        if not text:
            return
        if self.zone == ZONE_REFERENCES:
            self._emit("reference_entry", " ".join(line.strip() for line in text.splitlines()), _span=span)
        else:
            self._emit("paragraph", text, _span=span)

    def flush_table(self) -> None:
        raw = "\n".join(self.table_lines).strip()
        span = (self.table_line_nums[0], self.table_line_nums[-1]) if self.table_line_nums else None
        self.table_lines = []
        self.table_line_nums = []
        if not raw:
            return
        conversion = convert_html_table(raw) if "<table" in raw.lower() else None
        self.table_index += 1
        if conversion is None:  # Markdown 管道表：原文即表示
            self._emit("table", raw, _span=span, table={"index": self.table_index, "shape": None, "ok": True,
                                            "warnings": ["markdown_table"], "raw_html": raw,
                                            "cells": []})
            return
        self._emit(
            "table",
            conversion.markdown or raw,
            _span=span,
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
        span = (self.formula_line_nums[0], self.formula_line_nums[-1]) if self.formula_line_nums else None
        self.formula = []
        self.formula_line_nums = []
        if content:
            self._emit("formula", content, _span=span)

    # ---- 行处理 -----------------------------------------------------------

    def feed(self, lines: list[str]) -> list[dict]:
        for lineno, line in enumerate(lines, start=1):
            self.current_line = lineno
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
            self.formula_line_nums.append(self.current_line)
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
                self.table_line_nums.append(self.current_line)
                self.flush_table()
                self.in_table = False
                if tail.strip():
                    self.handle_line(tail)
                return
            self.table_lines.append(line)
            self.table_line_nums.append(self.current_line)
            return

        if "<table" in stripped.lower():
            self.flush_paragraph()
            self.in_table = True
            head, _, tail = line.partition("<table")
            self.table_lines.append("<table" + tail)
            self.table_line_nums.append(self.current_line)
            if "</table>" in tail.lower():
                self.flush_table()
                self.in_table = False
            return

        if stripped.startswith("|"):
            self.flush_paragraph()
            self.table_lines.append(line)
            self.table_line_nums.append(self.current_line)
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
        self.paragraph_lines.append(self.current_line)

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


def _apply_reference_metadata(blocks: list[dict], references_map: dict) -> None:
    """将上游 references.json 映射信息挂载到 ZONE_REFERENCES 的原始块上。"""
    ref_blocks = [b for b in blocks if b["block_type"] == "reference_entry"]
    excluded_by_raw = {
        int(item["raw_block_index"]): item
        for item in references_map.get("excluded_blocks") or []
    }
    anchor_entries: dict[int, dict] = {}
    continuation_of: dict[int, tuple[int, int]] = {}
    for entry in references_map.get("entries") or []:
        raws = [int(x) for x in entry.get("raw_blocks") or []]
        if not raws:
            continue
        anchor = int(entry.get("anchor_raw_block") or raws[0])
        anchor_entries[anchor] = entry
        for extra in raws[1:]:
            continuation_of[extra] = (anchor, int(entry["logical_index"]))

    for pos, block in enumerate(ref_blocks, start=1):
        if pos in excluded_by_raw:
            excl = excluded_by_raw[pos]
            block["reference_meta"] = {
                "operation": "excluded",
                "raw_blocks": [pos],
                "anchor_raw_block": pos,
                "kind": excl.get("kind"),
                "reason": excl.get("reason"),
                "source_lines": excl.get("source_lines"),
            }
        elif pos in anchor_entries:
            entry = anchor_entries[pos]
            block["reference_meta"] = {
                "operation": entry.get("operation", "single"),
                "logical_index": int(entry["logical_index"]),
                "raw_blocks": [int(x) for x in entry["raw_blocks"]],
                "anchor_raw_block": pos,
                "legacy_entity_id": entry.get("legacy_entity_id"),
                "printed_number": entry.get("printed_number"),
                "source_lines": entry.get("source_lines"),
                "parts": list(entry.get("parts") or [block["content"]]),
                "joined_text": entry.get("joined_text") or block["content"],
                "join_reason": entry.get("join_reason"),
                "status": entry.get("status", "auto"),
            }
        elif pos in continuation_of:
            anchor, logical_idx = continuation_of[pos]
            block["reference_meta"] = {
                "operation": "continuation_of",
                "anchor_raw_block": anchor,
                "logical_index": logical_idx,
                "raw_blocks": [pos],
            }


def _apply_section_policies(
    blocks: list[dict],
    block_spans: list[tuple[int, int]],
    review_doc: dict,
) -> None:
    """将上游 review.json 中的区段用途与检索/引用策略精确传递到每个结构块。"""
    sections = list(review_doc.get("sections") or [])

    def _find_section(span: tuple[int, int]) -> dict | None:
        start_ln, end_ln = span
        matched = []
        for sec in sections:
            sl = sec.get("source_lines")
            if sl and len(sl) == 2 and sl[0] is not None and sl[1] is not None:
                if int(sl[0]) <= start_ln <= int(sl[1]):
                    matched.append((int(sl[1]) - int(sl[0]), sec))
        if not matched:
            return None
        # 若区间嵌套，优先取最窄（最具体子节）区间
        matched.sort(key=lambda item: item[0])
        return matched[0][1]

    for block, span in zip(blocks, block_spans):
        zone = block.get("zone")
        block["source_lines"] = [span[0], span[1]]
        if zone == ZONE_BODY:
            block["purpose"] = "body"
            block["retrieval_scope"] = "default"
            block["citation_scope"] = "paper"
            block["policy_source"] = "body_default"
            block["policy_unresolved"] = False
            continue
        if zone == ZONE_REFERENCES:
            block["purpose"] = "references"
            block["retrieval_scope"] = "excluded"
            block["citation_scope"] = "none"
            block["policy_source"] = "references_default"
            block["policy_unresolved"] = False
            continue
        if zone == ZONE_FOOTNOTES:
            block["purpose"] = "body"
            block["retrieval_scope"] = "default"
            block["citation_scope"] = "paper"
            block["policy_source"] = "footnotes_default"
            block["policy_unresolved"] = False
            continue
        if zone == ZONE_APPENDIX:
            sec = _find_section(span)
            if sec is None:
                # 新版元数据模式下，附录区未被任何有效裁决区间覆盖的块禁止静默放行
                block["purpose"] = "unclassified"
                block["retrieval_scope"] = "unresolved"
                block["citation_scope"] = "unresolved"
                block["policy_source"] = "unresolved"
                block["policy_unresolved"] = True
                block["unresolved_reason"] = "附录块未匹配到 review.json 中的有效分节区间"
                continue
            eff = sec.get("effective_policy")
            if eff and not sec.get("policy_unresolved"):
                block["purpose"] = eff["purpose"]
                block["retrieval_scope"] = eff["retrieval"]
                block["citation_scope"] = eff["citation_scope"]
                block["policy_source"] = sec.get("policy_source") or "self_decision"
                block["policy_section_id"] = sec.get("section_id")
                block["policy_unresolved"] = False
            else:
                block["purpose"] = (sec.get("proposal") or {}).get("purpose") or "unclassified"
                block["retrieval_scope"] = "unresolved"
                block["citation_scope"] = "unresolved"
                block["policy_source"] = "unresolved"
                block["policy_section_id"] = sec.get("section_id")
                block["policy_unresolved"] = True
                block["unresolved_reason"] = sec.get("unresolved_reason") or "该附录节尚无有效裁决"


def parse_document(
    paper: Paper,
    text: str | None = None,
    *,
    review_metadata: dict | None = None,
) -> list[dict]:
    """解析一篇文献。``text`` 仅用于测试注入，正式脚本应读取 ``source_file``。"""

    raw = text if text is not None else _read_source(paper)
    parser = _Parser(paper)
    blocks = parser.feed(raw.splitlines())
    if text is None:
        attach_pages(blocks, resolve_source(paper.source_file), raw, paper.paper_id)
    if review_metadata and isinstance(review_metadata.get("references"), dict):
        _apply_reference_metadata(blocks, review_metadata["references"])
    if review_metadata and isinstance(review_metadata.get("review"), dict):
        _apply_section_policies(blocks, parser._block_spans, review_metadata["review"])
    return blocks
