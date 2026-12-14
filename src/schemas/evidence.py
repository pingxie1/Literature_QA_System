"""证据对象与可引用性判定（FIX-3）。

图谱里每条实体、每条关系都必须能回到原文。但 ``data/extraction`` 里的 ``evidence``
并非全部可用：``paper.doi``、``paper.venue`` 这类书目字段下放的是抽取流程自己的
校对注记（例如「文本中 'doi' 出现次数为 0」），它们描述的是抽取过程，不是文献内容。

``is_quotable`` 只依据「字段路径 + 文本形态」判定，不调用任何模型，因此可复现、
可单测。判据顺序（先命中先返回）：

1. 字段被 ``denylist_fields`` 拒绝（书目字段一律不可作证据）
2. 字段不在 ``source_whitelist`` 内（未知字段默认拒绝，``strict_whitelist=False`` 时降级为放行）
3. 文本命中校对注记形态（「出现次数」「全文未出现」等）
4. 归一化后不足 ``MIN_QUOTE_CHARS`` 个字符

第 2 条默认放行，是因为实测存在少量真实语义字段（如 ``abstract``）未在原始白名单中；
审计脚本会把这类条目单列，供人工确认后再决定是否收紧。
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from src.text_utils import normalize_for_match

#: 证据文本下限。``relation_processor`` 已用同一阈值拒绝过短证据，此处保持一致。
MIN_QUOTE_CHARS = 8

#: 可作为证据来源的字段路径（``paper.`` 前缀与列表下标在比较前会被去掉）。
DEFAULT_SOURCE_WHITELIST: tuple[str, ...] = (
    "paper.title",
    "paper.abstract",
    "paper.authors",
    "paper.research_question",
    "paper.method.proposed",
    "paper.method.used_not_proposed",
    "paper.task",
    "paper.datasets",
    "paper.metrics",
    "paper.results_summary",
    "paper.innovations",
    "paper.limitations",
    "paper.key_numbers",
)

#: 书目字段：只记录出处元信息，其中的文本是校对注记，不得作证据。
DEFAULT_DENYLIST_FIELDS: tuple[str, ...] = (
    "paper.venue",
    "paper.doi",
    "paper.year",
    "paper.arxiv_id",
    "paper.arxiv_version",
)

_INDEX = re.compile(r"\[\d+\]")

#: 校对注记形态。刻意写得窄：正常文献句子不会出现「出现次数为 0」这类说法。
_NOTE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"出现次数"),
    re.compile(r"未检索到"),
    re.compile(r"全文未出现"),
    re.compile(r"^文本中"),
    re.compile(r"^(无|none|null|n/?a|不明|未知)$", re.IGNORECASE),
    re.compile(r"^[\s\-—–…·.]+$"),
)

#: 拒收原因码，写进 ``review_items`` 与审计报告。
REJECT_DENIED_FIELD = "denied_field"
REJECT_NOT_WHITELISTED = "field_not_whitelisted"
REJECT_NOTE_TEXT = "proofreading_note"
REJECT_TOO_SHORT = "too_short"


def canonical_field(path: str | None) -> str:
    """把 ``paper.method.proposed[2]`` 归一化成 ``method.proposed``。"""

    if not path:
        return ""
    stripped = _INDEX.sub("", path).strip()
    if stripped.startswith("paper."):
        stripped = stripped[len("paper.") :]
    return stripped


class EvidencePolicy(BaseModel):
    """证据字段策略。字段全部有默认值，旧 ``config.yaml`` 不加配置也能运行。"""

    source_whitelist: list[str] = Field(
        default_factory=lambda: list(DEFAULT_SOURCE_WHITELIST)
    )
    denylist_fields: list[str] = Field(
        default_factory=lambda: list(DEFAULT_DENYLIST_FIELDS)
    )
    #: ``True`` 时白名单外一律拒收；默认 ``False``，未知字段放行但在审计中单列。
    strict_whitelist: bool = False
    min_quote_chars: int = MIN_QUOTE_CHARS


DEFAULT_POLICY = EvidencePolicy()


def reject_reason(
    quote: str, field: str | None, policy: EvidencePolicy | None = None
) -> str | None:
    """返回拒收原因码；可引用时返回 ``None``。"""

    active = policy or DEFAULT_POLICY
    canonical = canonical_field(field)

    denied = {canonical_field(item) for item in active.denylist_fields}
    if canonical in denied:
        return REJECT_DENIED_FIELD

    allowed = {canonical_field(item) for item in active.source_whitelist}
    if active.strict_whitelist and canonical not in allowed:
        return REJECT_NOT_WHITELISTED

    text = normalize_for_match(quote)
    if not text:
        return REJECT_TOO_SHORT
    if len(text) < active.min_quote_chars:
        return REJECT_TOO_SHORT
    for pattern in _NOTE_PATTERNS:
        if pattern.search(text):
            return REJECT_NOTE_TEXT
    return None


def is_quotable(
    quote: str, field: str | None, policy: EvidencePolicy | None = None
) -> bool:
    """证据是否可用于图谱。``field`` 传 extraction JSON 中的字段路径。"""

    return reject_reason(quote, field, policy) is None


def field_is_whitelisted(field: str | None, policy: EvidencePolicy | None = None) -> bool:
    """字段是否在已知可信集合内。用于区分「拒收」与「未知字段待确认」。"""

    active = policy or DEFAULT_POLICY
    return canonical_field(field) in {
        canonical_field(item) for item in active.source_whitelist
    }


class Evidence(BaseModel):
    """一条可追溯证据。

    ``page`` 无法从语料确认时必须为 ``None``（规范十二.4），推断值只允许写进
    ``attributes`` 一类旁路字段，不得伪装成真实页码。
    """

    evidence_text: str
    section: str | None = None
    page: int | None = None
    source_location: str | None = None

    #: extraction 中的来源字段路径，如 ``paper.method.proposed[0]``。
    source_field: str | None = None
    #: 证据的文本表示：``raw_md`` | ``table_markdown`` | ``table_html``。
    representation: str = "raw_md"
    #: 所属结构块编号，如 ``P001:B0007``。
    block_id: str | None = None
    #: 覆盖该证据的子块，可多个（跨块证据）。
    chunk_ids: list[str] = Field(default_factory=list)
    parent_id: str | None = None
    #: 块内字符偏移：``{"start": int, "end": int, "unit": "block_char"}``。
    quote_anchor: dict | None = None
    #: 表格证据的单元格坐标：``{"table_idx", "row", "col", "rowspan", "colspan"}``。
    table_cell: dict | None = None

    def matches(self, haystack: str) -> bool:
        """证据是否为 ``haystack`` 的连续子串（表格证据请改用 ``table_cell`` 校验）。"""

        needle = normalize_for_match(self.evidence_text)
        return bool(needle) and needle in normalize_for_match(haystack)
