"""C CITES 通道：正文引用 × 参考文献条目，零模型（FINAL §6.2）。

**目标不是「只连语料内 19 篇」**。CITES 指向本文引用过的**外部文献**
（``{paper_id}_CITEDnnn``），建边要求「正文有引用 + 参考文献有条目 + 身份可确认」
三者同时满足。基线 P001 的 48 条 CITES 正是 48 个被引 Paper 实体，
若改成只连语料内，P001 只会剩 1 条（Guu 2020），整条通道失去意义。

三处实测逼出来的规则：

1. **括号平衡扫描**。纯正则排除嵌套会漏 ``(Ferrucci (2012); Moldovan et al. (2003), inter alia)``；
   P001 全库 565 条引用里 6 处嵌套（1%），用栈处理一行式代价。
2. **narrative 形式**。``Ferrucci (2012)`` / ``Das et al. (2019)`` 的姓氏在括号**外面**，
   只扫括号内会漏掉 7/48 条；要回看括号前的文本取作者。
3. **一个标记对应多条条目**。``Wang et al., 2019, 2018`` 与 ``Yang et al., 2019a,b``
   分别指向 2 条参考条目，必须展开成多个身份键，否则漏 2/48 条。

``CITED`` 编号按**参考文献原始顺序**（第 n 条 → ``CITED{n:03d}``），
与解析成败无关——这样编号与「References 第 n 条」严格对应，便于人工回溯。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.extraction.references_parser import (
    ReferenceIdentity,
    build_number_index,
    build_reference_index,
    parse_reference,
)

CHANNEL_C = "C"

CITED_PREFIX = "_CITED"

EXTRA_NAME = re.compile(
    r"(?<![\w-])(?P<name>(?:(?i:de|van|der|von|le|la)\s+)*[A-ZÀ-Ž][\w'-]+"
    r"(?: (?:Research|Team|AI|Foundation|Institute))?)"
    r"(?:\s+et al\.?|\s+and\s+[A-ZÀ-Ž][\w'-]+)?(?:['’]s)?"
    r"(?:,\s*|\s+)(?P<open>\()?(?P<year>(?:19|20)\d{2})(?P<suffix>[a-z])?(?(open)\))"
    r"(?!\w)"
)

#: 年份：``2019`` 或 ``2019a``。
YEAR_TOKEN = re.compile(r"\b(19|20)\d{2}[a-z]?\b")
YEAR_CORE = re.compile(r"((?:19|20)\d{2})([a-z])?")

#: 姓氏核心词与介词前缀（``Van der Maaten`` / ``De Cao`` / ``Le Scao``）。
_SURNAME_CORE = r"[A-Z\u00C0-\u024F][\w\u00C0-\u024F'\-]*"
_SURNAME = rf"(?:(?i:de|den|der|di|da|del|la|le|van|von|dos|du)\s+)*{_SURNAME_CORE}"

#: part 开头的大写词视作姓氏（``Asai et al., 2020`` / ``Baudiš and Šedivý, 2015``）。
#: 前缀 ``e.g.,`` / ``i.e.,`` 后面**还有一个空格**——漏掉它会让
#: ``(e.g., Shrivastava and Li (2014); …)`` 整条取不到姓氏（P001 实测漏 1/48）。
LEADING_NAME = re.compile(
    r"^\s*(?:(?:e\.g\.|i\.e\.|see|cf\.)[,\s]+)?(" + _SURNAME + ")"
)

#: 拆 part 时要去掉的引导语，去掉后 part 本身就是干净的证据片段。
LEAD_PREFIX = re.compile(r"^\s*(?:e\.g\.|i\.e\.|see|cf\.)[,\s]+", re.IGNORECASE)

#: narrative 形式：括号前紧邻的作者串（``Das et al.`` / ``Ferrucci`` / ``Robertson and Zaragoza``）。
TRAILING_AUTHOR = re.compile(
    r"(?<![A-Za-z\u00C0-\u024F])("
    + _SURNAME
    + r"(?:\s+et\s+al\.?)?(?:\s+and\s+"
    + _SURNAME
    + r")?)\s*$"
)

#: 年份后紧跟的 `` ,b`` 形式（``2019a,b``）——同一年的第二个后缀。
LIST_SUFFIX = re.compile(r"^\s*,\s*([a-z])\b")

#: 这些词出现在括号前时不是作者（``In (2019)`` 这类排版噪声）。
NOT_A_NAME = frozenset({"in", "of", "the", "and", "see", "eg", "cf", "section", "table", "figure"})

#: 数字引用：``[31]`` / ``$[31]$`` / ``$^{[99]}$`` / ``[31, 32]`` / ``[31-33]``。
#: 只匹配纯数字，因此不会误吃 markdown 链接 ``[text](url)``；后面紧跟 ``(`` 的也排除。
#: 7/19 篇（P002/P004/P008/P011/P012/P017/P018）用这种格式，是它们唯一的引用写法。
NUMERIC_CITE = re.compile(r"\$?\[\s*\^?\{?(\d{1,3}(?:\s*[,;–—−\-]\s*\d{1,3})*)\}?\^?\s*\]\$?(?!\s*\()")
SUPERSCRIPT = re.compile(r"\$\^\{(\d{1,3}(?:\s*[,;–—−\-]\s*\d{1,3})*)\}\$|[¹²³⁴⁵⁶⁷⁸⁹⁰]{1,3}")

#: 区间形式 ``[31-33]``。
NUMERIC_RANGE = re.compile(r"(\d{1,3})\s*[–—−\-]\s*(\d{1,3})")

#: 单个标记最多展开几个编号：``[1-999]`` 这类异常不能把产物撑爆。
MAX_NUMERIC_EXPAND = 20


@dataclass(frozen=True)
class CitationKey:
    """一个待匹配的引用身份。``surface`` 是落进证据的原文片段。"""

    surname: str
    year: int
    suffix: str | None
    surface: str

    @property
    def key(self) -> tuple[str, int, str | None]:
        return (self.surname.casefold(), self.year, self.suffix)

    @property
    def year_text(self) -> str:
        return f"{self.year}{self.suffix or ''}"


@dataclass(frozen=True)
class CitationSpan:
    """一对括号的内容与位置。``surface`` 已补全 narrative 的作者前缀。"""

    start: int
    end: int
    inner: str
    surface: str


@dataclass(frozen=True)
class NumericCitation:
    """一个数字引用标记。``surface`` 是落进证据的原文片段（``[31]`` / ``$[31]$``）。"""

    number: int
    surface: str


@dataclass
class CitesResult:
    entities: list[dict] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    coverage: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# 扫描
# ---------------------------------------------------------------------------


def scan_citations(text: str) -> list[CitationSpan]:
    """栈式括号平衡扫描，返回全部最外层括号对（含嵌套）。

    不配对的 ``)`` 被忽略；未闭合的 ``(`` 不会产生 span（不猜它到哪结束）。
    """

    spans: list[CitationSpan] = []
    depth = 0
    start = -1

    for index, char in enumerate(text):
        if char == "(":
            if depth == 0:
                start = index
            depth += 1
        elif char == ")":
            if depth == 0:
                continue  # 多余右括号
            depth -= 1
            if depth == 0 and start >= 0:
                inner = text[start + 1 : index]
                spans.append(
                    CitationSpan(
                        start=start,
                        end=index + 1,
                        inner=inner,
                        surface=_complete_surface(text, start, index + 1, inner),
                    )
                )
                start = -1

    return spans


def _complete_surface(text: str, start: int, end: int, inner: str) -> str:
    """括号内只有年份时，把括号前的作者补进 surface（narrative 形式）。

    ``… by Ferrucci (2012)`` → surface ``Ferrucci (2012)``，与基线证据一致。
    """

    if LEADING_NAME.match(inner):
        return inner.strip()
    match = TRAILING_AUTHOR.search(text[:start])
    if match is None:
        return text[start:end]
    author = match.group(1).strip()
    return f"{author} {text[start:end]}".strip()


def _first_author_surname(author_text: str) -> str | None:
    """``Van der Maaten and Hinton`` → 第一作者姓 ``Van der Maaten``。"""

    cleaned = re.sub(
        r"\s+et\s+al\.?.*$", "", str(author_text or ""), flags=re.IGNORECASE
    ).strip()
    cleaned = re.split(r"\s+and\s+", cleaned, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    return cleaned or None


def parse_citation_parts(span: CitationSpan) -> list[CitationKey]:
    """把一对括号拆成多条引用身份。

    按 ``;`` 拆多引用；每条再展开年份列表与后缀列表。
    """

    keys: list[CitationKey] = []
    for part in span.inner.split(";"):
        keys.extend(_keys_of_part(part.strip(), span))
    return keys


def _keys_of_part(part: str, span: CitationSpan) -> list[CitationKey]:
    """一个 part → 一个或多个身份键。

    证据 surface 精确到 part（``e.g., Shrivastava and Li (2014)`` → 去掉引导语），
    而不是整对括号——否则一条多引用标记会让多条边共用同一段长文本作证据。
    """

    cleaned = LEAD_PREFIX.sub("", part).strip()
    years = list(YEAR_TOKEN.finditer(cleaned))
    if not years:
        return []

    surname = None
    lead = LEADING_NAME.match(cleaned)
    if lead is not None:
        candidate = lead.group(1)
        if candidate.casefold() not in NOT_A_NAME:
            surname = candidate
    surface = cleaned
    if surname is None:
        # 纯年份 part（``(2012)``）：姓氏来自 narrative 前缀，证据用补全后的整段
        author = TRAILING_AUTHOR.match(span.surface.split("(")[0] + " ")
        if author is not None:
            surname = _first_author_surname(author.group(1))
        surface = span.surface
    if surname is None:
        return []

    keys: list[CitationKey] = []
    for match in years:
        core = YEAR_CORE.match(match.group(0))
        if core is None:
            continue
        year = int(core.group(1))
        suffix = core.group(2)
        keys.append(CitationKey(surname, year, suffix, surface))
        # ``2019a,b``：同一年的第二个后缀
        listed = LIST_SUFFIX.match(cleaned[match.end() :])
        if listed is not None:
            keys.append(CitationKey(surname, year, listed.group(1), surface))
    return keys


def _expand_numbers(inner: str) -> list[int]:
    """``31`` / ``31, 32`` / ``31-33`` → 编号列表。"""

    def emit(part: str) -> list[int]:
        part = part.strip()
        if not part.isdigit():
            return []
        return [int(part)]

    numbers: list[int] = []
    for item in re.split("[,;]", inner):
        match = NUMERIC_RANGE.fullmatch(item.strip())
        if match is not None:
            low, high = int(match.group(1)), int(match.group(2))
            if low <= high:
                numbers.extend(range(low, min(high, low + MAX_NUMERIC_EXPAND - 1) + 1))
            continue
        numbers.extend(emit(item))
    return numbers[:MAX_NUMERIC_EXPAND]


def scan_numeric_citations(text: str, *, superscript=False) -> list[NumericCitation]:
    """扫描数字引用标记，返回逐个编号的引用（区间/列表已展开）。"""

    citations: list[NumericCitation] = []
    for match in NUMERIC_CITE.finditer(text):
        surface = match.group(0)
        for number in _expand_numbers(match.group(1)):
            citations.append(NumericCitation(number=number, surface=surface))
    if superscript:
        for match in SUPERSCRIPT.finditer(text):
            digits = match[1] or match[0].translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789"))
            citations.extend(NumericCitation(i, match[0]) for i in _expand_numbers(digits))
    return citations


def collect_citation_keys(text: str, *, extended=False) -> list[CitationKey]:
    """一块文本的全部引用身份（去重保序）。"""

    seen: set[tuple[str, int, str | None]] = set()
    keys: list[CitationKey] = []
    for span in scan_citations(text):
        for key in parse_citation_parts(span):
            if key.key in seen:
                continue
            seen.add(key.key)
            keys.append(key)
    if extended:
        for match in EXTRA_NAME.finditer(text):
            key = CitationKey(match["name"], int(match["year"]), match["suffix"], match[0])
            if key.key not in seen and key.surname.lower() not in NOT_A_NAME:
                seen.add(key.key)
                keys.append(key)
    return keys


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def query_example_citations(chunks: list, *, superscript: bool = False) -> list[dict]:
    """单独查询明确标注为 example 的引用事件（只读查询，绝不生成论文 CITES）。"""
    events: list[dict] = []
    for chunk in chunks:
        meta = getattr(chunk, "metadata", {}) or {}
        if meta.get("citation_scope") != "example":
            continue
        text = getattr(chunk, "content", "")
        if not isinstance(text, str):
            continue
        for key in collect_citation_keys(text, extended=True):
            events.append({
                "kind": "author_year",
                "chunk_id": getattr(chunk, "chunk_id", None),
                "section": getattr(chunk, "section", None),
                "section_id": meta.get("policy_section_id"),
                "surface": key.surface,
                "surname": key.surname,
                "year": key.year,
            })
        for num in scan_numeric_citations(text, superscript=superscript):
            events.append({
                "kind": "numeric",
                "chunk_id": getattr(chunk, "chunk_id", None),
                "section": getattr(chunk, "section", None),
                "section_id": meta.get("policy_section_id"),
                "surface": num.surface,
                "number": num.number,
            })
    return events


def build_cites(
    paper_id: str,
    chunks: list,
    *,
    corrections: dict | None = None,
    corpus_titles: dict | None = None,
    superscript=False,
    citation_scope: str = "paper",
) -> CitesResult:
    """从切块产物建 CITES 子图。``chunks`` 为该篇的 ``Chunk`` 列表。"""

    from src.extraction.alias import normalized_key
    extended = corrections is not None
    references = [c for c in chunks if _block_type(c) == "reference_entry"]
    raw_body_candidates = [
        c
        for c in chunks
        if (_block_type(c) in ("paragraph", "table_caption", "figure_caption")
            or (extended and _block_type(c) == "table"))
        and str((getattr(c, "metadata", {}) or {}).get("zone") or "") != "references"
    ]
    body = []
    example_scope_blocks = 0
    excluded_scope_blocks = 0
    unresolved_scope_blocks = 0
    for c in raw_body_candidates:
        meta = getattr(c, "metadata", {}) or {}
        cscope = meta.get("citation_scope")
        if cscope is None:
            # 无策略元数据的旧版切块保持兼容
            body.append(c)
        elif cscope == citation_scope:
            body.append(c)
        elif cscope == "example":
            example_scope_blocks += 1
        elif cscope == "unresolved":
            unresolved_scope_blocks += 1
        else:
            excluded_scope_blocks += 1

    result = CitesResult()
    coverage = {
        "reference_entries": len(references),
        "matched": 0,
        "unparseable": 0,
        "ambiguous": 0,
        "not_cited": 0,
        "not_processed": 0,
        "citation_marks": 0,
    }

    identities: list[ReferenceIdentity] = []
    failed: list[str] = []
    # 编号按参考文献原始顺序，与解析成败无关；若切块携带上游有效映射（reference_meta），
    # 直接读取逻辑条目并跳过启发式续块合并，历史 K1 裁决仍按 anchor_raw_block 对齐。
    ordered: list[tuple[int, ReferenceIdentity | None, object]] = []
    joined: dict[int, str] = {}
    mapped_parts: dict[int, list[str]] = {}
    mapped_info: dict[int, dict] = {}
    has_ref_map = any(
        isinstance((getattr(c, "metadata", {}) or {}).get("reference_meta"), dict)
        for c in references
    )
    if has_ref_map:
        excluded_count = 0
        joined_count = 0
        for position, chunk in enumerate(references, start=1):
            rmeta = (getattr(chunk, "metadata", {}) or {}).get("reference_meta") or {}
            op = rmeta.get("operation")
            if op == "excluded":
                excluded_count += 1
                continue
            if op == "continuation_of":
                continue
            anchor = int(rmeta.get("anchor_raw_block") or position)
            text = str(rmeta.get("joined_text") or getattr(chunk, "content", ""))
            parts = list(rmeta.get("parts") or [getattr(chunk, "content", "")])
            if op == "join":
                joined_count += 1
            mapped_parts[anchor] = parts
            mapped_info[anchor] = rmeta
            identity = (
                parse_reference(text, position=anchor, extended=extended)
                if isinstance(text, str)
                else None
            )
            ordered.append((anchor, identity, chunk))
            if identity is None:
                failed.append(str(text)[:120])
            else:
                identities.append(identity)
        coverage["reference_map_used"] = True
        coverage["logical_entries"] = len(ordered)
        coverage["excluded_blocks"] = excluded_count
        coverage["continuations"] = joined_count
    else:
        for position, chunk in enumerate(references, start=1):
            if position in joined:
                continue
            text = getattr(chunk, "content", "")
            if extended and position < len(references):
                tail = references[position].content
                # 上游按页截断的作者名单或年份，保留首块序号，两个原文片段分别定位。
                if (text.endswith(",") or re.match(r"^\(?[12]\d{3}[.)]", tail)
                        or re.search(r"\. (?:19|20)\d{2}\.$", text) and "arXiv preprint" in tail):
                    if not tail.startswith("[") and parse_reference(text + " " + tail, extended=True):
                        joined[position + 1] = tail
                        text += " " + tail
            identity = (
                parse_reference(text, position=position, extended=extended) if isinstance(text, str) else None
            )
            ordered.append((position, identity, chunk))
            if identity is None:
                failed.append(str(text)[:120])
            else:
                identities.append(identity)
        if extended:
            coverage["continuations"] = len(joined)

    coverage["unparseable"] = len(failed)
    index = build_reference_index(identities)

    # ---- 正文引用 → References 位置 ---------------------------------------

    # 数字引用按编号映射位置，不按位置硬对：条目缺条时 ``[31]`` 仍指向标着 ``[31]``
    # 的那一条。映射本身有问题（编号重复）时 ``number_map`` 为空，数字引用一律不建边。
    number_map, number_problems = build_number_index(identities)

    #: 位置 → 证据 surface（去重保序）。名字引用与数字引用在这一层合流，
    #: 同一条目被两种写法同时引用时只建一条边。
    position_hits: dict[int, list[str]] = {}
    #: 未对上的引用：名字型按身份键去重，数字型按编号去重，避免逐标记刷 review。
    unresolved_name: dict[tuple[str, int, str | None], CitationKey] = {}
    unresolved_number: dict[int, NumericCitation] = {}
    numeric_marks = 0

    def record(position: int, surface: str) -> None:
        bucket = position_hits.setdefault(position, [])
        if surface not in bucket:
            bucket.append(surface)

    for chunk in body:
        text = getattr(chunk, "content", "")
        if not isinstance(text, str):
            continue
        originals = collect_citation_keys(text)
        candidates = collect_citation_keys(text, extended=True) if extended else originals
        for key in candidates:
            if extended and key.surface not in text:
                continue
            # 无括号年份也可能是日期。只有书目中确有对应作者和年份才采纳。
            if key not in originals and key.key not in index:
                continue
            coverage["citation_marks"] += 1
            hits = index.get(key.key) or []
            if len(hits) == 1:
                record(hits[0].position, key.surface)
            else:
                unresolved_name.setdefault(key.key, key)
        for numeric in scan_numeric_citations(text, superscript=superscript):
            coverage["citation_marks"] += 1
            numeric_marks += 1
            position = number_map.get(numeric.number)
            if position is None:
                unresolved_number.setdefault(numeric.number, numeric)
                continue
            record(position, numeric.surface)

    resolved = set()
    for pos, correction in (corrections or {}).items():
        surface = correction.get("surface")
        if surface is not None:
            if not surface.strip() or not any(surface in c.content for c in body):
                raise ValueError(f"{paper_id} 引文 {pos} 在正文中无法逐字定位 {surface!r}")
            position_hits[int(pos)] = [surface]
            resolved.add(surface)

    # ---- 建边 -------------------------------------------------------------

    relation_seq = 0
    for position, identity, chunk in ordered:
        if identity is None:
            if position in position_hits:
                # 条目解析不出身份、却在正文被引用：不能连同引用一起静默丢
                result.reviews.append(
                    _review(
                        paper_id,
                        len(result.reviews) + 1,
                        issue_type="citation_matching",
                        description=(
                            f"References 第{position}条被正文引用，但条目解析不出"
                            "作者/年份，未建 CITES 实体。"
                        ),
                        entity_ids=[],
                        suggestion="人工核对该条目的作者与年份，补入解析规则或手工建边。",
                        details={
                            "position": position,
                            "surfaces": position_hits.get(position) or [],
                            "raw": str(getattr(chunk, "content", ""))[:160],
                        },
                    )
                )
            continue
        entity_id = f"{paper_id}{CITED_PREFIX}{position:03d}"
        surfaces = position_hits.get(position) or []
        correction = (corrections or {}).get(str(position), {})
        if correction.get("decision") == "REJECTED":
            coverage["rejected"] = coverage.get("rejected", 0) + 1
            continue

        unmatched = correction.get("decision") == "NOT_CITED"
        if unmatched:
            surfaces = []
        evidence_body = None
        if surfaces:
            evidence_body = {
                "evidence_text": surfaces[0],
                "section": _section_of(body, surfaces[0]),
                "page": None,
                "source_location": "正文引用标记",
                "source_channel": CHANNEL_C,
            }

        reference_evidence = {
            "evidence_text": str(getattr(chunk, "content", "")),
            "section": "References",
            "page": None,
            "source_location": f"参考文献第{position}条",
            "source_field": "references",
            "source_channel": CHANNEL_C,
        }

        if position in mapped_parts:
            reference_parts = [
                {**reference_evidence, "evidence_text": part}
                for part in mapped_parts[position]
            ]
        else:
            reference_parts = [reference_evidence]
            if position + 1 in joined:
                reference_parts.append({**reference_evidence, "evidence_text": joined[position + 1]})
        entity = {
            "entity_id": entity_id,
            "canonical_name": correction.get("resolved_target") or identity.title or f"{identity.surname} {identity.year_text}",
            "entity_type": "Paper",
            "aliases": [surfaces[0]] if surfaces else [],
            "description": f"被引论文，References 第{position}条。",
            "evidence": reference_parts.copy(),
            "external": True,
        }
        if position in mapped_info:
            info = mapped_info[position]
            entity["reference_mapping"] = {
                "logical_index": info.get("logical_index"),
                "raw_blocks": info.get("raw_blocks"),
                "printed_number": info.get("printed_number"),
                "source_lines": info.get("source_lines"),
                "operation": info.get("operation"),
            }
        if evidence_body is not None:
            entity["evidence"].insert(0, evidence_body)

        if extended:
            entity["reference_position"] = position
            target = correction.get("cited_corpus_paper_id") or (corpus_titles or {}).get(
                normalized_key(entity["canonical_name"]))
            if target and target != paper_id:
                entity["cited_corpus_paper_id"] = target
        result.entities.append(entity)

        if evidence_body is None:
            coverage["not_cited"] += 1
            if unmatched:
                entity["unmatched_reference"] = True
                continue
            result.reviews.append(
                _review(
                    paper_id,
                    len(result.reviews) + 1,
                    issue_type="citation_matching",
                    description=(
                        f"References 第{position}条（{identity.surname} "
                        f"{identity.year_text}）在正文未找到对应引用标记，未建 CITES。"
                    ),
                    entity_ids=[entity_id],
                    suggestion="核对正文是否以别的形式引用（缩写、机构名），或该条目确未被引用。",
                    details={"position": position, "surname": identity.surname},
                )
            )
            continue

        # K1 的 decision 来自已签署工作表的 human_decision。
        human = (correction.get("k1_id") or correction.get("verified_by") == "human"
                 or correction.get("decided_by") == "human")
        relation_seq += 1
        result.relations.append(
            {
                "relation_id": f"{paper_id}_R{relation_seq:03d}",
                "source_entity_id": f"{paper_id}_PAPER",
                "target_entity_id": entity_id,
                "relation_type": "CITES",
                "origin": "citation_matched",
                "verified_by": "human" if human else "agent" if correction else "none",
                "basis": correction.get("basis", ""),
                "evidence": [evidence_body, *reference_parts],
                "confidence": "high",
            }
        )
        coverage["matched"] += 1

    # ---- 正文有引用、条目未对上 ------------------------------------------

    for key, mark in unresolved_name.items():
        if any(surface in mark.surface or mark.surface in surface for surface in resolved):
            continue
        hits = index.get(key) or []
        # 歧义看「同姓同年有几个候选」，不是「精确键命中几条」：正文写 ``(Yang, 2019)``
        # 而条目是 ``2019a`` / ``2019b`` 时，精确键为空，但确实是有歧义。
        ambiguous = _surname_year_has_candidates(index, key)
        coverage["ambiguous" if ambiguous else "not_processed"] += 1
        result.reviews.append(
            _review(
                paper_id,
                len(result.reviews) + 1,
                issue_type="citation_matching",
                description=(
                    f"正文引用 {key[0]} {key[1]} 在参考文献中"
                    + (
                        "有多个同姓同年候选，无法确认身份。"
                        if ambiguous
                        else "找不到对应条目。"
                    )
                ),
                entity_ids=[],
                suggestion="人工比对标题与作者列表后补建 CITES。",
                details={
                    "surface": mark.surface,
                    "surname": key[0],
                    "year": key[1],
                    "suffix": key[2],
                    "candidates": [item.title for item in hits if item.title],
                },
            )
        )

    if unresolved_number:
        coverage["not_processed"] += len(unresolved_number)
        if not number_map:
            # 编号索引整体不可用：发一条汇总，不按标记数量刷 review
            result.reviews.append(
                _review(
                    paper_id,
                    len(result.reviews) + 1,
                    issue_type="citation_matching",
                    description=(
                        f"该篇有 {len(unresolved_number)} 个数字引用编号，但参考文献"
                        "编号无法建立映射，全部未建边。"
                    ),
                    entity_ids=[],
                    suggestion="核对 References 的 [n] 编号是否连续且唯一。",
                    details={
                        "numbers": sorted(unresolved_number)[:40],
                        "surfaces": sorted({m.surface for m in unresolved_number.values()}),
                        "problems": number_problems,
                    },
                )
            )
        else:
            for number in sorted(unresolved_number):
                citation = unresolved_number[number]
                result.reviews.append(
                    _review(
                        paper_id,
                        len(result.reviews) + 1,
                        issue_type="citation_matching",
                        description=(
                            f"正文数字引用 {citation.surface} 指向 [{number}]，"
                            "但参考文献中没有该编号的条目。"
                        ),
                        entity_ids=[],
                        suggestion="核对编号区间是否超出参考文献条数，或该条目被切块丢失。",
                        details={"number": number, "surface": citation.surface},
                    )
                )

    coverage["numeric_marks"] = numeric_marks
    coverage["numeric_entries"] = len(number_map)
    coverage["number_problems"] = number_problems
    if example_scope_blocks or excluded_scope_blocks or unresolved_scope_blocks:
        example_events = query_example_citations(chunks, superscript=superscript)
        coverage["example_scope_blocks"] = example_scope_blocks
        coverage["example_citation_events"] = len(example_events)
        coverage["excluded_scope_blocks"] = excluded_scope_blocks
        coverage["unresolved_policy_blocks"] = unresolved_scope_blocks

    result.coverage = coverage
    return result


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _block_type(chunk) -> str:
    value = getattr(chunk, "block_type", "")
    return getattr(value, "value", value)


def _section_of(body: list, surface: str) -> str | None:
    for chunk in body:
        text = getattr(chunk, "content", "")
        if isinstance(text, str) and surface in text:
            return getattr(chunk, "section", None)
    return None


def _surname_year_has_candidates(index: dict, key: tuple[str, int, str | None]) -> bool:
    """同姓同年是否有多条候选（歧义），用于把 review 的措辞说准。"""

    surname, year, _suffix = key
    count = sum(
        1
        for candidate_key in index
        if candidate_key[0] == surname and candidate_key[1] == year
    )
    return count > 1


def _review(
    paper_id: str,
    seq: int,
    *,
    issue_type: str,
    description: str,
    entity_ids: list[str],
    suggestion: str,
    details: dict,
) -> dict:
    return {
        "item_id": f"{paper_id}_REV{seq:03d}",
        "issue_type": issue_type,
        "description": description,
        "related_entity_ids": list(entity_ids),
        "evidence": [],
        "review_suggestion": suggestion,
        "metadata": {"channel": CHANNEL_C, "auto_fixed": False, **details},
    }
