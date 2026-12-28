"""可开关的图谱实体定位策略（实验用，默认仍是 S0 字面匹配）。

S0: canonical_name / aliases 字面匹配。
S1: 仅当调用方显式提供 paper_id，且存在唯一 Curated 来源 Paper 时定位。
S2: 查询文本中的全名 / 论文 ID / 经白名单确认的实验性别名；歧义时不匹配。
S/S3: I1.1 严格出向引用路由；仅明确 outbound + 显式 paper_id + 唯一来源 Paper 才查图，
      inbound/negated/format/none/歧义/无范围一律不触发出向 CITES 检索。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Literal

from src.schemas.entity import Entity
from src.retrieval.entity_matcher import EntityMatcher, match_entities, name_spans


# 实验性别名与 Curated 原始数据分离。故意不把通用词 RAG 绑到单篇论文。
EXPERIMENTAL_ALIASES: dict[str, tuple[str, ...]] = {
    "P002_PAPER": (
        "lewis et al. 2020",
        "lewis et al., 2020",
        "RAG for Knowledge-Intensive NLP Tasks",
    ),
}


CITATION_INTENT_PATTERNS = (
    r"\bcit(e|es|ed|ation|ations)\b",
    r"\breference[s]?\b",
    r"\bbibliograph(?:y|ies)\b",
    r"引用了哪些",
    r"参考文献",
    r"引用了什么",
    r"引用关系",
    r"which papers? (does|did) .* cite",
    r"what (does|did) .* cite",
)

# 反向 / 否定 / 纯格式：不作为出向引用配额触发条件。
# detect_citation_intent 保持 D 基线兼容；Q3 配额走 classify_citation_intent。
INBOUND_CITATION_PATTERNS = (
    r"哪些论文引用了",
    r"谁引用了",
    r"被哪些.*引用",
    r"哪些工作引用了",
    r"which papers? cite (this|the paper|it)",
    r"who cites (this|the paper|it)",
    r"cited by",
)

NEGATED_CITATION_PATTERNS = (
    r"不要列出参考",
    r"请不要.*参考",
    r"不要.*引用",
    r"无需列出参考",
    r"do not (list|show|include) .*(reference|citation)",
    r"don't (list|show|include) .*(reference|citation)",
    r"without (references|citations)",
)

FORMAT_CITATION_PATTERNS = (
    r"参考文献格式",
    r"引用格式",
    r"citation format",
    r"reference format",
    r"bibliography format",
    r"如何设置.*参考",
    r"怎么写参考",
    r"how (?:to|should i|do i) (?:format|write) .*(?:reference|citation)",
    r"format (?:of )?(?:references|citations)",
)

# 严格路由：查询本身指向多篇论文或指代不清时保守不出向。
AMBIGUOUS_SCOPE_PATTERNS = (
    r"这两篇",
    r"那两篇",
    r"这些论文",
    r"上述两篇",
    r"多篇论文",
    r"both papers",
    r"these papers",
    r"those papers",
    r"multiple papers",
)

CitationIntentClass = Literal["outbound", "inbound", "negated", "format", "none"]
STRICT_STRATEGIES = ("S", "S3")


@dataclass(frozen=True)
class EntityResolveResult:
    entities: list[Entity]
    strategy: str
    reason: str
    citation_intent: bool = False
    paper_scope_used: str | None = None
    citation_intent_class: CitationIntentClass = "none"


def detect_citation_intent(query: str) -> bool:
    text = (query or "").strip()
    if not text:
        return False
    low = text.lower()
    for pat in CITATION_INTENT_PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return True
    # 中文常见问法
    if "引用" in text and ("哪些" in text or "什么" in text or "哪些工作" in text):
        return True
    return False


def classify_citation_intent(query: str) -> CitationIntentClass:
    """细粒度引用意图。优先级：negated > format > inbound > outbound > none。

    正式图检索只支持出向 CITES；inbound/negated/format 不得触发出向配额。
    """

    text = (query or "").strip()
    if not text:
        return "none"
    low = text.lower()
    for pat in NEGATED_CITATION_PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return "negated"
    for pat in FORMAT_CITATION_PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return "format"
    for pat in INBOUND_CITATION_PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return "inbound"
    if detect_citation_intent(text):
        return "outbound"
    return "none"


def _is_ambiguous_query(query: str) -> bool:
    text = (query or "").strip()
    if not text:
        return False
    low = text.lower()
    for pat in AMBIGUOUS_SCOPE_PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return True
    # 同一句明确点出多篇论文 ID 时，不猜测出向来源。
    tokens = set(re.findall(r"\bP0\d{2}\b", text.upper()))
    return len(tokens) >= 2


def _resolve_strict(
    query: str,
    *,
    matcher: EntityMatcher,
    strategy: str,
    paper_id: str | None,
    intent_class: CitationIntentClass,
) -> EntityResolveResult:
    """严格出向引用路由：分类在图查询之前完成，只允许明确的出向引用问题查图。"""

    if intent_class != "outbound":
        return EntityResolveResult(
            entities=[],
            strategy=strategy,
            reason=f"strict_blocked_{intent_class}",
            citation_intent=False,
            paper_scope_used=None,
            citation_intent_class=intent_class,
        )
    if not paper_id:
        return EntityResolveResult(
            entities=[],
            strategy=strategy,
            reason="strict_blocked_no_paper_scope",
            citation_intent=True,
            paper_scope_used=None,
            citation_intent_class=intent_class,
        )
    if _is_ambiguous_query(query):
        return EntityResolveResult(
            entities=[],
            strategy=strategy,
            reason="strict_blocked_ambiguous_query",
            citation_intent=True,
            paper_scope_used=paper_id,
            citation_intent_class=intent_class,
        )
    mapping = _source_paper_map(matcher.entities)
    ent = mapping.get(paper_id)
    if ent is None:
        return EntityResolveResult(
            entities=[],
            strategy=strategy,
            reason="strict_paper_scope_unmapped_or_ambiguous",
            citation_intent=True,
            paper_scope_used=paper_id,
            citation_intent_class=intent_class,
        )
    return EntityResolveResult(
        entities=[ent],
        strategy=strategy,
        reason="strict_outbound_paper_scope_source_entity",
        citation_intent=True,
        paper_scope_used=paper_id,
        citation_intent_class=intent_class,
    )


def _source_paper_map(entities: Iterable[Entity]) -> dict[str, Entity]:
    mapping: dict[str, Entity] = {}
    ambiguous: set[str] = set()
    for ent in entities:
        eid = ent.entity_id
        if not eid.endswith("_PAPER"):
            continue
        paper_id = eid[: -len("_PAPER")]
        if paper_id in ambiguous:
            continue
        if paper_id in mapping and mapping[paper_id].entity_id != eid:
            mapping.pop(paper_id, None)
            ambiguous.add(paper_id)
            continue
        mapping[paper_id] = ent
    return mapping


def resolve_entities(
    query: str,
    *,
    matcher: EntityMatcher,
    strategy: str = "S0",
    paper_id: str | None = None,
    require_citation_intent: bool = False,
    experimental_aliases: dict[str, tuple[str, ...]] | None = None,
) -> EntityResolveResult:
    """按策略解析实体。global 范围应传 paper_id=None，禁止偷用评测 paper_id。"""

    strategy = (strategy or "S0").upper()
    intent_class = classify_citation_intent(query)
    citation_intent = detect_citation_intent(query)
    if strategy in STRICT_STRATEGIES:
        return _resolve_strict(
            query,
            matcher=matcher,
            strategy=strategy,
            paper_id=paper_id,
            intent_class=intent_class,
        )
    if require_citation_intent and not citation_intent:
        return EntityResolveResult(
            entities=[],
            strategy=strategy,
            reason="citation_intent_required_but_absent",
            citation_intent=False,
            paper_scope_used=None,
            citation_intent_class=intent_class,
        )

    if strategy == "S0":
        ents = match_entities(query, matcher=matcher)
        return EntityResolveResult(
            entities=ents,
            strategy="S0",
            reason="literal_match" if ents else "no_literal_match",
            citation_intent=citation_intent,
            citation_intent_class=intent_class,
        )

    if strategy == "S1":
        if not paper_id:
            ents = match_entities(query, matcher=matcher)
            return EntityResolveResult(
                entities=ents,
                strategy="S1",
                reason="no_paper_scope_fallback_literal",
                citation_intent=citation_intent,
                paper_scope_used=None,
                citation_intent_class=intent_class,
            )
        mapping = _source_paper_map(matcher.entities)
        ent = mapping.get(paper_id)
        if ent is None:
            return EntityResolveResult(
                entities=[],
                strategy="S1",
                reason="paper_scope_unmapped_or_ambiguous",
                citation_intent=citation_intent,
                paper_scope_used=paper_id,
                citation_intent_class=intent_class,
            )
        return EntityResolveResult(
            entities=[ent],
            strategy="S1",
            reason="paper_scope_source_entity",
            citation_intent=citation_intent,
            paper_scope_used=paper_id,
            citation_intent_class=intent_class,
        )

    if strategy == "S2":
        ents = match_entities(query, matcher=matcher)
        if ents:
            return EntityResolveResult(
                entities=ents,
                strategy="S2",
                reason="literal_match",
                citation_intent=citation_intent,
                citation_intent_class=intent_class,
            )
        ids = set(re.findall(r"\bP0\d{2}\b", query.upper()))
        mapping = _source_paper_map(matcher.entities)
        found = [mapping[pid] for pid in sorted(ids) if pid in mapping]
        if found:
            return EntityResolveResult(
                entities=found,
                strategy="S2",
                reason="query_paper_id_token",
                citation_intent=citation_intent,
                citation_intent_class=intent_class,
            )
        alias_map = experimental_aliases if experimental_aliases is not None else EXPERIMENTAL_ALIASES
        hay = query.lower()
        alias_hits: list[Entity] = []
        by_id = {e.entity_id: e for e in matcher.entities}
        for eid, aliases in alias_map.items():
            ent = by_id.get(eid)
            if ent is None:
                continue
            for alias in aliases:
                a = alias.strip().lower()
                if len(a) < 4:
                    continue
                if a in hay:
                    alias_hits.append(ent)
                    break
        uniq = {e.entity_id: e for e in alias_hits}
        if len(uniq) == 1:
            return EntityResolveResult(
                entities=list(uniq.values()),
                strategy="S2",
                reason="experimental_alias",
                citation_intent=citation_intent,
                citation_intent_class=intent_class,
            )
        if len(uniq) > 1:
            return EntityResolveResult(
                entities=[],
                strategy="S2",
                reason="experimental_alias_ambiguous",
                citation_intent=citation_intent,
                citation_intent_class=intent_class,
            )
        return EntityResolveResult(
            entities=[],
            strategy="S2",
            reason="no_match",
            citation_intent=citation_intent,
            citation_intent_class=intent_class,
        )

    raise ValueError(f"未知实体策略: {strategy}")


def relation_intent(query: str, *, include_definitions: bool = True) -> str | None:
    """curated_v2/v3 的默认 S0 意图，严格策略独立判定。"""
    citation = classify_citation_intent(query)
    if citation in {"none", "outbound"} and re.search(
            r"(引用(?:质量|准确率|精度|召回率|正确性)|citation (?:accuracy|precision|recall))", query, re.I):
        return "EVALUATES_WITH"
    if citation in {"negated", "format"}:
        return None
    if citation == "inbound" or re.search(
            r"哪些(?:文献|论文|工作)\s*引用|which papers? (?:cite|cited)\b|who (?:cites|cited)\b", query, re.I):
        return "CITES_INBOUND"
    if citation == "outbound":
        return "CITES"
    if re.search(r"作者|谁写|谁发表|参与了.*哪些论文|authors?\b|written by", query, re.I):
        return "AUTHORED_BY"
    if include_definitions:
        from src.retrieval.definition_intent import classify_definition_intent
        if classify_definition_intent(query).intent in {"component_identity", "term_definition"}:
            return "DEFINED_AS"
    if re.search(r"哪些任务|什么任务|用于.*任务|应用于|用于哪些场景|what tasks?", query, re.I):
        return "APPLIED_TO"
    if re.search(r"指标|评测标准|metrics?", query, re.I):
        return "EVALUATES_WITH"
    if re.search(r"数据集|语料库|datasets?", query, re.I):
        return "USES_DATASET"
    if re.search(r"提出|贡献|propos|introduc", query, re.I):
        return "PROPOSES"
    if re.search(r"方法|模型|检索器|采用|使用|用[了过]|methods?|models?|\buse[sd]?\b", query, re.I):
        return "USES"
    return None


def relation_entities(query, matcher, paper_id=None):
    """按编号或完整题名绑定论文。跨篇检索只在命中概念时开启。"""
    intent = relation_intent(query, include_definitions=False)
    if intent is None:
        return None
    papers = _source_paper_map(matcher.entities)
    scopes = set(re.findall(r"(?<![A-Za-z0-9])P\d{3}(?![A-Za-z0-9])", query.upper()))
    low = query.lower()
    for pid, e in papers.items():
        if e.canonical_name.lower() in low:
            scopes.add(pid)
            low = low.replace(e.canonical_name.lower(), " ")
    if paper_id:
        scopes.add(paper_id)
    if len(scopes) > 1 or scopes - papers.keys():
        return EntityResolveResult([], "v2", "conflicting_paper_scope")
    selected = [papers[p] for p in scopes]
    # 只消去被更长名称完整覆盖的那次命中，短名称单独出现时仍然保留。
    matches = []
    kinds = {"Dataset", "Metric", "Method", "Task"}
    if intent == "AUTHORED_BY":
        kinds = {"Author"}
    elif intent == "CITES_INBOUND":
        kinds = {"Method", "Paper"}
    for e in matcher.entities:
        if e.entity_type.value not in kinds:
            continue
        names = [e.canonical_name, *e.aliases]
        if e.entity_type.value == "Paper":
            # 仅用完整题名或冒号前的专名匹配外部论文，排除文内参考编号。
            prefix, sep, _ = e.canonical_name.partition(":")
            names = [e.canonical_name]
            if sep and len(prefix) >= 3:
                names.append(prefix)
        for span in name_spans(names, low):
            matches.append((span, e))
    spans = {span for span, _ in matches}
    kept = {}
    for (start, end), entity in matches:
        if any(a <= start and end <= b and (a, b) != (start, end) for a, b in spans):
            continue
        kept[entity.entity_id] = entity
    owners = {e.proposer for e in kept.values() if getattr(e, "proposer", None)}
    reason = intent
    if intent == "CITES_INBOUND":
        # 主场是被引目标，绝不作为引用来源的过滤条件。
        if not scopes and len(owners) == 1:
            selected.append(papers[next(iter(owners))])
        if not selected:
            selected.extend(e for e in kept.values() if e.entity_type.value == "Paper")
        return EntityResolveResult(selected, "v2", intent, citation_intent_class="inbound")
    if (not scopes and paper_id is None and len(owners) == 1
            and intent in {"USES_DATASET", "EVALUATES_WITH", "PROPOSES", "USES", "CITES"}
            and not re.search(r"哪些(?:论文|文献|工作)|几篇|which\s+papers", query, re.I)):
        pid = next(iter(owners))
        scopes.add(pid)
        selected.append(papers[pid])
        reason += ":method_owner"
        if intent == "USES":
            kept = {k: e for k, e in kept.items() if not getattr(e, "proposer", None)}
    if intent != "CITES":
        selected.extend(kept.values())
    return EntityResolveResult(selected, "v2", reason, paper_scope_used=next(iter(scopes), None),
                               citation_intent_class="outbound" if intent == "CITES" else "none",
                               citation_intent=intent == "CITES")
