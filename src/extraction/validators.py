"""图谱校验器 R1–R15（FINAL §6.5，FIX-3 / FIX-10 / FIX-2 已落）。

设计边界（务必先读，改规则前先读）：

1. **R1 只证明证据真实存在**，不证明证据支持该关系。语义支持由 R12 与人工作业分担。
   把 R1 写成语义校验，会把「原文有这句话但没支持这个论断」误判为「证据不存在」。
2. **R1a / R1b 走两条路**。正文证据在**块**（不是子块）里判归一化子串，跨子块边界不算错；
   表格证据**禁止**要求子串命中（`79,168  58,880` 永远匹配不上 `| 79,168 | 58,880 |`），
   必须走 `locate_quote` 的 `table_cell` 分支并回填坐标。
3. **R12 按 profile 分档**（本轮实测后新增，见下方 ``R12`` 说明）。
   FIX-2 的 ``coupled_applied_to`` 是**建边约束**（先找到同句证据才建边），不是验收约束。
   对人工产物按字面执行会 15/15 全灭，而 S15 的判据是「P001 人工产物 0 error」。
   因此：``auto`` 档要求全部非 Paper 端共现并拒边；``manual`` 档只记 review，不判 error。
4. **R5 / R10 统一口径（FIX-10）**：有 `Other` 就置 `Other`，没有就置 `null`，
   并且**一定**留 review 记录，不存在「静默修正」或「直接拒绝」两条路。
5. 校验器**不修改入参**。所有修正在深拷贝上完成，修正结果由 ``report.patched_doc`` 带走。

执行顺序（R5 必须早于 R10，R11/R1 必须早于 R9）：

    R3 ID → R8 端点存在 → R2 类型矩阵 → R11 字段白名单 → R1 证据定位
    → R9 空证据 → R7 CITES 双证据 → R12 证据耦合
    → R5 枚举 → R13 去重 → R14 孤立 → R10 分类完整性 → R4 贡献依据与互斥 → R6 统计一致
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field

from src.text_utils import normalize_for_match

# ---------------------------------------------------------------------------
# 级别与 profile
# ---------------------------------------------------------------------------

LEVEL_ERROR = "error"
LEVEL_WARNING = "warning"
LEVEL_INFO = "info"

#: 人工产物：证据由人选、人已复核，R12 降为 review（理由见模块 docstring 第 3 条）。
PROFILE_MANUAL = "manual"
#: 自动产物：A/B/C 通道生成，R12 为 error 并拒边。
PROFILE_AUTO = "auto"

#: 关系来源标记。A/C 通道从 extraction 字段直映射，B 通道由 LLM 产出。
_CHANNEL_VALUES = ("A", "B", "C")

# ---------------------------------------------------------------------------
# R3：ID 规则（FINAL §4.2）
# ---------------------------------------------------------------------------

ID_ENTITY = re.compile(r"^P\d{3}_(PAPER|A\d{3}|M\d{3}|T\d{3}|D\d{3}|MET\d{3}|CITED\d{3})$")
ID_RELATION = re.compile(r"^P\d{3}_R\d{3}$")
ID_REVIEW = re.compile(r"^P\d{3}_REV\d{3}$")

# ---------------------------------------------------------------------------
# R2：端点类型矩阵（FINAL §4.1，不得协商）
# ---------------------------------------------------------------------------

RELATION_SIGNATURE: dict[str, tuple[str, str | tuple[str, ...]]] = {
    "AUTHORED_BY": ("Paper", "Author"),
    "PROPOSES": ("Paper", ("Method", "Dataset", "Metric")),
    "USES": ("Paper", "Method"),
    "APPLIED_TO": ("Method", "Task"),
    "USES_DATASET": ("Paper", "Dataset"),
    "EVALUATES_WITH": ("Paper", "Metric"),
    "CITES": ("Paper", "Paper"),
    "DEFINED_AS": ("Method", "Method"),
}

# ---------------------------------------------------------------------------
# R5：枚举白名单（FINAL §4.1）
# ---------------------------------------------------------------------------

ENTITY_TYPES = frozenset({"Paper", "Author", "Method", "Task", "Dataset", "Metric"})

METHOD_CATEGORIES = frozenset(
    {
        "Retrieval_Model",
        "Retrieval_Algorithm",
        "Language_Model",
        "Training_Strategy",
        "Loss_Function",
        "Data_Preprocessing",
        "Index_Tool",
        "Fusion_Method",
        "System_Architecture",
        "Other",
    }
)
METRIC_CATEGORIES = frozenset(
    {"Retrieval_Quality", "Answer_Quality", "Efficiency", "Other"}
)
USES_ROLES = frozenset(
    {
        "baseline_retrieval",
        "backbone_model",
        "indexing_tool",
        "negative_sampling",
        "data_preprocessing",
        "experimental_baseline",
        "ablation_component",
        "fusion_component",
        "other",
    }
)
PROPOSES_ROLES = frozenset({"proposed_contribution"})
CONFIDENCES = frozenset({"high", "medium", "low"})

#: 枚举字段 → (允许值, 非法值兜底)。兜底为 `None` 表示该字段**没有** `Other` 逃逸口。
ENUM_FIELDS: dict[str, tuple[frozenset[str], str | None]] = {
    "entity_type": (ENTITY_TYPES, None),
    "method_category": (METHOD_CATEGORIES, "Other"),
    "metric_category": (METRIC_CATEGORIES, "Other"),
    "confidence": (CONFIDENCES, None),
}

# ---------------------------------------------------------------------------
# R12：需要证据耦合的关系（起点为 Paper 时对 Paper 端豁免）
# ---------------------------------------------------------------------------

COUPLED_RELATIONS = frozenset({"DEFINED_AS", "APPLIED_TO", "USES_DATASET", "EVALUATES_WITH"})

#: `Paper` 端点在本篇正文里**结构上不可见**（论文不会自称标题），要求其共现等于让
#: `USES_DATASET` / `EVALUATES_WITH` 永远无法通过。故仅对非 Paper 端要求共现。
COUPLING_EXEMPT_TYPES = frozenset({"Paper"})

# ---------------------------------------------------------------------------
# R1：标题类证据豁免
# ---------------------------------------------------------------------------

#: 这些 section / source_location 标明证据取自论文题名，题名不进正文，只能比对元数据。
TITLE_LOCATIONS = frozenset({"论文标题", "标题", "title", "Title", "题目"})

#: 未命中分档：ratio 来自 `locator.near_miss`，用于把三类原因分开写。
NEAR_MISS_TRUNCATED = "truncated_quote"
NEAR_MISS_PARAPHRASED = "paraphrased_quote"
NEAR_MISS_ABSENT = "quote_not_found"

TRUNCATED_RATIO = 0.95
PARAPHRASED_RATIO = 0.60


# ---------------------------------------------------------------------------
# 报告结构
# ---------------------------------------------------------------------------


@dataclass
class Issue:
    """一条校验结论。``level`` 决定它是阻塞项还是提示项。"""

    rule: str
    level: str
    code: str
    message: str
    target_id: str | None = None
    details: dict = field(default_factory=dict)

    @property
    def blocking(self) -> bool:
        return self.level == LEVEL_ERROR

    def as_dict(self) -> dict:
        return {
            "rule": self.rule,
            "level": self.level,
            "code": self.code,
            "message": self.message,
            "target_id": self.target_id,
            "details": self.details,
        }


@dataclass
class ValidationContext:
    """校验所需的语料侧输入。全部可选，缺省时由 ``build_context`` 补齐。"""

    paper_id: str
    paper_title: str | None = None
    blocks: list[dict] = field(default_factory=list)
    children: list = field(default_factory=list)
    policy: object | None = None
    profile: str = PROFILE_MANUAL


@dataclass
class ValidationReport:
    paper_id: str
    profile: str
    issues: list[Issue] = field(default_factory=list)
    patched_doc: dict | None = None
    stats: dict = field(default_factory=dict)

    # ---- 分类视图 ---------------------------------------------------------

    @property
    def errors(self) -> list[Issue]:
        return [issue for issue in self.issues if issue.level == LEVEL_ERROR]

    @property
    def warnings(self) -> list[Issue]:
        return [issue for issue in self.issues if issue.level == LEVEL_WARNING]

    def by_rule(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for issue in self.issues:
            counts[issue.rule] = counts.get(issue.rule, 0) + 1
        return dict(sorted(counts.items()))

    def failed_rules(self) -> list[str]:
        """出现 error 的规则编号，S15 判据看这个。"""

        return sorted({issue.rule for issue in self.errors})

    def summary(self) -> str:
        head = (
            f"{self.paper_id} profile={self.profile} "
            f"error={len(self.errors)} warning={len(self.warnings)}"
        )
        if self.stats:
            head += " " + json.dumps(self.stats, ensure_ascii=False, sort_keys=True)
        if not self.issues:
            return head + "\n  R1–R15 全部通过"
        lines = [head]
        for issue in self.issues[:40]:
            mark = "ERROR" if issue.blocking else issue.level.upper()
            target = f" @{issue.target_id}" if issue.target_id else ""
            lines.append(f"  [{mark}] {issue.rule} {issue.code}{target}: {issue.message}")
        if len(self.issues) > 40:
            lines.append(f"  …… 另有 {len(self.issues) - 40} 条")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

_DASHES = {"\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212"}


def _evidence_list(item: dict) -> list[dict]:
    value = item.get("evidence")
    return value if isinstance(value, list) else []


def _iter_evidence(entities: list[dict], relations: list[dict]):
    """遍历全部证据。

    必须迭代 ``list(...)`` 快照：R11/R1 会在遍历中把证据从原列表里移除，
    直接迭代原列表会让紧随其后的证据被跳过（连续两条坏证据只抓到一条）。
    """

    for entity in entities:
        for ev in list(_evidence_list(entity)):
            yield entity, "entity", ev
    for relation in relations:
        for ev in list(_evidence_list(relation)):
            yield relation, "relation", ev


def _short(text: str, limit: int = 90) -> str:
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def _name_spans(text: str, name: str) -> list[tuple[int, int]]:
    """返回 ``name`` 在 ``text`` 中的所有匹配区间。

    词边界用于含大写字母的专有名词/缩写（``EM`` 不得命中 ``system``）；
    纯小写长名按精确子串找位置。位置是**原始小写文本**上的下标，用于判断两段
    提及是否互相包含。
    """

    if not text or not name:
        return []
    raw = text.lower()
    lowered = name.lower()
    normalized = normalize_for_match(name)
    if not normalized:
        return []
    if any(char.isupper() for char in name) or len(normalized) < 4:
        pattern = r"(?<![a-z0-9])" + re.escape(lowered) + r"(?![a-z0-9])"
        return [(match.start(), match.end()) for match in re.finditer(pattern, raw)]
    spans: list[tuple[int, int]] = []
    start = raw.find(lowered)
    while start != -1:
        spans.append((start, start + len(lowered)))
        start = raw.find(lowered, start + 1)
    return spans


def mentions(text: str, names: list[str]) -> bool:
    """``text`` 是否提及 ``names`` 中任一名称。"""

    return any(_name_spans(text, name) for name in names if name)


def mentioned_independently(text: str, target: dict, others: list[dict]) -> bool:
    """``target`` 是否被**独立**提及——其匹配区间不得被其他端点的区间完整包住。

    没有这一层，``Task='Passage Retrieval'`` 会因 ``Method='Dense Passage Retrieval'``
    含同样的词而误判为「任务也出现了」，R12 就形同虚设（P001 的 M001/T001 正是此情形）。
    """

    spans = [span for name in _names_of(target) for span in _name_spans(text, name)]
    if not spans:
        return False
    others_spans = [
        span for other in others for name in _names_of(other) for span in _name_spans(text, name)
    ]
    for span in spans:
        contained = any(
            outer[0] <= span[0] and span[1] <= outer[1] and outer != span
            for outer in others_spans
        )
        if not contained:
            return True
    return False


def _names_of(entity: dict) -> list[str]:
    names = [entity.get("canonical_name") or ""]
    names.extend(entity.get("aliases") or [])
    return [name for name in names if name]


def infer_profile(doc: dict) -> str:
    """推断产物来源：evidence 带 A/B/C 通道标记即为自动产物。"""

    generation = doc.get("generation") or {}
    for key in ("channel", "channels", "source_channel"):
        value = generation.get(key)
        if isinstance(value, str) and value.upper() in _CHANNEL_VALUES:
            return PROFILE_AUTO
        if isinstance(value, list) and any(
            str(item).upper() in _CHANNEL_VALUES for item in value
        ):
            return PROFILE_AUTO
    for _owner, _kind, ev in _iter_evidence(
        doc.get("entities") or [], doc.get("relations") or []
    ):
        channel = ev.get("source_channel")
        if isinstance(channel, str) and channel.upper() in _CHANNEL_VALUES:
            return PROFILE_AUTO
    return PROFILE_MANUAL


def _is_title_evidence(ev: dict) -> bool:
    for key in ("source_location", "section"):
        value = ev.get(key)
        if isinstance(value, str) and value.strip() in TITLE_LOCATIONS:
            return True
    field = str(ev.get("source_field") or "")
    return field.startswith("paper.title") or field == "title"


#: 截断修复允许被剥掉的字符：只有标点与空白才算「补了标点」，别的都算内容差异。
_TRAILING_PUNCT = set(".,;:!?。，；：！？;:)]}）】」』\"'…~-—–· ")


def repair_truncated(
    quote: str, blocks: list[dict], children: list, max_trim: int = 3
) -> tuple[str, object] | None:
    """把「原文截断后补了标点」的证据修回原文精确片段。

    只在被剥掉的字符**全是标点/空白**时才修（``…LightRAG.`` → ``…LightRAG``）；
    若末尾差异是实词，说明是改写，不修，交给 R1 报 ``paraphrased_quote``。
    返回 ``(修正文本, 定位结果)``，修不了返回 ``None``。
    """

    from src.extraction.locator import locate_quote

    for trim in range(1, max_trim + 1):
        if trim >= len(quote):
            return None
        candidate = quote[:-trim].rstrip()
        if len(candidate) < 20:
            return None
        removed = quote[len(candidate) :]
        if not set(removed) <= _TRAILING_PUNCT:
            return None
        location = locate_quote(candidate, blocks, children)
        if location.found:
            return candidate, location
    return None


def _diagnose_coupling(
    required: list[dict], endpoints: list[dict], blocks: list[dict]
) -> dict:
    """给 R12 的未覆盖边定根因，并尽可能给出可直接采用的原句。

    三类根因对应三种修法，混在一起会让人工无从下手：

    - ``evidence_choice``：原文有同时覆盖两端的句子，只是当前证据没选它 → 给 ``suggested_evidence``
    - ``naming_mismatch``：端点名在全文从未出现 → 需补别名或改名
    - ``cross_sentence``：两端各自出现但不同句 → R12 单句判据覆盖不到，需人工确认

    候选句必须来自正文段落：表格、题注、作者栏、题名页都会让「章节标题里恰好有这个词」
    被误算成证据（R020 曾建议到作者署名行、R023 建议到表头行）。
    """

    from src.chunking.splitter import split_sentences

    if not blocks:
        return {"root_cause": "unknown", "hint": "缺少原文块，无法给出建议"}

    def others_of(entity: dict) -> list[dict]:
        return [other for other in endpoints if other is not entity]

    def covers(text: str) -> bool:
        return all(
            mentioned_independently(text, entity, others_of(entity))
            for entity in required
        )

    def covers_any(text: str) -> bool:
        """句子本身至少提到一个端点。

        没有这条，一个 section 恰好是论文标题的块（作者署名行）会因标题含两端名
        而被当成候选——那是「整段标题像证据」，不是证据。
        """

        return any(
            mentioned_independently(text, entity, others_of(entity))
            for entity in required
        )

    skipped_types = (
        "heading",
        "reference_entry",
        "table",
        "table_caption",
        "figure_caption",
        "formula",
    )
    weak: dict | None = None
    for block in blocks:
        if block.get("block_type") in skipped_types:
            continue
        section = str(block.get("section") or "")
        if section.strip() in TITLE_LOCATIONS or "作者" in section:
            continue
        for sentence in split_sentences(str(block.get("content") or "")):
            if len(sentence) < 20:
                continue
            candidate = {
                "evidence_text": sentence,
                "block_id": block.get("block_id"),
                "section": section,
            }
            if covers(sentence):
                return {
                    "root_cause": "evidence_choice",
                    "suggested_evidence": candidate,
                    "hint": "原文存在同时覆盖两端的句子，替换为该句即可满足 R12",
                }
            if weak is None and covers_any(sentence) and covers(sentence + "\n" + section):
                weak = candidate

    if weak is not None:
        return {
            "root_cause": "evidence_choice",
            "suggested_evidence": weak,
            "needs_section": True,
            "hint": "该句只覆盖一端，需连所在小节标题一并作为证据上下文",
        }

    full = "\n".join(str(block.get("content") or "") for block in blocks)
    # 必须用区间独立判「从未出现」：否则 Task="Passage Retrieval" 会因被
    # Method="Dense Passage Retrieval" 包住而被算作出现过，误诊成 cross_sentence。
    absent = [
        entity.get("canonical_name")
        for entity in required
        if not mentioned_independently(full, entity, others_of(entity))
    ]
    if absent:
        return {
            "root_cause": "naming_mismatch",
            "absent_names": absent,
            "hint": "端点名在全文从未出现，需补别名或调整命名，补证据无效",
        }
    return {
        "root_cause": "cross_sentence",
        "hint": "两端各自出现但不在同一句；R12 单句判据覆盖不到，需人工确认关系是否成立",
    }


def _reject(report: ValidationReport, bucket: list, item: dict, reason: dict) -> None:
    """把一项从副本里剔除，并留下可追溯的 error。"""

    bucket[:] = [candidate for candidate in bucket if candidate is not item]
    report.issues.append(
        Issue(
            rule=reason["rule"],
            level=LEVEL_ERROR,
            code=reason["code"],
            message=reason["message"],
            target_id=item.get("entity_id") or item.get("relation_id"),
            details=reason.get("details") or {},
        )
    )


def _r3_ids(
    report: ValidationReport,
    entities: list[dict],
    relations: list[dict],
    reviews: list[dict],
) -> None:
    for bucket, pattern, kind in (
        (entities, ID_ENTITY, "实体"),
        (relations, ID_RELATION, "关系"),
        (reviews, ID_REVIEW, "核查项"),
    ):
        for item in list(bucket):
            identifier = (
                item.get("entity_id") or item.get("relation_id") or item.get("item_id") or ""
            )
            if pattern.match(identifier):
                continue
            _reject(
                report,
                bucket,
                item,
                {
                    "rule": "R3",
                    "code": "invalid_id",
                    "message": f"{kind}编号 {identifier!r} 不符合 Pxxx_ 前缀规范，已拒绝",
                    "details": {"kind": kind, "pattern": pattern.pattern},
                },
            )


def _r8_endpoints(
    report: ValidationReport, entities: list[dict], relations: list[dict]
) -> None:
    by_id = {entity.get("entity_id"): entity for entity in entities}
    for relation in list(relations):
        missing = [
            endpoint
            for endpoint in (
                relation.get("source_entity_id"),
                relation.get("target_entity_id"),
            )
            if endpoint not in by_id
        ]
        if not missing:
            continue
        _reject(
            report,
            relations,
            relation,
            {
                "rule": "R8",
                "code": "dangling_endpoint",
                "message": f"端点 {missing} 不在 entities 中，关系已拒绝",
                "details": {"missing": missing},
            },
        )


def _r2_signature(
    report: ValidationReport, entities: list[dict], relations: list[dict]
) -> None:
    by_id = {entity.get("entity_id"): entity for entity in entities}
    for relation in list(relations):
        relation_type = relation.get("relation_type")
        signature = RELATION_SIGNATURE.get(relation_type)
        if signature is None:
            _reject(
                report,
                relations,
                relation,
                {
                    "rule": "R2",
                    "code": "unknown_relation_type",
                    "message": f"关系类型 {relation_type!r} 不在七种之内，已拒绝",
                },
            )
            continue
        source = by_id.get(relation.get("source_entity_id")) or {}
        target = by_id.get(relation.get("target_entity_id")) or {}
        actual = (source.get("entity_type"), target.get("entity_type"))
        targets = signature[1] if isinstance(signature[1], tuple) else (signature[1],)
        if actual[0] == signature[0] and actual[1] in targets:
            continue
        _reject(
            report,
            relations,
            relation,
            {
                "rule": "R2",
                "code": "endpoint_type_mismatch",
                "message": (
                    f"{relation_type} 要求 {signature[0]}→{signature[1]}，"
                    f"实际 {actual[0]}→{actual[1]}，关系已拒绝"
                ),
                "details": {"expected": list(signature), "actual": list(actual)},
            },
        )


def _r11_source_field(
    report: ValidationReport, entities: list[dict], relations: list[dict], policy
) -> None:
    """证据来源白名单。``source_field`` 缺失（人工产物）时不适用，**不得**判失败。"""

    from src.schemas.evidence import canonical_field, reject_reason

    for owner, kind, ev in _iter_evidence(entities, relations):
        source_field = ev.get("source_field")
        if not source_field:
            continue
        reason = reject_reason(ev.get("evidence_text") or "", source_field, policy)
        if reason is None:
            continue
        _drop_evidence(
            owner,
            ev,
            report,
            rule="R11",
            code=f"evidence_{reason}",
            message=(
                f"{kind} 证据来自 {canonical_field(source_field)!r}，"
                f"按证据策略拒收（{reason}），已移除"
            ),
            target_id=owner.get("entity_id") or owner.get("relation_id"),
        )


def _drop_evidence(
    owner: dict,
    ev: dict,
    report: ValidationReport,
    *,
    rule: str,
    code: str,
    message: str,
    target_id: str | None,
    level: str = LEVEL_WARNING,
) -> None:
    bucket = owner.get("evidence")
    if isinstance(bucket, list):
        bucket[:] = [item for item in bucket if item is not ev]
    report.issues.append(
        Issue(
            rule=rule,
            level=level,
            code=code,
            message=message,
            target_id=target_id,
            details={"evidence_text": _short(ev.get("evidence_text") or "")},
        )
    )


def _apply_location(ev: dict, location, representation: str) -> None:
    """把定位结果回填进证据对象（下游靠这些字段做追溯）。"""

    ev["block_id"] = (location.block_ids or [None])[0]
    ev["chunk_ids"] = list(location.chunk_ids)
    ev["parent_id"] = location.parent_id
    if location.anchor is not None:
        ev["quote_anchor"] = location.anchor
    if location.table_cell is not None:
        ev["table_cell"] = location.table_cell
    ev.setdefault("representation", representation)


def _r1_evidence(
    report: ValidationReport, entities: list[dict], relations: list[dict], ctx: ValidationContext
) -> None:
    """R1a（正文）/ R1b（表格）双层证据定位。

    命中后回填 ``block_id`` / ``chunk_ids`` / ``parent_id`` / ``quote_anchor`` /
    ``table_cell``——下游 ``Evidence`` 需要这些字段才算可追溯。

    截断类证据（比率 ≥0.95 且末尾只差标点）先尝试**机械修复**为原文精确片段，
    修复成功则保留证据并记 ``truncated_repaired``（warning + auto_fixed）；
    修不了（末尾差异是实词）才按改写/不存在报 error。理由：补标点是可逆的机械差异，
    直接丢弃会让 M3 无谓损失真证据，而放任不管又违反「证据必须逐字可回溯」。
    """

    from src.extraction.locator import (
        MODE_NONE,
        MODE_TABLE_CELL,
        locate_quote,
    )

    title = normalize_for_match(ctx.paper_title or "")
    stats = {"block": 0, "join": 0, "table_cell": 0, "title": 0, "none": 0, "repaired": 0}

    for owner, kind, ev in _iter_evidence(entities, relations):
        text = ev.get("evidence_text") or ""
        owner_id = owner.get("entity_id") or owner.get("relation_id")
        representation = str(ev.get("representation") or "raw_md")
        if not normalize_for_match(text):
            _drop_evidence(
                owner,
                ev,
                report,
                rule="R1",
                code="empty_quote",
                message="证据文本为空，已移除",
                target_id=owner_id,
                level=LEVEL_ERROR,
            )
            stats["none"] += 1
            continue

        # 标题类证据：题名不在正文，只能比对元数据（FIX-3 的 17 条书目 title）
        if _is_title_evidence(ev):
            stats["title"] += 1
            if title and normalize_for_match(text) not in title and title not in normalize_for_match(text):
                report.issues.append(
                    Issue(
                        rule="R1",
                        level=LEVEL_WARNING,
                        code="title_mismatch",
                        message=(
                            f"{kind} 的标题证据与 paper_title 不一致：{_short(text)}"
                        ),
                        target_id=owner_id,
                    )
                )
            ev.setdefault("block_id", None)
            ev.setdefault("chunk_ids", [])
            continue

        location = locate_quote(text, ctx.blocks, ctx.children)
        if location.mode == MODE_NONE:
            near = location.near_miss or {}
            ratio = near.get("ratio")
            if ratio is not None and ratio >= TRUNCATED_RATIO:
                repaired = repair_truncated(text, ctx.blocks, ctx.children)
                if repaired is not None:
                    fixed_text, fixed_location = repaired
                    ev["evidence_text"] = fixed_text
                    _apply_location(ev, fixed_location, representation)
                    stats["repaired"] += 1
                    report.issues.append(
                        Issue(
                            rule="R1",
                            level=LEVEL_WARNING,
                            code="truncated_repaired",
                            message=(
                                f"{kind} 证据末尾补了标点，已修回原文精确片段"
                                f"（{len(text)}→{len(fixed_text)} 字符）"
                            ),
                            target_id=owner_id,
                            details={
                                "before": _short(text, 160),
                                "after": _short(fixed_text, 160),
                                "auto_fixed": True,
                            },
                        )
                    )
                    continue
            if ratio is None:
                code = NEAR_MISS_ABSENT
                message = f"{kind} 证据在原文中不存在：{_short(text)}"
            elif ratio >= TRUNCATED_RATIO:
                code = NEAR_MISS_TRUNCATED
                message = (
                    f"{kind} 证据被截断且末尾差异非标点（{near.get('matched_prefix_chars')}/"
                    f"{near.get('quote_chars')} 字符一致），无法机械修复：{_short(text)}"
                )
            elif ratio >= PARAPHRASED_RATIO:
                code = NEAR_MISS_PARAPHRASED
                message = (
                    f"{kind} 证据被改写（仅 {ratio:.0%} 前缀一致），非原文：{_short(text)}"
                )
            else:
                code = NEAR_MISS_ABSENT
                message = f"{kind} 证据在原文中不存在：{_short(text)}"
            stats["none"] += 1
            _drop_evidence(
                owner,
                ev,
                report,
                rule="R1",
                code=code,
                message=message,
                target_id=owner_id,
                level=LEVEL_ERROR,
            )
            continue

        # R1b：声明为表格表示的证据必须拿到单元格坐标
        if representation.startswith("table") and location.mode != MODE_TABLE_CELL:
            if not ev.get("table_cell"):
                stats["none"] += 1
                _drop_evidence(
                    owner,
                    ev,
                    report,
                    rule="R1",
                    code="table_cell_missing",
                    message=(
                        f"{kind} 证据声明为 {representation} 但未定位到单元格坐标"
                        f"（不要求子串命中，必须走 table_cell）"
                    ),
                    target_id=owner_id,
                    level=LEVEL_ERROR,
                )
                continue

        stats[location.mode] = stats.get(location.mode, 0) + 1
        _apply_location(ev, location, representation)

    # 页码只由实际覆盖的切块给出，不继承结构化字段中的印刷页。
    pages = {c.chunk_id: c.metadata.get("pdf_pages", []) for c in ctx.children}
    for _, _, ev in _iter_evidence(entities, relations):
        spans = [pages.get(key) for key in ev.get("chunk_ids", [])]
        if spans and all(spans):
            ev["pdf_pages"] = sorted({p for span in spans for p in span})
            ev["page"] = ev["pdf_pages"][0]
    report.stats["evidence"] = stats


def _r9_empty_evidence(
    report: ValidationReport, entities: list[dict], relations: list[dict]
) -> None:
    """R9：证据被 R11/R1 清空后，该项不得留在图谱里。"""

    for bucket, key in ((entities, "entity_id"), (relations, "relation_id")):
        for item in list(bucket):
            if _evidence_list(item):
                continue
            _reject(
                report,
                bucket,
                item,
                {
                    "rule": "R9",
                    "code": "evidence_cleared",
                    "message": "证据数组为空（规范十二.4 要求实体与关系都必须有证据），已拒绝",
                },
            )


def _r7_cites(
    report: ValidationReport, relations: list[dict]
) -> None:
    """R7：CITES 需「正文引用段 + 参考条目段」两段证据。"""

    def is_reference_entry(ev: dict) -> bool:
        section = str(ev.get("section") or "")
        return "references" in section.lower() or "参考文献" in section

    for relation in relations:
        if relation.get("relation_type") != "CITES":
            continue
        evidences = _evidence_list(relation)
        has_body = any(not is_reference_entry(ev) for ev in evidences)
        has_reference = any(is_reference_entry(ev) for ev in evidences)
        if has_body and has_reference:
            continue
        report.issues.append(
            Issue(
                rule="R7",
                level=LEVEL_WARNING,
                code="cites_single_sided",
                message=(
                    "CITES 缺少"
                    + ("正文引用段" if not has_body else "参考条目段")
                    + f"，现有 {len(evidences)} 条证据"
                ),
                target_id=relation.get("relation_id"),
                details={"has_body": has_body, "has_reference": has_reference},
            )
        )


def _r12_coupling(
    report: ValidationReport,
    entities: list[dict],
    relations: list[dict],
    profile: str,
    blocks: list[dict] | None = None,
) -> None:
    """R12：关系证据必须覆盖非 Paper 端点。

    ``Paper`` 端在本篇正文里结构上不可见（论文不会在正文写自己的标题），
    要求其共现会让 ``USES_DATASET`` / ``EVALUATES_WITH`` 永远无法通过。
    非 Paper 端在 ``auto`` 档必须全部共现，缺失即拒边；``manual`` 档只记 review。
    """

    by_id = {entity.get("entity_id"): entity for entity in entities}
    level = LEVEL_ERROR if profile == PROFILE_AUTO else LEVEL_WARNING
    for relation in list(relations):
        relation_type = relation.get("relation_type")
        if relation_type not in COUPLED_RELATIONS:
            continue
        source = by_id.get(relation.get("source_entity_id")) or {}
        target = by_id.get(relation.get("target_entity_id")) or {}
        if not source.get("entity_id") or not target.get("entity_id"):
            continue  # 端点已被 R8 拒绝，不在此重复报
        endpoints = [source, target]
        required = [
            entity
            for entity in endpoints
            if entity.get("entity_type") not in COUPLING_EXEMPT_TYPES
        ]
        if not required:
            continue
        evidences = _evidence_list(relation)
        texts = [str(ev.get("evidence_text") or "") for ev in evidences]
        sections = [str(ev.get("section") or "") for ev in evidences]
        haystack = "\n".join(texts + sections)
        missing = [
            entity.get("canonical_name")
            for entity in required
            if not mentioned_independently(
                haystack, entity, [other for other in endpoints if other is not entity]
            )
        ]
        if relation_type == "DEFINED_AS":
            from src.extraction.definition_graph import same_sentence
            if not any(same_sentence(text, source, target) for text in texts):
                missing = [e["canonical_name"] for e in endpoints]
        if not missing:
            continue
        diagnosis = _diagnose_coupling(required, endpoints, blocks or [])
        hint = diagnosis.get("hint") or ""
        issue = Issue(
            rule="R12",
            level=level,
            code="endpoint_not_in_evidence",
            message=(
                f"{relation_type} 的证据未覆盖端点 {missing}"
                + ("，关系已拒绝" if level == LEVEL_ERROR else "，保留待人工确认")
                + (f"（{diagnosis.get('root_cause')}：{hint}）" if hint else "")
            ),
            target_id=relation.get("relation_id"),
            details={
                **diagnosis,
                "missing": missing,
                "quote": _short(texts[0]) if texts else "",
                "profile": profile,
            },
        )
        if level == LEVEL_ERROR:
            relations[:] = [item for item in relations if item is not relation]
        report.issues.append(issue)


def _note_fix(
    report: ValidationReport,
    *,
    rule: str,
    code: str,
    message: str,
    target_id: str | None,
    field_name: str,
    before,
    after,
) -> None:
    """FIX-10：任何修正都必须留 ``auto_fixed=true`` 的 review，不得静默。"""

    report.issues.append(
        Issue(
            rule=rule,
            level=LEVEL_WARNING,
            code=code,
            message=message,
            target_id=target_id,
            details={
                "field": field_name,
                "before": before,
                "after": after,
                "auto_fixed": True,
            },
        )
    )


def _r5_enums(
    report: ValidationReport, entities: list[dict], relations: list[dict]
) -> None:
    from src.extraction.merge import BASE_LEVEL, VERIFIERS

    # 迭代快照：entity_type 非法会移除当前实体，直接迭代原列表会跳过下一个
    for entity in list(entities):
        entity_id = entity.get("entity_id")
        entity_type = entity.get("entity_type")
        if entity_type not in ENTITY_TYPES:
            report.issues.append(
                Issue(
                    rule="R5",
                    level=LEVEL_ERROR,
                    code="bad_entity_type",
                    message=f"entity_type {entity_type!r} 不在白名单，实体已拒绝",
                    target_id=entity_id,
                )
            )
            entities[:] = [item for item in entities if item is not entity]
            continue
        for field_name, (allowed, fallback) in (
            ("method_category", ENUM_FIELDS["method_category"]),
            ("metric_category", ENUM_FIELDS["metric_category"]),
        ):
            if field_name not in entity:
                continue
            value = entity.get(field_name)
            if value is None or value in allowed:
                continue
            entity[field_name] = fallback
            _note_fix(
                report,
                rule="R5",
                code="enum_fallback",
                message=f"{field_name}={value!r} 非法，已置 {fallback!r}",
                target_id=entity_id,
                field_name=field_name,
                before=value,
                after=fallback,
            )

    for relation in relations:
        relation_id = relation.get("relation_id")
        relation_type = relation.get("relation_type")
        if "origin" in relation or "verified_by" in relation:
            for field, allowed in (("origin", BASE_LEVEL), ("verified_by", VERIFIERS)):
                if relation.get(field) not in allowed:
                    report.issues.append(Issue("R5", LEVEL_ERROR, "bad_provenance",
                                               f"非法 {field}={relation.get(field)!r}", relation_id))
        if "confidence" in relation:
            value = relation.get("confidence")
            if value is not None and value not in CONFIDENCES:
                relation["confidence"] = None
                _note_fix(
                    report,
                    rule="R5",
                    code="enum_fallback",
                    message=f"confidence={value!r} 非法，已置 null（该枚举无 Other）",
                    target_id=relation_id,
                    field_name="confidence",
                    before=value,
                    after=None,
                )
        if "role" not in relation:
            continue
        allowed_roles = (
            USES_ROLES
            if relation_type == "USES"
            else {"retriever", "generator", "component", "method", "architecture"}
            if relation_type == "DEFINED_AS"
            else PROPOSES_ROLES
            if relation_type == "PROPOSES"
            else None
        )
        value = relation.get("role")
        if value is None:
            continue
        if allowed_roles is not None and value in allowed_roles:
            continue
        relation["role"] = None
        _note_fix(
            report,
            rule="R5",
            code="role_fallback",
            message=(
                f"{relation_type}.role={value!r} 非法，已置 null（该枚举无 Other）"
                if allowed_roles is not None
                else f"{relation_type} 不应有 role，已置 null"
            ),
            target_id=relation_id,
            field_name="role",
            before=value,
            after=None,
        )


def _r14_isolated(report, entities, relations):
    linked = {r.get(field) for r in relations for field in ("source_entity_id", "target_entity_id")}
    for entity in entities:
        eid = entity.get("entity_id")
        paper = entity.get("entity_type") == "Paper"
        if eid in linked or (paper and entity.get("unmatched_reference") is True):
            continue
        report.issues.append(Issue("R14", LEVEL_WARNING if paper else LEVEL_ERROR,
                                   "isolated_entity", f"孤立实体 {entity.get('canonical_name')}", eid))


def _r10_categories(report: ValidationReport, entities: list[dict]) -> None:
    """R10 在 R5 之后执行：此时非法值已置 ``Other``，只会因「字段缺失」失败。"""

    for entity in entities:
        entity_type = entity.get("entity_type")
        field_name = (
            "method_category"
            if entity_type == "Method"
            else "metric_category"
            if entity_type == "Metric"
            else None
        )
        if field_name is None:
            continue
        value = entity.get(field_name)
        if value:
            continue
        entity[field_name] = "Other"
        _note_fix(
            report,
            rule="R10",
            code="category_missing",
            message=f"{entity_type} 缺少 {field_name}，已置 'Other' 待人工补",
            target_id=entity.get("entity_id"),
            field_name=field_name,
            before=value,
            after="Other",
        )


def _r13_duplicate_edges(report: ValidationReport, relations: list[dict]) -> None:
    """R13：同一 ``(起点, 类型, 终点)`` 出现多条边。

    **只报 warning，不拒边**。重复边的两种来源都需要人工判断，机器合并都有风险：

    - 同一事实被两处证据分别支持（如 ``BM25`` 在方法节和实验节各提一次）——
      合并会丢掉其中一条证据，反而降低可追溯性；
    - 抽取层把一个方法拆成两个实体后再各自建边——合并前要先确认实体该不该合。

    人工基线 P001 里就有一对（``R013`` / ``R014`` 同为 ``Paper --USES--> BM25``），
    所以这条规则上线时必须是 warning，否则会把已验收的基线打成 error。
    """

    groups: dict[tuple[str, str, str], list[str]] = {}
    for relation in relations:
        key = (
            str(relation.get("source_entity_id")),
            str(relation.get("relation_type")),
            str(relation.get("target_entity_id")),
        )
        groups.setdefault(key, []).append(str(relation.get("relation_id")))

    for (source, relation_type, target), ids in groups.items():
        if len(ids) < 2:
            continue
        report.issues.append(
            Issue(
                rule="R13",
                level=LEVEL_WARNING,
                code="duplicate_edge",
                message=(
                    f"{relation_type} 边重复 {len(ids)} 条（{source} → {target}），"
                    "全部保留，需人工决定是否合并"
                ),
                target_id=ids[0],
                details={
                    "relation_ids": list(ids),
                    "source_id": source,
                    "target_id": target,
                    "relation_type": relation_type,
                },
            )
        )


def _r4_proposes(report: ValidationReport, relations: list[dict], reviewed=False) -> None:
    proposed = [r for r in relations if r["relation_type"] == "PROPOSES"]
    used = {r["target_entity_id"] for r in relations if r["relation_type"] == "USES"}
    conflicts = used & {r["target_entity_id"] for r in proposed}
    for edge in list(relations):
        if edge["relation_type"] in {"USES", "PROPOSES"} and edge["target_entity_id"] in conflicts:
            _reject(report, relations, edge, dict(rule="R4", code="conflicting_roles",
                                                 message="同一实体同时提出与使用，阻断冲突关系"))
            continue
        if edge["relation_type"] != "PROPOSES":
            continue
        quote = " ".join(ev["evidence_text"] for ev in edge["evidence"])
        borrowed = re.search(r"\b(following|we (adopt|use))\b", quote, re.I)
        contribution = re.search(r"\b(propos\w+|introduc\w+|design\w*|develop\w*|novel)\b", quote, re.I)
        if reviewed and borrowed and not contribution and not edge.get("confirmed_contribution"):
            report.issues.append(Issue("R4", LEVEL_WARNING, "borrowed_only",
                                       "仅见借用措辞，需显式确认贡献", edge["relation_id"]))
            _reject(report, relations, edge, dict(rule="R4", code="unconfirmed_contribution",
                                                  message="未确认的借用证据"))
        elif (reviewed or len(proposed) > 1) and not (quote.strip() and edge.get("basis")):
            report.issues.append(Issue("R4", LEVEL_ERROR if reviewed else LEVEL_WARNING,
                                       "missing_contribution_basis", "缺少贡献依据", edge["relation_id"]))


def _r6_summary(
    report: ValidationReport, doc: dict, entities: list[dict], relations: list[dict], reviews: list[dict]
) -> None:
    """R6：``extraction_summary`` 必须与实际计数一致，不一致以实际为准。"""

    actual = {
        "entity_count": len(entities),
        "relation_count": len(relations),
        "review_item_count": len(reviews),
        "entity_type_counts": _count(entities, "entity_type"),
        "relation_type_counts": _count(relations, "relation_type"),
    }
    recorded = doc.get("extraction_summary") or {}
    drift = {
        key: (recorded.get(key), value)
        for key, value in actual.items()
        if recorded.get(key) != value
    }
    doc["extraction_summary"] = {**recorded, **actual}
    if not drift:
        return
    report.issues.append(
        Issue(
            rule="R6",
            level=LEVEL_INFO,
            code="summary_recomputed",
            message=f"extraction_summary 有 {len(drift)} 项与实际计数不符，已按实际重算",
            details={"drift": {key: list(value) for key, value in drift.items()}},
        )
    )


def _count(items: list[dict], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        value = item.get(key)
        if value is None:
            continue
        counts[value] = counts.get(value, 0) + 1
    return counts


#: 规则 → `review_items.issue_type`（枚举见 FINAL §4.1）
REVIEW_ISSUE_TYPES: dict[str, str] = {
    "R1": "evidence_insufficient",
    "R2": "schema_issue",
    "R3": "schema_issue",
    "R4": "proposes_or_uses",
    "R5": "schema_issue",
    "R7": "citation_matching",
    "R8": "schema_issue",
    "R9": "evidence_insufficient",
    "R10": "schema_issue",
    "R11": "evidence_insufficient",
    "R12": "uncertain_relation",
    # 重复边是结构问题（同一事实两条边），合并与否要人判断，归 schema_issue
    "R13": "schema_issue",
    "R14": "schema_issue",
}


def _append_reviews(report: ValidationReport, work: dict) -> None:
    """把校验结论落成 ``review_items``（FIX-10：修正与拒绝都必须留痕）。

    只写 ``description`` / ``metadata``，**不伪造** ``evidence``——校验失败的证据本就
    定位不到，补一条假证据会让 R1 与下游都失去意义。
    以 ``(rule, code, target_id)`` 去重，保证重复运行不堆积。
    """

    reviews: list[dict] = work.setdefault("review_items", [])
    seen = {
        (
            (item.get("metadata") or {}).get("rule"),
            (item.get("metadata") or {}).get("code"),
            (item.get("metadata") or {}).get("target_id"),
        )
        for item in reviews
    }
    seq = 0
    for item in reviews:
        match = re.search(r"_REV(\d+)$", str(item.get("item_id") or ""))
        if match:
            seq = max(seq, int(match.group(1)))

    for issue in report.issues:
        if issue.level == LEVEL_INFO:
            continue
        key = (issue.rule, issue.code, issue.target_id)
        if key in seen:
            continue
        seen.add(key)
        seq += 1
        target = issue.target_id or ""
        is_relation = bool(target) and bool(ID_RELATION.match(target))
        review = {
            "item_id": f"{report.paper_id}_REV{seq:03d}",
            "issue_type": REVIEW_ISSUE_TYPES.get(issue.rule, "other"),
            "description": issue.message,
            "related_entity_ids": [target] if target and not is_relation else [],
            "related_relation_ids": [target] if is_relation else [],
            "review_suggestion": f"校验器 {issue.rule} 判定：{issue.code}，请人工复核。",
            "metadata": {
                "rule": issue.rule,
                "code": issue.code,
                "target_id": issue.target_id,
                "level": issue.level,
                "auto_fixed": bool(issue.details.get("auto_fixed")),
                "details": issue.details,
            },
        }
        reviews.append(review)


# ---------------------------------------------------------------------------
# 上下文与入口
# ---------------------------------------------------------------------------

_CORPUS_CACHE: dict[str, object] = {}


def _corpus_index() -> dict:
    """按 ``paper_id`` 索引论文对象，只加载一次。"""

    if "papers" not in _CORPUS_CACHE:
        from src.corpus.loader import load_corpus
        from src.paths import PAPERS_META_DIR

        _CORPUS_CACHE["papers"] = {
            paper.paper_id: paper for paper in load_corpus(PAPERS_META_DIR)
        }
    return _CORPUS_CACHE["papers"]  # type: ignore[return-value]


def _children_index() -> dict:
    """按 ``paper_id`` 索引 v3 子块，只加载一次。"""

    if "children" not in _CORPUS_CACHE:
        from src.chunking.store import load_artifacts

        children, _, _ = load_artifacts()
        index: dict[str, list] = {}
        for chunk in children:
            if chunk.metadata.get("level") == "child":
                index.setdefault(chunk.paper_id, []).append(chunk)
        _CORPUS_CACHE["children"] = index
    return _CORPUS_CACHE["children"]  # type: ignore[return-value]


def build_context(
    paper_id: str, profile: str = PROFILE_MANUAL, policy=None, *, chunks=None
) -> ValidationContext:
    """按 ``paper_id`` 装配校验上下文（解析块 + 子块 + 证据策略）。

    语料里没有该篇时退化为空上下文：R1 会因定位不到而报错，这是**期望行为**——
    宁可报「无法定位」，也不要静默放过。
    """

    from src.chunking.parser import parse_document

    paper = _corpus_index().get(paper_id)
    if policy is None:
        from src.config.settings import load_config

        policy = load_config().evidence_policy()
    return ValidationContext(
        paper_id=paper_id,
        paper_title=getattr(paper, "title", None) if paper is not None else None,
        blocks=parse_document(paper) if paper is not None else [],
        children=_children_index().get(paper_id, []) if chunks is None else chunks,
        policy=policy,
        profile=profile,
    )


def validate_doc(
    doc: dict,
    ctx: ValidationContext | None = None,
    profile: str | None = None,
) -> ValidationReport:
    """对一篇图谱产物执行 R1–R15。

    ``doc`` 不会被修改；修正结果在 ``report.patched_doc``。
    ``profile`` 缺省时：显式 ctx 优先，其次按产物内的通道标记推断
    （无 A/B/C 标记即人工产物，R12 降为 review）。
    """

    paper_id = str(doc.get("paper_id") or "")
    resolved_profile = profile or (ctx.profile if ctx is not None else None) or infer_profile(doc)
    active_ctx = ctx or build_context(paper_id, resolved_profile)
    if ctx is not None and profile is not None:
        active_ctx.profile = profile

    report = ValidationReport(
        paper_id=paper_id,
        profile=resolved_profile,
        stats={"profile": resolved_profile},
    )

    work = copy.deepcopy(doc)
    entities: list[dict] = work.setdefault("entities", [])
    relations: list[dict] = work.setdefault("relations", [])
    reviews: list[dict] = work.setdefault("review_items", [])

    initial = {"entities": len(entities), "relations": len(relations)}

    _r3_ids(report, entities, relations, reviews)
    _r8_endpoints(report, entities, relations)
    _r2_signature(report, entities, relations)
    _r11_source_field(report, entities, relations, active_ctx.policy)
    _r1_evidence(report, entities, relations, active_ctx)
    _r9_empty_evidence(report, entities, relations)
    # R9 会因证据清空而拒实体，拒完关系端点可能悬空；R12 拿空实体会误诊
    _r8_endpoints(report, entities, relations)
    _r7_cites(report, relations)
    _r12_coupling(report, entities, relations, resolved_profile, active_ctx.blocks)
    _r5_enums(report, entities, relations)
    # R5 可能因 entity_type 非法删实体，删完关系会悬空，必须复查一次
    _r8_endpoints(report, entities, relations)
    _r13_duplicate_edges(report, relations)
    _r14_isolated(report, entities, relations)
    _r10_categories(report, entities)
    _r4_proposes(report, relations, reviewed=work.get("schema_version") == "2.0")
    _append_reviews(report, work)
    _r6_summary(report, work, entities, relations, work.get("review_items") or [])

    report.stats.update(
        {
            "entities": f"{initial['entities']}→{len(entities)}",
            "relations": f"{initial['relations']}→{len(relations)}",
            "errors": len(report.errors),
            "warnings": len(report.warnings),
        }
    )
    report.patched_doc = work
    return report
