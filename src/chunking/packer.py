"""子块与父块打包（FIX-4 / FIX-5 / FIX-6）。

- :func:`pack_children`：结构块 → 检索单元（子块）。``heading`` 不成块；
  ``reference_entry`` 走独立 ``:r`` 编号且不进索引。
- :func:`pack_parents`：子块 → 上下文单元（父块），按
  ``(zone, section_instance_id)`` 分组，不跨 zone、不跨实例、不跨「表 → 段落」强边界。

**死规则**：``overlap_prefix_chars`` 与 ``content_hash`` 必须由同一次
``_ChildPacker._flush`` 写入。二者分离，「去重叠可重建原文」的自校验就会失效。
"""

from __future__ import annotations

import hashlib
import re

from src.chunking.pages import locate_children, locate_parent
from src.chunking.splitter import split_sentences
from src.schemas.chunk import BlockType, Chunk
from src.text_utils import normalize_for_match

LEVEL_CHILD = "child"
LEVEL_PARENT = "parent"
LEVEL_REFERENCE = "reference"

#: 进检索索引的块类型（FINAL §5.6）
INDEXABLE_TYPES = frozenset(
    {
        BlockType.PARAGRAPH,
        BlockType.TABLE,
        BlockType.TABLE_CAPTION,
        BlockType.FIGURE_CAPTION,
    }
)

#: 独立成块、可超长按行切分的类型
LINE_TYPES = frozenset(
    {
        BlockType.TABLE,
        BlockType.TABLE_CAPTION,
        BlockType.FIGURE_CAPTION,
        BlockType.FORMULA,
    }
)

#: 表 ↔ 段落之间是强边界，父块不得跨越
_STRONG_PAIR = (BlockType.TABLE, BlockType.PARAGRAPH)


def is_substantive_short_paragraph(
    content: str,
    zone: str | None,
    *,
    min_chars: int = 90,
) -> bool:
    """正文区短段落是否属于「可索引的实质内容」（S30）。

    只对正文区的独立/短段落做例外放行：必须达到 ``min_chars``、有句末标点、
    含足够英文词与实体/技术锚点（缩写、数字、公式或句中大写专名），
    且不是邮箱/URL/作者单位/版式残片。附录与脚注仍按旧规则不进索引。
    """

    if zone != "body":
        return False
    text = (content or "").strip()
    if len(text) < min_chars:
        return False
    if "@" in text or "http" in text.lower():
        return False
    if text[-1] not in ".!?:":
        return False
    if not (text[0].isupper() or text[0] in "$•-–—" or text[0].isdigit()):
        return False
    words = re.findall(r"[A-Za-z]{2,}", text)
    if len(words) < 6 or sum(1 for word in words if word.islower()) < 3:
        return False
    tokens = text.split()
    has_proper_mid = any(
        len(token) > 1 and token[0].isupper() and token[1:].islower()
        for token in tokens[1:]
    )
    return bool(
        re.search(r"[A-Z]{2,}", text)
        or "$" in text
        or re.search(r"\d", text)
        or has_proper_mid
    )


def _content_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _chunk_uid(
    paper_id: str,
    zone: str | None,
    instance: str | None,
    block_id: str | None,
    row_range: str,
    content: str,
) -> str:
    """FIX-9 / G15：uid 必须带 ``zone|实例|块|行区间``。

    只用 ``paper_id + 内容哈希`` 会让「每片重复的表头」「同名节下重复出现的固定句」
    拿到相同 uid（实测 84 条撞车），跨版本对齐时会被误判成同一块。
    """

    payload = "|".join(
        [
            paper_id,
            str(zone or ""),
            str(instance or ""),
            str(block_id or ""),
            row_range,
            normalize_for_match(content),
        ]
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def _best_cut(text: str, limit: int) -> int:
    """硬切退让：优先分号，其次逗号，最后空格。"""

    window = text[:limit]
    for mark in (";", "；", ",", "，", " "):
        pos = window.rfind(mark)
        if pos >= limit * 0.5:
            return pos + 1  # 只切到分隔符之后，分隔符本身留给下一块，避免丢字符
    return limit


def _cut_at_cell(text: str, limit: int) -> int:
    """超宽表格行在单元格边界切，保留 ``|`` 及之后的分隔符给下一片。"""

    window = text[:limit]
    pos = window.rfind("|")
    if pos >= limit * 0.5:
        return pos + 1
    return _best_cut(text, limit)


def _cfg(config: dict) -> dict:
    """读取打包参数，全部给兜底默认值。"""

    def pick(key: str, default: int) -> int:
        value = config.get(key, default)
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    child_target = pick("child_target", 400)
    child_max = pick("child_max", 600)
    child_min = pick("child_min", 180)
    if child_max <= 0:
        raise ValueError("child_max 必须大于 0")
    if not 0 < child_target <= child_max:
        raise ValueError("child_target 必须落在 (0, child_max]")
    if child_min < 0:
        raise ValueError("child_min 不能为负")
    parent_target = pick("parent_target", 1200)
    parent_max = pick("parent_max", 1800)
    parent_min = pick("parent_min", 300)
    if parent_max <= 0 or not 0 < parent_target <= parent_max:
        raise ValueError("parent_target 必须落在 (0, parent_max]")
    if parent_min < 0:
        raise ValueError("parent_min 不能为负")
    return {
        "child_target": child_target,
        "child_min": child_min,
        "child_max": child_max,
        "child_overlap_min_chars": pick("child_overlap_min_chars", 40),
        "parent_target": parent_target,
        "parent_max": parent_max,
        "parent_min": parent_min,
        "min_indexable_chars": pick("min_indexable_chars", 180),
        "min_indexable_chars_structured": pick("min_indexable_chars_structured", 60),
        "substantive_short_min_chars": pick("substantive_short_min_chars", 90),
    }


class _ChildPacker:
    """单篇文献的子块打包器。"""

    def __init__(self, paper_id: str, cfg: dict) -> None:
        self.paper_id = paper_id
        self.cfg = cfg
        self.children: list[Chunk] = []
        self.seq = 0
        self.ref_seq = 0
        self.blocks_by_id: dict[str, list[Chunk]] = {}

    # ---- 输出 -------------------------------------------------------------

    def _flush(
        self,
        block: dict,
        content: str,
        overlap_prefix_chars: int,
        *,
        hard_split: bool = False,
        row_range: str = "",
    ) -> Chunk | None:
        """唯一写 ``overlap_prefix_chars`` 与 ``content_hash`` 的地方。"""

        if len(content) <= overlap_prefix_chars:
            return None  # 只有重叠、没有新增内容，不产块
        self.seq += 1
        digest = _content_hash(content)
        block_type = BlockType(block["block_type"])
        threshold = self.cfg["min_indexable_chars"]
        if block_type in {BlockType.TABLE, BlockType.TABLE_CAPTION, BlockType.FIGURE_CAPTION}:
            threshold = self.cfg["min_indexable_chars_structured"]
        substantive_short = (
            block_type is BlockType.PARAGRAPH
            and is_substantive_short_paragraph(
                content,
                block.get("zone"),
                min_chars=self.cfg["substantive_short_min_chars"],
            )
        )
        base_indexable = block_type in INDEXABLE_TYPES and (
            len(content.strip()) >= threshold or substantive_short
        )
        retrieval_scope = block.get("retrieval_scope")
        if retrieval_scope is not None:
            indexable = base_indexable and (retrieval_scope == "default")
        else:
            indexable = base_indexable
        uid = _chunk_uid(
            self.paper_id,
            block.get("zone"),
            block.get("section_instance_id"),
            block.get("block_id"),
            row_range,
            content,
        )
        metadata = {
            "level": LEVEL_CHILD,
            "parent_id": None,
            "content_hash": digest,
            "chunk_uid": uid,
            "row_range": row_range,
            "section_path": list(block.get("section_path") or []),
            "section_instance_id": block.get("section_instance_id"),
            "paper_title": block.get("paper_title"),
            "zone": block.get("zone"),
            "order": block.get("order"),
            "block_id": block.get("block_id"),
            "overlap_prefix_chars": overlap_prefix_chars,
            "hard_split": hard_split,
            "indexable": indexable,
        }
        if retrieval_scope is not None:
            metadata["purpose"] = block.get("purpose")
            metadata["retrieval_scope"] = retrieval_scope
            metadata["citation_scope"] = block.get("citation_scope")
            metadata["policy_source"] = block.get("policy_source")
            metadata["policy_unresolved"] = bool(block.get("policy_unresolved", False))
            if block.get("policy_section_id"):
                metadata["policy_section_id"] = block["policy_section_id"]
            if block.get("unresolved_reason"):
                metadata["unresolved_reason"] = block["unresolved_reason"]
            if block.get("source_lines"):
                metadata["source_lines"] = list(block["source_lines"])
            metadata["separate_indexable"] = bool(base_indexable and retrieval_scope == "separate")
        chunk = Chunk(
            chunk_id=f"{self.paper_id}:c{self.seq:04d}",
            paper_id=self.paper_id,
            content=content,
            section=block.get("section"),
            page=block.get("page"),
            block_type=block_type,
            metadata=metadata,
        )
        self.children.append(chunk)
        self.blocks_by_id.setdefault(str(block.get("block_id")), []).append(chunk)
        return chunk

    def _emit_reference(self, block: dict) -> None:
        content = str(block.get("content", "")).strip()
        if not content:
            return
        self.ref_seq += 1
        digest = _content_hash(content)
        ref_metadata = {
            "level": LEVEL_REFERENCE,
            "parent_id": None,
            "zone": block.get("zone", "references"),
            "order": block.get("order"),
            "block_id": block.get("block_id"),
            "overlap_prefix_chars": 0,
            "content_hash": digest,
            "chunk_uid": _chunk_uid(
                self.paper_id,
                block.get("zone", "references"),
                block.get("section_instance_id"),
                block.get("block_id"),
                "",
                content,
            ),
            "row_range": "",
            "indexable": False,
            "section_path": list(block.get("section_path") or []),
            "section_instance_id": block.get("section_instance_id"),
            "paper_title": block.get("paper_title"),
        }
        if "reference_meta" in block:
            ref_metadata["reference_meta"] = dict(block["reference_meta"])
        self.children.append(
            Chunk(
                chunk_id=f"{self.paper_id}:r{self.ref_seq:04d}",
                paper_id=self.paper_id,
                content=content,
                section=block.get("section"),
                page=block.get("page"),
                block_type=BlockType.REFERENCE_ENTRY,
                metadata=ref_metadata,
            )
        )

    # ---- 段落 -------------------------------------------------------------

    def _limit_sentences(self, sentences: list[str]) -> list[tuple[str, bool]]:
        """超 ``child_max`` 的单句按分号 → 逗号 → 空格退让，仍超则硬切。"""

        limit = self.cfg["child_max"]
        out: list[tuple[str, bool]] = []
        for sentence in sentences:
            if len(sentence) <= limit:
                out.append((sentence, False))
                continue
            rest = sentence
            while len(rest) > limit:
                cut = _best_cut(rest, limit)
                out.append((rest[:cut], True))
                rest = rest[cut:]
            if rest:
                out.append((rest, True))
        return out

    def _tail(self, buf: list[str]) -> str:
        """取下一块要重复的尾句；不足最小重叠长度则取末两句。"""

        joined = "".join(buf)
        if len(buf) >= 2 and len(buf[-1]) < self.cfg["child_overlap_min_chars"]:
            pair = buf[-2] + buf[-1]
            if len(pair) < len(joined):
                return pair
        tail = buf[-1]
        if len(tail) >= len(joined) or len(tail) >= self.cfg["child_max"]:
            return ""
        return tail

    def _feed_paragraph(self, block: dict) -> None:
        text = str(block.get("content", ""))
        pieces = self._limit_sentences(split_sentences(text))
        if not pieces:
            self._flush(block, text, 0)
            return
        buf: list[str] = []
        carry = 0
        hard = False
        for sentence, is_hard in pieces:
            if buf and len("".join(buf)) + len(sentence) > self.cfg["child_max"]:
                self._flush(block, "".join(buf), carry, hard_split=hard)
                tail = self._tail(buf)
                buf = [tail] if tail else []
                carry = len(tail)
                hard = False
            buf.append(sentence)
            hard = hard or is_hard
            if len("".join(buf)) >= self.cfg["child_target"]:
                if self._flush(block, "".join(buf), carry, hard_split=hard) is not None:
                    tail = self._tail(buf)
                    buf = [tail] if tail else []
                    carry = len(tail)
                    hard = False
        self._flush(block, "".join(buf), carry, hard_split=hard)

    # ---- 独立成块类型 -----------------------------------------------------

    def _feed_lines(self, block: dict, block_type: BlockType) -> None:
        content = str(block.get("content", ""))
        if len(content) <= self.cfg["child_max"]:
            self._flush(block, content, 0)
            return

        limit = self.cfg["child_max"]
        lines = content.split("\n")
        header: list[str] = []
        if block_type is BlockType.TABLE and len(lines) > 3:
            separator = lines[1].replace("|", "").strip()
            if lines[1].strip().startswith("|") and separator and set(separator) <= set("-: "):
                header = lines[:2]
        header_prefix = ("\n".join(header) + "\n") if header else ""
        # 表头过长说明首行本身就是超宽数据行，重复它只会把分片撑爆
        if len(header_prefix) > min(200, limit // 3):
            header = []
            header_prefix = ""
        body = lines[len(header):]

        # 把正文拆成「原文连续片段」：行尾换行留在上一片，超宽行按单元格切
        units: list[tuple[str, int]] = []
        for row, line in enumerate(body):
            text = line if row == len(body) - 1 else line + "\n"
            while len(text) > limit:
                cut = _cut_at_cell(text, limit)
                units.append((text[:cut], row))
                text = text[cut:]
            if text:
                units.append((text, row))

        def _range(start_row: int, end_row: int) -> str:
            return f"{start_row}" if start_row == end_row else f"{start_row}-{end_row}"

        group: list[str] = []
        group_rows: list[int] = []
        size = len(header_prefix)
        first = True
        for unit, row in units:
            if group and size + len(unit) > limit:
                self._flush(
                    block,
                    header_prefix + "".join(group),
                    0 if first else len(header_prefix),
                    row_range=_range(group_rows[0], group_rows[-1]),
                )
                first = False
                group = []
                group_rows = []
                size = len(header_prefix)
            group.append(unit)
            group_rows.append(row)
            size += len(unit)
        if group:
            self._flush(
                block,
                header_prefix + "".join(group),
                0 if first else len(header_prefix),
                row_range=_range(group_rows[0], group_rows[-1]),
            )

    # ---- 入口 -------------------------------------------------------------

    def _merge_short_tail(self, block_id: str) -> None:
        """块尾新增内容 < ``child_min`` 且上一块能容纳时，并入上一块。

        合并后 ``prev.content + last.content[carry:]`` 仍是原文连续片段，
        「去重叠可重建」不受影响；``child_min`` 因此不是空参数。
        """

        parts = self.blocks_by_id.get(block_id) or []
        if len(parts) < 2:
            return
        last = parts[-1]
        carry = int(last.metadata.get("overlap_prefix_chars", 0))
        if len(last.content) - carry >= self.cfg["child_min"]:
            return
        previous = parts[-2]
        merged = previous.content + last.content[carry:]
        if len(merged) > self.cfg["child_max"]:
            return
        digest = _content_hash(merged)
        previous.content = merged
        previous.metadata["content_hash"] = digest
        previous.metadata["chunk_uid"] = _chunk_uid(
            self.paper_id,
            previous.metadata.get("zone"),
            previous.metadata.get("section_instance_id"),
            previous.metadata.get("block_id"),
            str(previous.metadata.get("row_range") or ""),
            merged,
        )
        parts.pop()
        self.children.remove(last)

    def feed(self, blocks: list[dict]) -> list[Chunk]:
        for block in blocks:
            block_type = BlockType(block["block_type"])
            if block_type is BlockType.HEADING:
                continue  # G6：标题只进 section_path
            if block_type is BlockType.REFERENCE_ENTRY:
                self._emit_reference(block)
                continue
            if not str(block.get("content", "")).strip():
                continue
            if block_type is BlockType.PARAGRAPH:
                self._feed_paragraph(block)
            elif block_type in LINE_TYPES:
                self._feed_lines(block, block_type)
            else:
                self._flush(block, str(block["content"]).strip(), 0)
            if block_type is BlockType.PARAGRAPH:
                self._merge_short_tail(str(block.get("block_id")))

        # 独立成段且短于 child_min 的子块：留着才能重建原文，但不进索引。
        # 典型是作者名残片、表头尾行、“..” 这类版式噪声（S22 实测 53 字符作者块排第 1）。
        for parts in self.blocks_by_id.values():
            if (
                len(parts) == 1
                and parts[0].block_type is BlockType.PARAGRAPH
                and int(parts[0].metadata.get("overlap_prefix_chars", 0)) == 0
                and len(parts[0].content.strip()) < self.cfg["child_min"]
                and not is_substantive_short_paragraph(
                    parts[0].content,
                    parts[0].metadata.get("zone"),
                    min_chars=self.cfg["substantive_short_min_chars"],
                )
            ):
                parts[0].metadata["indexable"] = False
                if "separate_indexable" in parts[0].metadata:
                    parts[0].metadata["separate_indexable"] = False

        child_seq = 0
        ref_seq = 0
        for chunk in self.children:
            if chunk.metadata.get("level") == LEVEL_REFERENCE:
                ref_seq += 1
                chunk.chunk_id = f"{self.paper_id}:r{ref_seq:04d}"
            else:
                child_seq += 1
                chunk.chunk_id = f"{self.paper_id}:c{child_seq:04d}"

        for parts in self.blocks_by_id.values():
            total = len(parts)
            for index, chunk in enumerate(parts, start=1):
                chunk.metadata["part_index"] = index
                chunk.metadata["part_count"] = total
        locate_children(blocks, self.children)
        return self.children


def _attach_captions(children: list[Chunk], distance: int = 2) -> None:
    """题注吸附到同篇最近的 ``table``（FINAL §5.6）。

    只写 ``metadata.caption_for`` / ``caption_chunk_id`` / ``caption_text``，
    **不合并 content**，两张块各自保留可检索性。

    约束：
    - 只在同一 ``paper_id`` 内关联，避免跨论文污染；
    - 优先吸附到题注**之后**最近的表格（语料里常见「题注在表前」），
      若没有再回退到题注之前最近的表格；
    - ``by_block`` 按 ``(paper_id, block_id)`` 索引，覆盖表格分片。
    """

    by_paper: dict[str, list[Chunk]] = {}
    paper_order: list[str] = []
    for child in children:
        paper_id = str(child.paper_id)
        if paper_id not in by_paper:
            by_paper[paper_id] = []
            paper_order.append(paper_id)
        by_paper[paper_id].append(child)

    for paper_id in paper_order:
        _attach_captions_one_paper(by_paper[paper_id], distance=distance)


def _attach_captions_one_paper(children: list[Chunk], distance: int = 2) -> None:
    by_block: dict[str, list[Chunk]] = {}
    for child in children:
        if child.metadata.get("level") == LEVEL_CHILD and child.metadata.get("block_id"):
            key = "%s::%s" % (child.paper_id, child.metadata["block_id"])
            by_block.setdefault(key, []).append(child)

    for index, child in enumerate(children):
        if child.metadata.get("level") != LEVEL_CHILD:
            continue
        if child.block_type is not BlockType.TABLE_CAPTION:
            continue
        order = child.metadata.get("order")

        def _gap_ok(table: Chunk, *, forward: bool) -> bool:
            other = table.metadata.get("order")
            if isinstance(order, int) and isinstance(other, int):
                if forward:
                    return 0 <= other - order <= distance
                return 0 <= order - other <= distance
            return True

        target = None
        for candidate in children[index + 1 :]:
            if candidate.metadata.get("level") != LEVEL_CHILD:
                continue
            if candidate.block_type is BlockType.TABLE and _gap_ok(candidate, forward=True):
                target = candidate
                break
        if target is None:
            for candidate in reversed(children[:index]):
                if candidate.metadata.get("level") != LEVEL_CHILD:
                    continue
                if candidate.block_type is BlockType.TABLE and _gap_ok(candidate, forward=False):
                    target = candidate
                    break
        if target is None:
            continue

        key = "%s::%s" % (target.paper_id, target.metadata.get("block_id"))
        for part in by_block.get(key, [target]):
            part.metadata["caption_text"] = child.content
            part.metadata["caption_chunk_id"] = child.chunk_id
        child.metadata["caption_for"] = target.metadata.get("block_id")
        child.metadata["caption_chunk_id"] = target.chunk_id



def pack_children(blocks: list[dict], config: dict | None = None) -> list[Chunk]:
    """结构块 → 子块。按 ``paper_id`` 分组，篇内编号 ``c0001`` 起。"""

    cfg = _cfg(config or {})
    per_paper: dict[str, list[dict]] = {}
    order: list[str] = []
    for block in blocks:
        paper_id = str(block["paper_id"])
        if paper_id not in per_paper:
            per_paper[paper_id] = []
            order.append(paper_id)
        per_paper[paper_id].append(block)

    children: list[Chunk] = []
    for paper_id in order:
        children.extend(_ChildPacker(paper_id, cfg).feed(per_paper[paper_id]))
    _attach_captions(children)
    return children


def _parent_type(members: list[Chunk]) -> BlockType:
    total = sum(len(item.content) for item in members)
    table = sum(len(item.content) for item in members if item.block_type is BlockType.TABLE)
    if total and table / total > 0.7:
        return BlockType.TABLE
    return BlockType.PARAGRAPH


def _strong_boundary(previous: BlockType, current: BlockType) -> bool:
    return {previous, current} == set(_STRONG_PAIR)


def pack_parents(children: list[Chunk], config: dict | None = None) -> list[Chunk]:
    """子块 → 父块（上下文单元），并回填 ``metadata.parent_id``。

    分组键是 ``(zone, section_instance_id)``，不是 ``section_path``：正文与附录
    都可能出现同名 ``Experiments``，只用路径会把不连续内容并成一个父块。
    """

    cfg = _cfg(config or {})
    target = cfg["parent_target"]
    hard_max = cfg["parent_max"]
    floor = cfg["parent_min"]

    def total(items: list[Chunk]) -> int:
        return sum(len(item.content) for item in items)

    groups: list[list[Chunk]] = []
    buf: list[Chunk] = []

    def close() -> None:
        nonlocal buf
        if buf:
            groups.append(list(buf))
            buf = []

    for child in children:
        meta = child.metadata
        if meta.get("level") != LEVEL_CHILD:
            close()  # 引用条目没有父块
            continue
        if buf:
            last = buf[-1]
            same_group = (
                last.paper_id == child.paper_id
                and last.metadata.get("zone") == meta.get("zone")
                and last.metadata.get("section_instance_id") == meta.get("section_instance_id")
                and last.metadata.get("retrieval_scope") == meta.get("retrieval_scope")
                and last.metadata.get("citation_scope") == meta.get("citation_scope")
                and last.metadata.get("purpose") == meta.get("purpose")
            )
            if (
                not same_group
                or _strong_boundary(last.block_type, child.block_type)
                or total(buf) + len(child.content) > hard_max
            ):
                close()
        buf.append(child)
        if total(buf) >= target:
            close()
    close()

    merged: list[list[Chunk]] = []
    for group in groups:
        if merged:
            prev = merged[-1]
            same_group = (
                prev[-1].paper_id == group[0].paper_id
                and prev[-1].metadata.get("zone") == group[0].metadata.get("zone")
                and prev[-1].metadata.get("section_instance_id")
                == group[0].metadata.get("section_instance_id")
                and prev[-1].metadata.get("retrieval_scope") == group[0].metadata.get("retrieval_scope")
                and prev[-1].metadata.get("citation_scope") == group[0].metadata.get("citation_scope")
                and prev[-1].metadata.get("purpose") == group[0].metadata.get("purpose")
            )
            if same_group and total(group) < floor and total(prev) + total(group) <= hard_max:
                prev.extend(group)
                continue
        merged.append(group)

    parents: list[Chunk] = []
    counter: dict[str, int] = {}
    for group in merged:
        head = group[0]
        paper_id = head.paper_id
        counter[paper_id] = counter.get(paper_id, 0) + 1
        parent_id = f"{paper_id}:p{counter[paper_id]:04d}"
        content = "\n".join(item.content for item in group)
        digest = _content_hash(content)
        parent_meta = {
            "level": LEVEL_PARENT,
            "child_ids": [item.chunk_id for item in group],
            "chunk_uid": f"{paper_id}:p{digest[:12]}",
            "content_hash": digest,
            "section_path": list(head.metadata.get("section_path") or []),
            "section_instance_id": head.metadata.get("section_instance_id"),
            "zone": head.metadata.get("zone"),
            "paper_title": head.metadata.get("paper_title"),
            "indexable": False,
            "overlap_prefix_chars": 0,
        }
        if "retrieval_scope" in head.metadata:
            parent_meta["purpose"] = head.metadata.get("purpose")
            parent_meta["retrieval_scope"] = head.metadata.get("retrieval_scope")
            parent_meta["citation_scope"] = head.metadata.get("citation_scope")
            parent_meta["policy_source"] = head.metadata.get("policy_source")
            parent_meta["policy_unresolved"] = bool(head.metadata.get("policy_unresolved", False))
            if head.metadata.get("policy_section_id"):
                parent_meta["policy_section_id"] = head.metadata["policy_section_id"]
        parents.append(
            Chunk(
                chunk_id=parent_id,
                paper_id=paper_id,
                content=content,
                section=head.section,
                block_type=_parent_type(group),
                metadata=parent_meta,
            )
        )
        locate_parent(parents[-1], group)
        for item in group:
            item.metadata["parent_id"] = parent_id
    return parents


def reconstruct_block(children: list[Chunk]) -> str:
    """按 ``part_index`` 拼接、按 ``overlap_prefix_chars`` 去重后的文本。"""

    ordered = sorted(children, key=lambda item: int(item.metadata.get("part_index", 1)))
    return "".join(
        item.content[int(item.metadata.get("overlap_prefix_chars", 0)):] for item in ordered
    )
