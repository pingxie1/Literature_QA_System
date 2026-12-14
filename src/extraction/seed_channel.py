"""A 种子通道：从抽取产物长出「本文提出 / 本文使用」的方法子图（S16）。

对应 FIX-1 / FIX-2 / FIX-3：

1. ``method.proposed[0]`` → ``PROPOSES``；``proposed[1:]`` + 全部
   ``used_not_proposed`` → ``USES``。二者互斥（同一实体不能既是提出又是使用）。
2. **不产 ``APPLIED_TO``**。A 通道只认「方法本身」，方法用到哪个任务/数据集需要
   跨句证据，属于确定性通道（M3）的职责；在这里顺手建边会把 19 篇的
   Task × Method 笛卡尔积全铺开，而 P001 实测召回只有 2/5。
3. 证据先过 ``is_quotable``。被拒的**不静默丢弃**，落 ``review_items`` 说明原因
   （FIX-10：修正与拒绝都必须留痕）。

名称对齐不在这里做——``paper.method.proposed[*].name`` 是自然语言短语，与图谱
``canonical_name`` 不同名，一律查 ``alias`` 表（见 ``alias.py``）。查表未命中或
证据不可引用的条目，既不建实体也不建边，避免造出悬空或无法追溯的节点。

产出是**与语料库产物同形的 dict**，不是 ``src.schemas.relation.Relation``：
后者字段名（``source_id``/``evidence: str``）与产物（``source_entity_id``/
``evidence: list``）不同，混用会让 R1–R13 读不到字段。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.extraction.alias import (
    MODE_ALIGNED,
    MODE_SELF_NAMED,
    REL_PROPOSES,
    REL_USES,
    AliasEntry,
    AliasTable,
    build_self_named_table,
    load_alias_table,
)
from src.schemas.evidence import EvidencePolicy, reject_reason

CHANNEL_A = "A"

#: ``Paper`` 实体 id 后缀，与语料库产物一致（``P001_PAPER``）。
PAPER_ENTITY_SUFFIX = "_PAPER"

#: 单条实体最多保留多少条证据：A 通道是机械搬运，留太多会撑大产物又不增信息。
MAX_ENTITY_EVIDENCE = 3

SOURCE_LOCATION_PREFIX = "抽取产物"

FIELD_INDEX = re.compile(r"^(.+)\[(\d+)\]$")

#: 抽取产物的 ``name`` 常带中文描述（「BM25 检索基线」），这里只用于计数与留痕。
CJK = re.compile(r"[\u4e00-\u9fff]")

ISSUE_EVIDENCE_REJECTED = "evidence_insufficient"
ISSUE_UNMAPPED = "schema_issue"

#: 拒收原因码：``meta=True`` 表示抽取环节已标「这条不是正文证据」。
REJECT_META_ONLY = "meta_only"


@dataclass
class SeedStats:
    """一次 A 通道构建的计数，进 ``doc['extraction_summary']['seed']`` 便于对账。"""

    proposed_items: int = 0
    used_items: int = 0
    proposes: int = 0
    uses: int = 0
    entities: int = 0
    rejected_evidence: int = 0
    unmapped: int = 0
    #: 自建模式下新建的 Method 实体数（canonical_name 未经人工对齐）。
    self_named_entities: int = 0
    #: 自建实体的英文别名总数（从 name 抽出，只增检索信息，不改主名）。
    self_named_aliases: int = 0

    def as_dict(self) -> dict:
        return {
            "proposed_items": self.proposed_items,
            "used_items": self.used_items,
            "proposes": self.proposes,
            "uses": self.uses,
            "entities": self.entities,
            "rejected_evidence": self.rejected_evidence,
            "unmapped": self.unmapped,
            "self_named_entities": self.self_named_entities,
            "self_named_aliases": self.self_named_aliases,
        }


@dataclass
class SeedResult:
    doc: dict
    stats: SeedStats
    problems: list[str] = field(default_factory=list)
    #: ``aligned``（查人工表）或 ``self_named``（按输入名自建）。
    mode: str = MODE_ALIGNED


# ---------------------------------------------------------------------------
# 抽取产物读取
# ---------------------------------------------------------------------------


def item_at(extraction_doc: dict, source_field: str) -> dict | None:
    """按 ``paper.method.proposed[2]`` 这种路径取出原始条目。"""

    node: object = extraction_doc
    for part in source_field.split("."):
        match = FIELD_INDEX.match(part)
        if match:
            node = (node or {}).get(match.group(1)) if isinstance(node, dict) else None
            index = int(match.group(2))
            if not isinstance(node, list) or index >= len(node):
                return None
            node = node[index]
            continue
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node if isinstance(node, dict) else None


def evidence_of(item: dict) -> dict:
    """取条目里的 ``evidence`` 块（统一是 ``{section,page,quote,meta,...}``）。"""

    value = item.get("evidence")
    return value if isinstance(value, dict) else {}


# ---------------------------------------------------------------------------
# 证据转换
# ---------------------------------------------------------------------------


def build_evidence(quote_block: dict, source_field: str) -> dict:
    """把抽取产物的 ``evidence`` 块转成图谱证据。

    ``page`` **一律 None**：输入里的 ``page``（如 6771）是期刊连续页码，
    ``pdf_page_index`` 是 PDF 物理页脚标，两者都不是「语料里的页码」。
    按规范十二.4，无法从语料确认就必须留空，推断值不能伪装成真实页码。
    """

    return {
        "evidence_text": str(quote_block.get("quote") or ""),
        "section": quote_block.get("section") or None,
        "page": None,
        "source_location": f"{SOURCE_LOCATION_PREFIX} {source_field}",
        "source_field": source_field,
    }


def check_quote(
    quote_block: dict,
    source_field: str,
    policy: EvidencePolicy | None = None,
) -> str | None:
    """返回拒收原因；可引用时返回 ``None``。

    在 ``is_quotable`` 之外多拒一种：``meta=True``。抽取环节用它标记
    「这段不是正文内容」（书目、页脚、参考文献栏），此时即使文本形态合法，
    也不该当作方法证据。
    """

    if quote_block.get("meta") is True:
        return REJECT_META_ONLY
    return reject_reason(str(quote_block.get("quote") or ""), source_field, policy)


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def build_seed_graph(
    extraction_doc: dict,
    table: AliasTable,
    *,
    policy: EvidencePolicy | None = None,
    paper_id: str | None = None,
) -> SeedResult:
    """按映射表把抽取产物长成方法子图。不修改入参。"""

    paper = extraction_doc.get("paper") or {}
    resolved_paper_id = str(
        paper_id or paper.get("paper_id") or table.paper_id
    )
    paper_entity_id = f"{resolved_paper_id}{PAPER_ENTITY_SUFFIX}"

    stats = SeedStats()
    problems: list[str] = []
    reviews: list[dict] = []

    method = paper.get("method") or {}
    stats.proposed_items = len(method.get("proposed") or [])
    stats.used_items = len(method.get("used_not_proposed") or [])

    # ---- 每条输入条目先判证据可用性 --------------------------------------

    #: ``source_field → 可用证据块``；不在表里的就是被拒的。
    usable: dict[str, dict] = {}
    for entry in table.entries:
        if entry.unmapped:
            # 无对应实体 / 角色冲突：不建边，但必须留痕（FIX-10：拒绝也要能追溯原因）
            stats.unmapped += 1
            reviews.append(
                _unmapped_review(
                    resolved_paper_id, len(reviews) + 1, entry, paper_entity_id
                )
            )
            continue
        item = item_at(extraction_doc, entry.source_field)
        if item is None:
            problems.append(f"{entry.source_field} 在抽取产物里找不到")
            continue
        block = evidence_of(item)
        reason = check_quote(block, entry.source_field, policy)
        if reason is not None:
            stats.rejected_evidence += 1
            reviews.append(
                _review(
                    resolved_paper_id,
                    len(reviews) + 1,
                    issue_type=ISSUE_EVIDENCE_REJECTED,
                    description=(
                        f"方法条目「{entry.raw_name}」的证据被拒（{reason}），"
                        "未建边；需人工补一条可引用的原文证据。"
                    ),
                    entity_ids=_entity_ids_of(entry),
                    suggestion=(
                        "在原文中定位该方法的定义句/首次出现句，"
                        "补入抽取产物的 evidence.quote 后重跑 A 通道。"
                    ),
                    details={
                        "source_field": entry.source_field,
                        "reason": reason,
                        "raw_name": entry.raw_name,
                    },
                )
            )
            continue
        usable[entry.source_field] = block

    # ---- 逐边建图 ---------------------------------------------------------

    entities: dict[str, dict] = {}
    relations: list[dict] = []

    paper_entity = _paper_entity(extraction_doc, resolved_paper_id, paper_entity_id)
    if paper_entity is None:
        problems.append("抽取产物缺少可引用的 paper.title 证据，无法建 Paper 实体")
    else:
        entities[paper_entity_id] = paper_entity

    for edge in table.method_role_edges():
        supporting = [
            field_
            for field_ in edge.source_fields
            if field_ in usable
        ]
        if not supporting:
            reviews.append(
                _review(
                    resolved_paper_id,
                    len(reviews) + 1,
                    issue_type=ISSUE_EVIDENCE_REJECTED,
                    description=(
                        f"{edge.relation_type} 边（→ {edge.target_id}）没有任何可用证据，"
                        "未建边。"
                    ),
                    entity_ids=[paper_entity_id, edge.target_id],
                    suggestion="补齐该方法的证据后重跑。",
                    details={
                        "relation_type": edge.relation_type,
                        "target_id": edge.target_id,
                        "raw_names": list(edge.raw_names),
                    },
                )
            )
            continue

        if paper_entity is None:
            continue

        defaults = table.entity_defaults.get(edge.target_id) or {}
        if edge.target_id not in entities:
            entities[edge.target_id] = _method_entity(
                edge.target_id,
                defaults,
                [usable[field_] for field_ in supporting],
                supporting,
            )
            stats.entities += 1
        else:
            # 同一实体被多条边提到：追加证据，不重复建实体
            _extend_evidence(
                entities[edge.target_id],
                [usable[field_] for field_ in supporting],
                supporting,
            )

        relations.append(
            _relation(
                resolved_paper_id,
                len(relations) + 1,
                paper_entity_id,
                edge.relation_type,
                edge.target_id,
                build_evidence(usable[supporting[0]], supporting[0]),
            )
        )
        if edge.relation_type == REL_PROPOSES:
            stats.proposes += 1
        else:
            stats.uses += 1

    # ---- 组装产物 ---------------------------------------------------------

    if table.mode == MODE_SELF_NAMED:
        _append_self_named_review(
            resolved_paper_id, reviews, entities, table, stats
        )

    entity_list = [entities[key] for key in entities]
    doc = {
        "schema_version": "1.0",
        "paper_id": resolved_paper_id,
        "paper_title": str(((paper.get("title") or {}).get("value")) or ""),
        "source_file": {
            "markdown": (extraction_doc.get("paper", {}).get("source_files") or {}).get("md"),
            "structured_json": table.source_extraction,
        },
        "generation": {
            "channel": CHANNEL_A,
            "seed_channel_version": 1,
            "alias_mode": table.mode,
        },
        "entities": entity_list,
        "relations": relations,
        "review_items": reviews,
        "extraction_summary": _summary(entity_list, relations, reviews, stats),
    }
    return SeedResult(doc=doc, stats=stats, problems=problems)


# ---------------------------------------------------------------------------
# 构件
# ---------------------------------------------------------------------------


def _clip(text: str, limit: int = 300) -> str:
    """按句边界截断，避免把摘要切在半个单词上（``…whe``）。"""

    text = text.strip()
    if len(text) <= limit:
        return text
    window = text[:limit]
    cut = max(window.rfind(". "), window.rfind("。"), window.rfind("; "))
    if cut > limit // 3:
        return window[: cut + 1].strip()
    return window.rstrip() + "…"


def _paper_entity(extraction_doc: dict, paper_id: str, entity_id: str) -> dict | None:
    paper = extraction_doc.get("paper") or {}
    title = paper.get("title") or {}
    block = evidence_of(title)
    value = str(title.get("value") or "").strip()
    if not value or not block.get("quote"):
        return None
    abstract = str((paper.get("abstract") or {}).get("value") or "")
    return {
        "entity_id": entity_id,
        "canonical_name": value,
        "entity_type": "Paper",
        "aliases": [],
        "description": _clip(abstract) or None,
        "evidence": [build_evidence(block, "paper.title")],
    }


def _method_entity(
    entity_id: str,
    defaults: dict,
    blocks: list[dict],
    source_fields: list[str],
) -> dict:
    entity = {
        "entity_id": entity_id,
        "canonical_name": str(defaults.get("canonical_name") or entity_id),
        "entity_type": "Method",
        "aliases": list(defaults.get("aliases") or []),
        "evidence": [],
    }
    if defaults.get("method_category"):
        entity["method_category"] = defaults["method_category"]
    _extend_evidence(entity, blocks, source_fields)
    return entity


def _extend_evidence(entity: dict, blocks: list[dict], source_fields: list[str]) -> None:
    """追加证据，按 ``evidence_text`` 去重，最多 ``MAX_ENTITY_EVIDENCE`` 条。"""

    existing = {item.get("evidence_text") for item in entity.get("evidence") or []}
    for block, source_field in zip(blocks, source_fields):
        if len(entity["evidence"]) >= MAX_ENTITY_EVIDENCE:
            return
        payload = build_evidence(block, source_field)
        if payload["evidence_text"] in existing:
            continue
        entity["evidence"].append(payload)
        existing.add(payload["evidence_text"])


def _relation(
    paper_id: str,
    seq: int,
    source_id: str,
    relation_type: str,
    target_id: str,
    evidence: dict,
) -> dict:
    return {
        "relation_id": f"{paper_id}_R{seq:03d}",
        "source_entity_id": source_id,
        "target_entity_id": target_id,
        "relation_type": relation_type,
        "evidence": [evidence],
        "confidence": "high",
    }


def _entity_ids_of(entry) -> list[str]:
    return [str(target) for target in entry.targets]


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
        "metadata": {"channel": CHANNEL_A, "auto_fixed": False, **details},
    }


def _unmapped_review(
    paper_id: str,
    seq: int,
    entry: AliasEntry,
    paper_entity_id: str,
) -> dict:
    """不建边的条目。``unmapped`` 与 ``role_conflict`` 原因不同，描述不能混。"""

    common = {
        "source_field": entry.source_field,
        "reason": entry.resolution,
        "raw_name": entry.raw_name,
    }
    label = entry.raw_name.strip() or "（空名称）"
    if entry.resolution == "role_conflict":
        return _review(
            paper_id,
            seq,
            issue_type="proposes_or_uses",
            description=(
                f"方法条目「{label}」角色冲突：{entry.note}。"
                "同一实体不能既被提出又被使用（FIX-1），故不建边。"
            ),
            entity_ids=[paper_entity_id],
            suggestion=(
                "确认该条目是否真是本文提出的方法；若是，把它并入 proposed[0]，"
                "否则在 alias 表里为它指定另一个实体 id。"
            ),
            details={**common, "note": entry.note},
        )
    return _review(
        paper_id,
        seq,
        issue_type=ISSUE_UNMAPPED,
        description=(
            f"方法条目「{label}」无对应实体"
            f"（resolution={entry.resolution}），未建边。"
        ),
        entity_ids=[paper_entity_id],
        suggestion=(
            "确认该条目是否应作为独立方法实体；若是，补 alias 表的 targets 与 "
            "entity_defaults 后重跑。自建模式（mode=self_named）不需要这张表。"
        ),
        details=common,
    )


def _append_self_named_review(
    paper_id: str,
    reviews: list[dict],
    entities: dict[str, dict],
    table: AliasTable,
    stats: SeedStats,
) -> None:
    """自建模式的实体名未经人工对齐：一条汇总留痕，附完整 id→名字映射。

    刻意**不逐个实体各发一条**：19 篇会产出上百条同质 review，把真正需要看的
    R11/R12 问题淹没。汇总一条 + ``details.names`` 完整映射，既可逐条核对也可追溯。
    """

    named = [
        (
            entity_id,
            str(entity.get("canonical_name") or ""),
            len(entity.get("aliases") or []),
        )
        for entity_id, entity in entities.items()
        if (table.entity_defaults.get(entity_id) or {}).get("self_named")
    ]
    if not named:
        return

    stats.self_named_entities = len(named)
    with_cjk = sum(1 for _, name, _ in named if CJK.search(name))
    with_alias = sum(1 for _, _, count in named if count)
    alias_total = sum(count for _, _, count in named)
    stats.self_named_aliases = alias_total
    qualifier = f"；其中 {with_cjk} 个含中文描述" if with_cjk else ""
    if with_alias:
        qualifier += f"，{with_alias} 个已补英文别名（共 {alias_total} 条）"
    reviews.append(
        _review(
            paper_id,
            len(reviews) + 1,
            issue_type="schema_issue",
            description=(
                f"{len(named)} 个 Method 实体的 canonical_name 直接取自抽取产物 "
                f"name，未与任何参考图谱对齐（本篇无人图谱）{qualifier}。"
            ),
            entity_ids=[entity_id for entity_id, _, _ in named],
            suggestion=(
                "人工核对 canonical_name 是否含中文括注或多余修饰；同一方法出现两种"
                "说法时（如「DPR…双编码器」与「DPR + BERT Reader」）确认是否应合并"
                "为一个实体。合并须改 alias 表，不在此层自动做。"
            ),
            details={
                "kind": "self_named_entities",
                "names": {entity_id: name for entity_id, name, _ in named},
                "names_with_cjk": with_cjk,
                "entities_with_aliases": with_alias,
                "alias_count": alias_total,
                "table_notes": list(table.notes),
            },
        )
    )


def _summary(
    entities: list[dict],
    relations: list[dict],
    reviews: list[dict],
    stats: SeedStats,
) -> dict:
    def count(items: list[dict], key: str) -> dict[str, int]:
        counted: dict[str, int] = {}
        for item in items:
            value = item.get(key)
            if value is None:
                continue
            counted[value] = counted.get(value, 0) + 1
        return counted

    return {
        "entity_count": len(entities),
        "relation_count": len(relations),
        "review_item_count": len(reviews),
        "entity_type_counts": count(entities, "entity_type"),
        "relation_type_counts": count(relations, "relation_type"),
        "seed": stats.as_dict(),
    }


# ---------------------------------------------------------------------------
# 便捷入口
# ---------------------------------------------------------------------------


def build_for_paper(
    paper_id: str,
    extraction_doc: dict,
    *,
    policy: EvidencePolicy | None = None,
    mode: str = "auto",
) -> SeedResult:
    """构建一篇的 A 通道产物。

    ``mode`` 三档，缺省 ``auto``：

    - ``auto``：有人工映射表就用（P001），没有就按输入名自建（其余 18 篇）。
    - ``aligned``：**必须**有人工表，缺表直接抛 ``FileNotFoundError``。回归与
      S16 复验用它——否则「表丢了却静默降级成自建」会把对齐结果的退化掩盖掉。
    - ``self_named``：强制自建、忽略已有表，用于两模式对照或表本身待重建时。
    """

    if mode not in ("auto", "aligned", "self_named"):
        raise ValueError(f"未知 mode：{mode}，应为 auto / aligned / self_named")

    if mode == "self_named":
        table = build_self_named_table(paper_id, extraction_doc)
    else:
        try:
            table = load_alias_table(paper_id)
        except FileNotFoundError:
            if mode == "aligned":
                raise
            table = build_self_named_table(paper_id, extraction_doc)

    problems = table.check(extraction_doc=extraction_doc)
    if problems:
        raise ValueError(
            f"{paper_id} 映射表自检未通过（mode={table.mode}），拒绝建图：\n  "
            + "\n  ".join(problems)
        )
    result = build_seed_graph(extraction_doc, table, policy=policy)
    result.mode = table.mode
    return result
