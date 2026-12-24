"""抽取产物里的方法名 → 图谱实体 id 的显式映射表。

**为什么必须显式**：``paper.method.proposed[*]`` 的 ``name`` 是自然语言短语，
例如「DPR（Dense Passage Retriever）双编码器」「in-batch negatives + 1 个 BM25
硬负例的训练目标」，而图谱实体的 ``canonical_name`` 是「Dense Passage Retrieval」
「In-batch Negatives」。两者之间不存在可靠的机械归一（中文括注、参数片段、
一对多拆分、两条来源合并为一个实体都真实存在），任何模糊匹配都会悄悄指错实体。

所以 A 种子通道**只查表**，不做相似度匹配。查不到的一律进 ``review_items``，
既不猜、也不新建实体——后者会让 ``PROPOSES`` 源变成一个凭空造出来的 id，
S16 的验收判据（源必须是既有 ``P001_M001``）就再也无法满足。

表的准确性由 ``AliasTable.check()`` 兜底：目标 id 必须真实存在于参考图谱，
输入里的每个方法条目都必须被表覆盖，``expected`` 计数必须与计算值一致。
表与输入脱节时会直接报错，而不是静默少建边。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from src.paths import GRAPH_DIR
from src.text_utils import normalize_for_match

ALIAS_DIR = GRAPH_DIR / "aliases"

ROLE_PROPOSED = "proposed"
ROLE_USED = "used"

#: ``exact`` 同名 / ``alias`` 别名归一 / ``split`` 一词拆多实体 / ``merged`` 多条来源并一实体 /
#: ``self`` 无参考图谱，按输入名自建实体 / ``unmapped`` 无对应实体，不建边 /
#: 同一目标的角色冲突必须留痕。
RESOLUTIONS = (
    "exact",
    "alias",
    "split",
    "merged",
    "self",
    "unmapped",
    "role_conflict",
)

#: 这几种 resolution 都必须能在参考图谱里查到 ``targets``，用于 ``check(graph_doc=...)``。
GRAPH_RESOLUTIONS = ("exact", "alias", "split", "merged")

#: 表的工作模式：``aligned`` 查人工映射表（P001）；``self_named`` 无参考图谱时自建。
MODE_ALIGNED = "aligned"
MODE_SELF_NAMED = "self_named"

REL_PROPOSES = "PROPOSES"
REL_USES = "USES"

# 人工 P001 表的历史字段名，仅供旧版对照。
PROPOSES_FIELD = "paper.method.proposed[0]"

PROPOSED_FIELD_PREFIX = "paper.method.proposed["
USED_FIELD_PREFIX = "paper.method.used_not_proposed["


@dataclass(frozen=True)
class AliasEntry:
    """一个输入方法名到图谱实体的对齐结论。"""

    source_field: str
    raw_name: str
    role: str
    targets: tuple[str, ...]
    resolution: str
    note: str = ""
    relation_type: str | None = None

    @property
    def unmapped(self) -> bool:
        """不建边。``role_conflict`` 也是——它有一条同名边已占位，不能重复建。"""

        return self.resolution in ("unmapped", "role_conflict") or not self.targets


@dataclass(frozen=True)
class MethodRoleEdge:
    """去重后的一条方法角色边（``Paper --PROPOSES/USES--> Method``）。"""

    relation_type: str
    target_id: str
    #: 贡献该边的输入名称，可能多条（同一实体被多个短语提到）。
    raw_names: tuple[str, ...] = ()
    source_fields: tuple[str, ...] = ()


@dataclass
class AliasTable:
    paper_id: str
    entries: list[AliasEntry] = field(default_factory=list)
    target_graph: str | None = None
    source_extraction: str | None = None
    version: int = 1
    expected: dict = field(default_factory=dict)
    #: ``aligned``：人工映射表，目标必须是参考图谱里的既有实体。
    #: ``self_named``：无参考图谱，实体 id 由本表按输入顺序自建。
    mode: str = MODE_ALIGNED
    #: ``entity_id → {canonical_name, method_category, aliases}``。
    #: A 通道据此自建 Method 实体，不依赖参考图谱文件是否在场。
    entity_defaults: dict[str, dict] = field(default_factory=dict)
    #: 建表时的提示（超长名、跳过原因等），供人工审表时先看。
    notes: list[str] = field(default_factory=list)

    # ---- 查询 -------------------------------------------------------------

    def entry_for(self, source_field: str) -> AliasEntry | None:
        for entry in self.entries:
            if entry.source_field == source_field:
                return entry
        return None

    def resolve(self, source_field: str) -> list[str]:
        entry = self.entry_for(source_field)
        return list(entry.targets) if entry else []

    @property
    def unmapped(self) -> list[AliasEntry]:
        return [entry for entry in self.entries if entry.unmapped]

    # ---- 派生边 -----------------------------------------------------------

    def method_role_edges(self) -> list[MethodRoleEdge]:
        """把映射表折算成去重后的 ``PROPOSES`` / ``USES`` 边。

        去重按 ``(relation_type, target_id)``：``FAISS`` 被 ``proposed[3]`` 与
        ``used[2]`` 同时提到，只应是一条 ``USES``。合并时保序——先出现的
        ``raw_name`` 在前，便于回溯证据选择。
        """

        bucket: dict[tuple[str, str], tuple[list[str], list[str]]] = {}
        order: list[tuple[str, str]] = []

        for entry in self.entries:
            if entry.unmapped:
                continue
            relation_type = entry.relation_type or REL_USES
            for target in entry.targets:
                key = (relation_type, target)
                if key not in bucket:
                    bucket[key] = ([], [])
                    order.append(key)
                names, fields_ = bucket[key]
                if entry.raw_name not in names:
                    names.append(entry.raw_name)
                fields_.append(entry.source_field)

        return [
            MethodRoleEdge(
                relation_type=relation_type,
                target_id=target,
                raw_names=tuple(bucket[(relation_type, target)][0]),
                source_fields=tuple(bucket[(relation_type, target)][1]),
            )
            for relation_type, target in order
        ]

    def counts(self) -> dict[str, int]:
        edges = self.method_role_edges()
        return {
            "proposes": sum(1 for edge in edges if edge.relation_type == REL_PROPOSES),
            "uses": sum(1 for edge in edges if edge.relation_type == REL_USES),
            "unmapped": len(self.unmapped),
        }

    # ---- 自检 -------------------------------------------------------------

    def check(
        self,
        graph_doc: dict | None = None,
        extraction_doc: dict | None = None,
    ) -> list[str]:
        """返回问题清单；空列表表示表可用。任何一条都意味着不应开建边。"""

        problems: list[str] = []

        seen: set[str] = set()
        for entry in self.entries:
            if entry.source_field in seen:
                problems.append(f"source_field 重复：{entry.source_field}")
            seen.add(entry.source_field)

            if entry.resolution not in RESOLUTIONS:
                problems.append(
                    f"{entry.source_field} 的 resolution 非法：{entry.resolution}"
                )
            if entry.unmapped and entry.targets:
                problems.append(
                    f"{entry.source_field} 标为 unmapped 却给了 targets={list(entry.targets)}"
                )
            if not entry.unmapped and not entry.targets:
                problems.append(f"{entry.source_field} 非 unmapped 却无 targets")
            if entry.role not in (ROLE_PROPOSED, ROLE_USED):
                problems.append(f"{entry.source_field} 的 role 非法：{entry.role}")

        if graph_doc is not None and self.mode == MODE_ALIGNED:
            known = {str(item.get("entity_id")) for item in graph_doc.get("entities") or []}
            for entry in self.entries:
                for target in entry.targets:
                    if target not in known:
                        problems.append(
                            f"{entry.source_field} 指向不存在的实体 {target}"
                            f"（{entry.raw_name}）"
                        )

            edges = self.method_role_edges()
            proposes = {e.target_id for e in edges if e.relation_type == REL_PROPOSES}
            uses = {e.target_id for e in edges if e.relation_type == REL_USES}
            overlap = proposes & uses
            if overlap:
                problems.append(
                    f"同一实体同时被 PROPOSES 与 USES 指向：{sorted(overlap)}"
                    "（FIX-1 要求二者互斥）"
                )

            types = {
                str(item.get("entity_id")): str(item.get("entity_type"))
                for item in graph_doc.get("entities") or []
            }
            for edge in edges:
                if types.get(edge.target_id) != "Method":
                    problems.append(
                        f"{edge.relation_type} 的目标 {edge.target_id} 类型为 "
                        f"{types.get(edge.target_id)}，应为 Method"
                    )

        if extraction_doc is not None:
            problems.extend(self._check_coverage(extraction_doc))

        actual = self.counts()
        for key, want in (self.expected or {}).items():
            if key in actual and actual[key] != want:
                problems.append(
                    f"expected.{key}={want} 与实际 {actual[key]} 不符"
                    f"（表内容变了但 expected 未同步）"
                )

        if self.entity_defaults:
            used_targets = {
                target
                for entry in self.entries
                for target in entry.targets
            }
            missing = sorted(used_targets - set(self.entity_defaults))
            if missing:
                problems.append(
                    f"entity_defaults 缺少以下目标实体的名称与分类：{missing}"
                    "（A 通道无法为它们建实体）"
                )
            unused = sorted(set(self.entity_defaults) - used_targets)
            if unused:
                problems.append(
                    f"entity_defaults 含未被任何条目使用的实体：{unused}"
                    "（表已过期，可能是输入方法被删）"
                )

        return problems

    def _check_coverage(self, extraction_doc: dict) -> list[str]:
        """输入里的每个方法条目都必须在表里出现，否则就是静默漏项。"""

        method = ((extraction_doc.get("paper") or {}).get("method") or {})
        problems: list[str] = []

        for role, key, prefix in (
            (ROLE_PROPOSED, "proposed", PROPOSED_FIELD_PREFIX),
            (ROLE_USED, "used_not_proposed", USED_FIELD_PREFIX),
        ):
            items = method.get(key) or []
            for index, item in enumerate(items):
                source_field = f"{prefix}{index}]"
                entry = self.entry_for(source_field)
                if entry is None:
                    problems.append(
                        f"输入 {source_field}（{item.get('name')}）未在映射表中"
                    )
                    continue
                if entry.role != role:
                    problems.append(
                        f"{source_field} 的 role 应为 {role}，表中为 {entry.role}"
                    )
                raw = str(item.get("name") or "")
                if entry.raw_name != raw:
                    problems.append(
                        f"{source_field} 的 raw_name 与输入不一致："
                        f"表={entry.raw_name!r} 输入={raw!r}"
                    )

        extra = {
            entry.source_field
            for entry in self.entries
            if entry.source_field not in {
                f"{PROPOSED_FIELD_PREFIX}{i}]" for i in range(len(method.get("proposed") or []))
            }
            | {
                f"{USED_FIELD_PREFIX}{i}]"
                for i in range(len(method.get("used_not_proposed") or []))
            }
        }
        if extra:
            problems.append(f"映射表存在输入中不存在的字段：{sorted(extra)}")

        return problems


# ---------------------------------------------------------------------------
# 自建模式（语料内无人图谱的 18 篇）
# ---------------------------------------------------------------------------

#: 自建实体 id：``{paper_id}_M{seq:03d}``，``seq`` 按输入首次出现顺序从 1 开始。
SELF_ID_TEMPLATE = "{paper_id}_M{seq:03d}"

#: 名字超过这个长度会记进 ``AliasTable.notes``，提示人工缩写。**不自动截断**。
SELF_NAME_SOFT_LIMIT = 120

#: 从 ``name`` 抽英文术语作检索别名（**只增信息，不改 ``canonical_name``**）。
#: 抽取产物的 name 多是中文描述（「BM25 检索基线」），英文查询原本命中不了，
#: 而术语本身就在串里，机械抽出来即可，不需要猜测实体身份。
LATIN_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,+\-/&']*")

#: 段内再切：``FAISS + HNSW`` → 两个术语，不合成一个复合串。
SEGMENT_SPLIT = re.compile(r"[+/&,;()]")

#: 公式不是术语：``内积相似度 sim(q,p) = E_Q(q)^T E_P(p)`` 整条跳过。
#: 不跳过会抽出 ``sim`` / ``T E`` 这类碎片，检索时纯噪音。
MATH_MARK = re.compile(r"[=^_<>]")

#: 作者引用不是方法名：``Feng et al. (2020) 的 KG 子图检索`` → 只留 ``KG``。
CITATION_MARK = re.compile(r"\bet\s+al\b", re.IGNORECASE)

#: 泛词不作别名（``on`` / ``the`` 之类命中率过高，等于没过滤）。
ALIAS_STOPWORDS = frozenset(
    {
        "the", "a", "an", "of", "and", "or", "for", "with", "via", "using",
        "based", "on", "in", "to", "from", "by", "at", "as", "is", "are",
        "be", "this", "that", "we", "our", "it", "its",
    }
)

#: 单个实体最多几个别名：再多就成了关键词堆，反而降低检索精度。
MAX_SELF_ALIASES = 4


def _self_name_key(raw_name: str) -> str:
    """自建模式的同名判定键。

    只做空白/兼容字符归一、大小写折叠、去首尾标点。**不剥括注、不拆词、不做相似度**——
    「DPR（Dense Passage Retrieval）双编码器」与「Dense Passage Retrieval」在自建模式下
    就是两个实体。宁可多建一个待人工合并的节点（可追溯），也不猜它们是不是同一个方法：
    猜错会静默把两条边并错，且事后无法从产物里看出发生过合并。
    """

    key = normalize_for_match(raw_name).casefold()
    return key.strip(" .,;:：；、()（）")


def _self_canonical(raw_name: str) -> str:
    """自建实体的 ``canonical_name``：归一后去首尾标点，**不截断**。

    截断会让 ``canonical_name`` 不再是引用原文的子串，R12 端点匹配与人工回溯同时失真。
    超长名只记 ``notes``，交人工决定怎么缩写。
    """

    canonical = normalize_for_match(raw_name).strip(" .,;:：；、")
    return canonical or normalize_for_match(raw_name)


def _relation_of(role: str, item: dict) -> str:
    """旧版自命名诊断只认可显式贡献措辞，正式 V2 必须查表。"""
    quote = (item.get("evidence") or {}).get("quote", "")
    if role == ROLE_PROPOSED and re.search(r"\bwe (propose|introduce|design|present)\b", quote, re.I):
        return REL_PROPOSES
    return REL_USES


def _self_expected(entries: list[AliasEntry]) -> dict[str, int]:
    """按入口顺序算出去重后的边数，供 ``check()`` 对账。"""

    proposes: set[str] = set()
    uses: set[str] = set()
    for entry in entries:
        if entry.unmapped:
            continue
        bucket = proposes if entry.relation_type == REL_PROPOSES else uses
        bucket.update(entry.targets)
    return {
        "proposes": len(proposes),
        "uses": len(uses),
        "unmapped": sum(1 for entry in entries if entry.unmapped),
    }


def _self_aliases(raw_name: str, canonical: str) -> list[str]:
    """从 ``name`` 抽英文术语作 ``aliases``。

    **只增信息、不改主名**：``canonical_name`` 仍是抽取产物原值，别名只是让检索
    能用「BM25」「FAISS」「DPR」这类术语命中中文描述型实体。

    三条过滤都是实测出来的，不是预防性设计：

    - 含 ``= ^ _ < >`` 的名字是公式，整条跳过（否则抽出 ``sim`` / ``T E``）
    - 含 ``et al`` 的片段是作者引用，不是方法名
    - 每个词都只有 1 个字母的片段是记号碎片（``T E``），丢掉；``QA`` 这种 2 字符缩写保留
    """

    if MATH_MARK.search(raw_name):
        return []

    seen = {canonical.casefold()}
    aliases: list[str] = []
    for segment in LATIN_SEGMENT.findall(raw_name):
        for part in SEGMENT_SPLIT.split(segment):
            candidate = " ".join(part.split()).strip(" .,-'")
            if len(candidate) < 2 or candidate.isdigit():
                continue
            if not re.search(r"[A-Za-z]{2,}", candidate):
                continue
            if not any(len(word) >= 2 for word in candidate.split()):
                continue
            lowered = candidate.casefold()
            if lowered in ALIAS_STOPWORDS or lowered in seen:
                continue
            if CITATION_MARK.search(candidate):
                continue
            seen.add(lowered)
            aliases.append(candidate)
            if len(aliases) >= MAX_SELF_ALIASES:
                return aliases
    return aliases


def build_self_named_table(
    paper_id: str,
    extraction_doc: dict,
    *,
    source_extraction: str | None = None,
    version: int = 1,
) -> AliasTable:
    """无参考图谱时，按输入方法名自建映射表。

    三条规则，都不能松：

    1. **同名复用**：``proposed[3]`` 与 ``used_not_proposed[2]`` 都叫 ``FAISS`` 时只建
       一个 ``_Mnnn`` 实体，不重复建。
    2. 自建模式仅按提出措辞识别，正式语料使用核验表。
    3. **角色冲突不建边**：同一名字若要产两种关系，后来的那条记 ``role_conflict``、
       不建边。一个实体不能既被提出又被使用；冲突交人工判，不用合并掩盖。
    """

    method = (extraction_doc.get("paper") or {}).get("method") or {}

    entries: list[AliasEntry] = []
    defaults: dict[str, dict] = {}
    assigned: dict[str, str] = {}
    role_of: dict[str, str] = {}
    notes: list[str] = []
    seq = 0

    for role, key, prefix in (
        (ROLE_PROPOSED, "proposed", PROPOSED_FIELD_PREFIX),
        (ROLE_USED, "used_not_proposed", USED_FIELD_PREFIX),
    ):
        for index, item in enumerate(method.get(key) or []):
            source_field = f"{prefix}{index}]"
            # 保留原值（不 strip）：``_check_coverage`` 按逐字比对，strip 过就会被判
            # 「表与输入不一致」——空白名恰恰是这条检查唯一会遇到的边界。
            raw_name = str(item.get("name") or "")
            relation_type = _relation_of(role, item)
            name_key = _self_name_key(raw_name)

            if not name_key:
                entries.append(
                    AliasEntry(source_field, raw_name, role, (), "unmapped", "名称为空")
                )
                continue

            target = assigned.get(name_key)
            if target is None:
                seq += 1
                target = SELF_ID_TEMPLATE.format(paper_id=paper_id, seq=seq)
                canonical = _self_canonical(raw_name)
                assigned[name_key] = target
                role_of[target] = relation_type
                defaults[target] = {
                    "canonical_name": canonical,
                    "aliases": _self_aliases(raw_name, canonical),
                    "self_named": True,
                }
                if len(canonical) > SELF_NAME_SOFT_LIMIT:
                    notes.append(
                        f"{target} 的 canonical_name 长 {len(canonical)} 字符，"
                        f"建议人工缩写：{canonical[:60]}…"
                    )
                entries.append(
                    AliasEntry(source_field, raw_name, role, (target,), "self", relation_type=relation_type)
                )
                continue

            if role_of[target] == relation_type:
                entries.append(
                    AliasEntry(source_field, raw_name, role, (target,), "self", relation_type=relation_type)
                )
                continue

            entries.append(
                AliasEntry(
                    source_field,
                    raw_name,
                    role,
                    (),
                    "role_conflict",
                    f"{target} 已用作 {role_of[target]}，本条要产 {relation_type}",
                )
            )

    return AliasTable(
        paper_id=paper_id,
        entries=entries,
        source_extraction=source_extraction,
        version=version,
        mode=MODE_SELF_NAMED,
        expected=_self_expected(entries),
        entity_defaults=defaults,
        notes=notes,
    )


def alias_path(paper_id: str) -> Path:
    return ALIAS_DIR / f"{paper_id}.json"


def load_alias_table(paper_id: str, path: Path | None = None) -> AliasTable:
    """按 paper_id 读取映射表。文件缺失直接抛错——缺表就不能建边。"""

    target = path or alias_path(paper_id)
    if not target.exists():
        raise FileNotFoundError(f"缺少方法名映射表：{target}")

    data = json.loads(target.read_text(encoding="utf-8"))
    entries = [
        AliasEntry(
            source_field=str(item["source_field"]),
            raw_name=str(item["raw_name"]),
            role=str(item["role"]),
            targets=tuple(str(t) for t in item.get("targets") or ()),
            resolution=str(item.get("resolution") or "alias"),
            note=str(item.get("note") or ""),
            # 冻结 P001 人工表的既有目标，不按源数组顺序推断贡献。
            relation_type=item.get("relation_type") or (
                REL_PROPOSES if item.get("targets") == ["P001_M001"] and item["role"] == ROLE_PROPOSED else REL_USES
            ),
        )
        for item in data.get("entries") or []
    ]
    return AliasTable(
        paper_id=str(data.get("paper_id") or paper_id),
        entries=entries,
        target_graph=data.get("target_graph"),
        source_extraction=data.get("source_extraction"),
        version=int(data.get("version") or 1),
        expected=dict(data.get("expected") or {}),
        mode=str(data.get("mode") or MODE_ALIGNED),
        entity_defaults={
            str(key): dict(value)
            for key, value in (data.get("entity_defaults") or {}).items()
        },
        notes=[str(note) for note in data.get("notes") or []],
    )


def normalized_key(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.casefold())


def load_review_table(pid: str, paper: dict, *, path: Path | None = None) -> dict:
    target = path or (ALIAS_DIR / "v2" / f"{pid}.json")
    table = json.loads(target.read_text(encoding="utf8"))
    check_review_table(table, pid, paper)
    return table


def check_review_table(table: dict, pid: str, paper: dict) -> None:
    from src.extraction.validators import METHOD_CATEGORIES, METRIC_CATEGORIES, USES_ROLES

    if table.get("version") != 2 or table["paper_id"] != pid or paper["paper_id"] != pid:
        raise ValueError(f"{pid} 核验表编号或版本错误")
    def reviewed(row):
        return (row.get("decided_by") in ("Agent", "human")
                and row.get("verified_by", "agent") in ("agent", "human"))

    def nonempty(value):
        return isinstance(value, str) and bool(value.strip())

    expected = {}
    for field in ("method.proposed", "method.used_not_proposed", "datasets", "metrics", "task"):
        items = paper["method"][field.split(".")[1]] if field.startswith("method") else paper[field]
        for index, item in enumerate(items):
            expected[f"paper.{field}[{index}]"] = item.get("name") or item.get("text")
    covered = set()
    seen = set()
    valid_contrib_statuses = {"proposed_new", "adapted", "reused", "surveyed_only", "uncertain"}
    for e in table["entries"]:
        field = e["source_field"]
        if field != "body":
            if field not in expected or expected[field] != e["raw_name"]:
                raise ValueError(f"{pid} 核验表字段重复或已漂移 {field}")
            covered.add(field)
        if not reviewed(e) or not e["basis"].strip() or not e["quote"].strip():
            raise ValueError(f"{pid} 缺少裁决或依据 {field}")
        contrib_status = e.get("contribution_status")
        if contrib_status is not None and contrib_status not in valid_contrib_statuses:
            raise ValueError(f"{pid} 非法贡献状态 {contrib_status!r} ({field})")
        kind, rel = e.get("entity_type"), e["relation_type"]
        origin = e["origin"]
        if contrib_status == "surveyed_only" and rel:
            raise ValueError(f"{pid} 仅综述对象不得新增实验关系 {field}")
        if contrib_status in {"adapted", "reused", "uncertain"} and rel == "PROPOSES" and not e.get("confirmed_contribution"):
            raise ValueError(f"{pid} 未经贡献核验的 {contrib_status} 候选不得自动生成 PROPOSES ({field})")
        if not kind and not rel and origin in {"surveyed_only", "excluded", "uncertain"}:
            continue
        usage = {"Method": "USES", "Dataset": "USES_DATASET", "Metric": "EVALUATES_WITH", "Task": None}
        if kind not in usage or origin not in {"used", "proposed_by_this_paper", "surveyed_only"}:
            raise ValueError(f"{pid} 非法实体或来源 {field}")
        want = "PROPOSES" if origin == "proposed_by_this_paper" else usage[kind]
        if rel != want or (origin == "surveyed_only" and rel) or (kind == "Task" and rel):
            raise ValueError(f"{pid} 关系与来源矛盾 {field}")
        key = (kind, normalized_key(e["canonical_name"]))
        if not key[1] or key in seen:
            raise ValueError(f"{pid} 重复或冲突实体 {key}")
        seen.add(key)
        if kind == "Method" and (e["method_category"] not in METHOD_CATEGORIES or
                                 e["role"] not in (USES_ROLES if rel == "USES" else {"proposed_contribution"})):
            raise ValueError(f"{pid} 方法分类或角色错误 {field}")
        if kind == "Metric" and e["metric_category"] not in METRIC_CATEGORIES:
            raise ValueError(f"{pid} 指标分类错误 {field}")
    missing = [f for f in expected if f not in covered]
    if missing:
        raise ValueError(f"{pid} 未核验 {missing}")
    active = {(e.get("entity_type"), e["canonical_name"]) for e in table["entries"]
              if e.get("entity_type") and e["origin"] != "surveyed_only"}
    pairs = set()
    if not isinstance(table.get("applied_to", []), list):
        raise ValueError(f"{pid} applied_to 须为数组")
    for row in table.get("applied_to", []):
        if not isinstance(row, dict):
            raise ValueError(f"{pid} applied_to 条目错误")
        pair = row.get("method"), row.get("task")
        quotes = row.get("quotes")
        if (not all(map(nonempty, pair)) or ("Method", pair[0]) not in active
                or ("Task", pair[1]) not in active or pair in pairs
                or row.get("decision") not in ("CONFIRMED", "REJECTED")
                or not isinstance(quotes, list) or not quotes or not all(map(nonempty, quotes))
                or not reviewed(row) or not nonempty(row.get("basis"))):
            raise ValueError(f"{pid} applied_to 裁决错误或重复 {pair}")
        pairs.add(pair)
    for pos, correction in table["citations"].items():
        decision = correction.get("decision")
        if (not pos.isdecimal() or int(pos) < 1 or not reviewed(correction)
                or decision not in ("CONFIRMED", "REJECTED", "NOT_CITED")
                or ("surface" in correction and (decision != "CONFIRMED"
                                                 or not nonempty(correction["surface"])))
                or (decision == "NOT_CITED" and not nonempty(correction.get("basis")))):
            raise ValueError(f"{pid} 引用裁决错误 {pos}")
