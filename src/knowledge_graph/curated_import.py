"""Curated v1 引用子图的加载、校验与 Neo4j 导入适配。

只处理正式 Curated 产物（跨论文实体/关系数组），不假设与 shadow 单篇文档同形。
不把 review_item_resolutions 导入为图谱事实。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.extraction.validators import RELATION_SIGNATURE
from src.knowledge_graph.graph_artifact_adapter import select_relation_evidence
from src.schemas.entity import ENTITY_TYPES, Entity, EntityType
from src.schemas.relation import Relation, RelationType

DEFAULT_DATASET_ID = "curated_v1"
DEFAULT_INPUT_DIR = Path("data/graph/curated/v1")
EXPECTED_ENTITY_COUNT = 81
EXPECTED_RELATION_COUNT = 71
FORBIDDEN_RELATION_IDS = frozenset({"P017_R026", "P017_R034"})

_V2_RELATIONS = frozenset({"CITES", "AUTHORED_BY", "PROPOSES", "USES", "USES_DATASET",
                           "EVALUATES_WITH", "APPLIED_TO"})
ALLOWED_RELATION_TYPES = {"v1": frozenset({"CITES"}), "v2": _V2_RELATIONS,
                          "v3": _V2_RELATIONS | {"DEFINED_AS"}}
ALLOWED_ENTITY_TYPES = {"v1": frozenset({"Paper"}), "v2": frozenset(ENTITY_TYPES), "v3": frozenset(ENTITY_TYPES)}

FROZEN_HASHES = {
    "entities.json": "e6ec592d10c7efe2e63623ee2955fd69cb64ee2dc58bb865c05c789f165aa58b",
    "relations.json": "15be76235765388bbbb475a213c3b38ae1cca62e9a30dcc727c5379c5e3706e8",
    "review_item_resolutions.json": "f3069a0adc1dcaa40446a59aa22239617717fbc24499143d6fb8beffa518caff",
    "manifest.json": "7bbe5086ae8a2f9c86a2bc79e3b2e35fee2a8fc77b2097c3c692f9a121412bab",
}


_DATASET_ID = re.compile(r"curated_v([1-9][0-9]*)(?:_[A-Za-z0-9]+(?:[_-][A-Za-z0-9]+)*)?")


def curated_version_number(dataset_id: str | None) -> int | None:
    """仅识别完整命名空间，后缀只隔离数据，不参与版本比较。"""
    match = _DATASET_ID.fullmatch(dataset_id or "")
    return int(match[1]) if match else None


def is_projected_dataset(dataset_id: str | None) -> bool:
    """v2 起使用 KGInstance、KGGlobal 和固定关系模板。"""
    return (curated_version_number(dataset_id) or 0) >= 2


def supports_defined_as(dataset_id: str | None) -> bool:
    """v3 起支持带原文锚点的 DEFINED_AS。"""
    return (curated_version_number(dataset_id) or 0) >= 3


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stable_json_dumps(value: Any) -> str:
    """稳定、可逆的 JSON 序列化，用于 Neo4j 字符串属性。"""

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def stable_json_loads(text: str | None) -> Any:
    if text is None or text == "":
        return None
    return json.loads(text)


@dataclass
class CuratedEntityRecord:
    entity_id: str
    entity_type: str
    canonical_name: str
    original_canonical_name: str | None
    aliases: list[str]
    description: str | None
    paper_id: str | None
    name_resolved: bool | None
    name_resolution_review_keys: list[str]
    external: Any
    evidence: Any
    raw: dict[str, Any]


@dataclass
class CuratedRelationRecord:
    relation_id: str
    relation_type: str
    source_entity_id: str
    target_entity_id: str
    paper_id: str
    review_key: str | None
    shadow_path: str | None
    confidence: Any
    target_resolved: bool | None
    human_decision: str | None
    reviewer: str | None
    reviewed_at: str | None
    evidence: list[dict[str, Any]]
    evidence_text: str
    section: str | None
    page: int | None
    raw: dict[str, Any]


@dataclass
class CuratedBundle:
    input_dir: Path
    entities: list[CuratedEntityRecord]
    relations: list[CuratedRelationRecord]
    resolutions: list[dict[str, Any]]
    manifest: dict[str, Any]
    file_hashes: dict[str, str]
    dataset_id: str = DEFAULT_DATASET_ID
    warnings: list[str] = field(default_factory=list)


class CuratedImportError(ValueError):
    """Curated 数据或导入前置条件不满足。"""


def _evidence_text(item: dict) -> str:
    return str(item.get("evidence_text") or item.get("quote") or "").strip()


def load_curated_bundle(
    input_dir: Path,
    *,
    dataset_id: str = DEFAULT_DATASET_ID,
    require_frozen_hashes: bool = True,
) -> CuratedBundle:
    """从目录加载并做结构校验。默认核对手动冻结哈希。"""

    input_dir = Path(input_dir)
    required = [
        "entities.json",
        "relations.json",
        "review_item_resolutions.json",
        "manifest.json",
    ]
    missing = [name for name in required if not (input_dir / name).is_file()]
    if missing:
        raise CuratedImportError(f"缺少 Curated 文件: {missing}")

    try:
        entities_raw = json.loads((input_dir / "entities.json").read_text(encoding="utf-8"))
        relations_raw = json.loads((input_dir / "relations.json").read_text(encoding="utf-8"))
        resolutions_raw = json.loads(
            (input_dir / "review_item_resolutions.json").read_text(encoding="utf-8")
        )
        manifest = json.loads((input_dir / "manifest.json").read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CuratedImportError(f"Curated JSON 损坏: {exc}") from exc

    if not isinstance(entities_raw, list):
        raise CuratedImportError("entities.json 必须是数组")
    if not isinstance(relations_raw, list):
        raise CuratedImportError("relations.json 必须是数组")
    if not isinstance(resolutions_raw, list):
        raise CuratedImportError("review_item_resolutions.json 必须是数组")
    if not isinstance(manifest, dict):
        raise CuratedImportError("manifest.json 必须是对象")

    file_hashes = {name: sha256_file(input_dir / name) for name in required}
    version = manifest.get("dataset_version", "v1")
    projected = is_projected_dataset(dataset_id)
    # 命名空间必须与 manifest 的真实版本一致。v1 仍可使用历史自定义名称。
    expected = f"v{curated_version_number(dataset_id)}" if projected else "v1"
    if version != expected:
        raise CuratedImportError("数据集与版本不一致")
    # 后续版本沿用已知白名单，不因版本号增大而开放未知关系。
    schema = "v3" if supports_defined_as(dataset_id) else version
    if projected:
        for name in required[:-1]:
            if manifest.get("output_files", {}).get(name, {}).get("sha256") != file_hashes[name]:
                raise CuratedImportError(f"manifest 哈希不符 {name}")
    elif require_frozen_hashes:
        for name, expected in FROZEN_HASHES.items():
            actual = file_hashes[name]
            if actual != expected:
                raise CuratedImportError(
                    f"哈希不匹配: {name} expected={expected} actual={actual}"
                )
        outputs = manifest.get("output_files") or {}
        for name in ("entities.json", "relations.json", "review_item_resolutions.json"):
            declared = ((outputs.get(name) or {}).get("sha256") or "").strip()
            if declared and declared != file_hashes[name]:
                raise CuratedImportError(
                    f"manifest 声明哈希与文件不符: {name} declared={declared} actual={file_hashes[name]}"
                )

    entities = [_parse_entity(row, index, schema) for index, row in enumerate(entities_raw)]
    relations = [_parse_relation(row, index, schema) for index, row in enumerate(relations_raw)]
    _validate_graph(entities, relations)
    if projected:
        types = {e.entity_id: e.entity_type for e in entities}
        for e in entities:
            if e.raw.get("unmatched_reference") or not str(e.raw.get("global_id", "")).startswith(
                    "G_" + e.entity_type.upper() + "_") or not e.raw.get("global_name"):
                raise CuratedImportError(f"非法全局实体 {e.entity_id}")
        for r in relations:
            source, target = RELATION_SIGNATURE[r.relation_type]
            targets = (target,) if isinstance(target, str) else target
            if types[r.source_entity_id] != source or types[r.target_entity_id] not in targets:
                raise CuratedImportError(f"非法关系端点 {r.relation_id}")

    return CuratedBundle(
        input_dir=input_dir,
        entities=entities,
        relations=relations,
        resolutions=list(resolutions_raw),
        manifest=manifest,
        file_hashes=file_hashes,
        dataset_id=dataset_id,
    )


def _parse_entity(row: Any, index: int, version="v1") -> CuratedEntityRecord:
    if not isinstance(row, dict):
        raise CuratedImportError(f"entities[{index}] 不是对象")
    entity_id = str(row.get("entity_id") or "").strip()
    entity_type = str(row.get("entity_type") or "").strip()
    canonical_name = str(row.get("canonical_name") or "").strip()
    if not entity_id or not entity_type or not canonical_name:
        raise CuratedImportError(f"entities[{index}] 缺少必要字段")
    if entity_type not in ALLOWED_ENTITY_TYPES[version]:
        raise CuratedImportError(f"{entity_id}: 未授权实体类型 {entity_type}")
    aliases = [str(a) for a in (row.get("aliases") or [])]
    keys = row.get("name_resolution_review_keys") or []
    if not isinstance(keys, list):
        raise CuratedImportError(f"{entity_id}: name_resolution_review_keys 必须是数组")
    return CuratedEntityRecord(
        entity_id=entity_id,
        entity_type=entity_type,
        canonical_name=canonical_name,
        original_canonical_name=(
            None
            if row.get("original_canonical_name") is None
            else str(row.get("original_canonical_name"))
        ),
        aliases=aliases,
        description=None if row.get("description") is None else str(row.get("description")),
        paper_id=None if row.get("paper_id") is None else str(row.get("paper_id")),
        name_resolved=row.get("name_resolved"),
        name_resolution_review_keys=[str(k) for k in keys],
        external=row.get("external"),
        evidence=row.get("evidence"),
        raw=dict(row),
    )


def _parse_relation(row: Any, index: int, version="v1") -> CuratedRelationRecord:
    if not isinstance(row, dict):
        raise CuratedImportError(f"relations[{index}] 不是对象")
    relation_id = str(row.get("relation_id") or "").strip()
    relation_type = str(row.get("relation_type") or "").strip()
    source_id = str(row.get("source_entity_id") or "").strip()
    target_id = str(row.get("target_entity_id") or "").strip()
    paper_id = str(row.get("paper_id") or "").strip()
    if not relation_id or not relation_type or not source_id or not target_id or not paper_id:
        raise CuratedImportError(f"relations[{index}] 缺少必要字段")
    if version == "v1" and relation_id in FORBIDDEN_RELATION_IDS:
        raise CuratedImportError(f"禁止导入历史驳回关系: {relation_id}")
    if relation_type not in ALLOWED_RELATION_TYPES[version]:
        raise CuratedImportError(f"{relation_id}: 未授权关系类型 {relation_type}")
    decision = str(row.get("human_decision") or "").strip().upper()
    if decision and decision != "CONFIRMED":
        raise CuratedImportError(f"{relation_id}: 非 CONFIRMED 关系不得导入 ({decision})")
    evidence = row.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        raise CuratedImportError(f"{relation_id}: evidence 必须是非空数组")
    if relation_type == "DEFINED_AS":
        if (source_id == target_id or not row.get("role") or not row.get("definition_summary")
                or not row.get("definition_entry_id") or row.get("origin") != "definition_channel"
                or any(not isinstance(ev, dict) or not ev.get("pdf_pages") or not ev.get("chunk_ids")
                       or not ev.get("evidence_text") or not ev.get("chunk_uid")
                       or any(not cid.startswith(paper_id + ":") for cid in ev["chunk_ids"])
                       for ev in evidence)):
            raise CuratedImportError(f"{relation_id}: 定义关系缺少有效原文锚点或来源")
    selected = select_relation_evidence(evidence, relation_type)
    text = _evidence_text(selected)
    if not text:
        raise CuratedImportError(f"{relation_id}: 无法选出代表性证据文本")
    page = selected.get("page")
    return CuratedRelationRecord(
        relation_id=relation_id,
        relation_type=relation_type,
        source_entity_id=source_id,
        target_entity_id=target_id,
        paper_id=paper_id,
        review_key=None if row.get("review_key") is None else str(row.get("review_key")),
        shadow_path=None if row.get("shadow_path") is None else str(row.get("shadow_path")),
        confidence=row.get("confidence"),
        target_resolved=row.get("target_resolved"),
        human_decision=row.get("human_decision"),
        reviewer=None if row.get("reviewer") is None else str(row.get("reviewer")),
        reviewed_at=None if row.get("reviewed_at") is None else str(row.get("reviewed_at")),
        evidence=[item for item in evidence if isinstance(item, dict)],
        evidence_text=text,
        section=str(selected.get("section") or "") or None,
        page=int(page) if page is not None else None,
        raw=dict(row),
    )


def _validate_graph(
    entities: list[CuratedEntityRecord], relations: list[CuratedRelationRecord]
) -> None:
    entity_ids = [e.entity_id for e in entities]
    if len(entity_ids) != len(set(entity_ids)):
        raise CuratedImportError("存在重复 entity_id")
    relation_ids = [r.relation_id for r in relations]
    if len(relation_ids) != len(set(relation_ids)):
        raise CuratedImportError("存在重复 relation_id")
    entity_set = set(entity_ids)
    for rel in relations:
        if rel.source_entity_id not in entity_set:
            raise CuratedImportError(
                f"{rel.relation_id}: 缺少源端点 {rel.source_entity_id}"
            )
        if rel.target_entity_id not in entity_set:
            raise CuratedImportError(
                f"{rel.relation_id}: 缺少目标端点 {rel.target_entity_id}"
            )


def summarize_bundle(bundle: CuratedBundle) -> dict[str, Any]:
    sources = sorted({r.paper_id for r in bundle.relations})
    targets = {r.target_entity_id for r in bundle.relations}
    source_nodes = {r.source_entity_id for r in bundle.relations}
    name_resolved_true = sum(1 for e in bundle.entities if e.name_resolved is True)
    name_resolved_false = sum(1 for e in bundle.entities if e.name_resolved is False)
    return {
        "dataset_id": bundle.dataset_id,
        "entities": len(bundle.entities),
        "relations": len(bundle.relations),
        "resolutions": len(bundle.resolutions),
        "source_papers": sources,
        "source_paper_count": len(sources),
        "source_entity_count": len(source_nodes),
        "target_entity_count": len(targets),
        "dangling": 0,
        "name_resolved_true": name_resolved_true,
        "name_resolved_false": name_resolved_false,
        "file_hashes": bundle.file_hashes,
        "manifest_sha256": bundle.file_hashes.get("manifest.json"),
        "forbidden_present": sorted(
            rid
            for rid in FORBIDDEN_RELATION_IDS
            if not is_projected_dataset(bundle.dataset_id) and rid in {r.relation_id for r in bundle.relations}
        ),
    }


class ProjectedEntity(Entity):
    """仅供检索使用的冻结图谱索引，不修改落盘实体。"""

    group_id: str
    proposer: str | None = None


def _proposers(bundle: CuratedBundle) -> dict[str, str]:
    methods = {e.entity_id: e.canonical_name.casefold() for e in bundle.entities
               if e.entity_type == "Method"}
    owners: dict[str, set[str]] = {}
    for r in bundle.relations:
        name = methods.get(r.target_entity_id)
        if name and r.relation_type == "PROPOSES" and r.source_entity_id == f"{r.paper_id}_PAPER":
            owners.setdefault(name, set()).add(r.paper_id)
    return {name: next(iter(pids)) for name, pids in owners.items() if len(pids) == 1}


def to_matcher_entities(bundle: CuratedBundle) -> list[Entity]:
    """供 EntityMatcher 使用的传输层实体（保留 aliases / canonical_name）。"""

    projected = is_projected_dataset(bundle.dataset_id)
    owners = _proposers(bundle) if projected else {}
    model = ProjectedEntity if projected else Entity
    return [
        model(
            **(dict(group_id=item.raw["global_id"],
                    proposer=owners.get(item.canonical_name.casefold())
                    if item.entity_type == "Method" else None) if projected else {}),
            entity_id=item.entity_id,
            entity_type=EntityType(item.entity_type),
            canonical_name=item.canonical_name,
            aliases=(list(dict.fromkeys([*item.aliases, item.raw["global_name"],
                                         *item.raw.get("global_aliases", []),
                                         *(["WebQSP"] if item.raw.get("variant") == "WebQSP" else [])]))
                     if projected else list(item.aliases)),
        )
        for item in bundle.entities
    ]


def to_transport_models(
    bundle: CuratedBundle,
) -> tuple[list[Entity], list[Relation]]:
    """转成现有 Entity/Relation 传输模型（完整证据进 metadata）。"""

    entities = to_matcher_entities(bundle)
    relations: list[Relation] = []
    for item in bundle.relations:
        relations.append(
            Relation(
                relation_id=item.relation_id,
                source_id=item.source_entity_id,
                target_id=item.target_entity_id,
                relation_type=RelationType(item.relation_type),
                evidence=item.evidence_text,
                paper_id=item.paper_id,
                section=item.section,
                page=item.page,
                metadata={
                    "review_key": item.review_key,
                    "shadow_path": item.shadow_path,
                    "confidence": item.confidence,
                    "target_resolved": item.target_resolved,
                    "human_decision": item.human_decision,
                    "reviewer": item.reviewer,
                    "reviewed_at": item.reviewed_at,
                    "evidence": item.evidence,
                    "evidence_json": stable_json_dumps(item.evidence),
                },
            )
        )
    return entities, relations


def entity_props(
    entity: CuratedEntityRecord,
    *,
    dataset_id: str,
    manifest_sha256: str,
    dataset_version: str,
) -> dict[str, Any]:
    return {
        "dataset_id": dataset_id,
        "dataset_version": dataset_version,
        "manifest_sha256": manifest_sha256,
        "entity_id": entity.entity_id,
        "entity_type": entity.entity_type,
        "canonical_name": entity.canonical_name,
        "original_canonical_name": entity.original_canonical_name,
        "aliases": list(entity.aliases),
        "description": entity.description,
        "paper_id": entity.paper_id,
        "name_resolved": entity.name_resolved,
        "name_resolution_review_keys_json": stable_json_dumps(
            entity.name_resolution_review_keys
        ),
        "external_json": stable_json_dumps(entity.external),
        "evidence_json": stable_json_dumps(entity.evidence),
    }


def relation_props(
    relation: CuratedRelationRecord,
    *,
    dataset_id: str,
    manifest_sha256: str,
    dataset_version: str,
) -> dict[str, Any]:
    return {
        "dataset_id": dataset_id,
        "dataset_version": dataset_version,
        "manifest_sha256": manifest_sha256,
        "relation_id": relation.relation_id,
        "relation_type": relation.relation_type,
        "source_id": relation.source_entity_id,
        "target_id": relation.target_entity_id,
        "paper_id": relation.paper_id,
        "review_key": relation.review_key,
        "shadow_path": relation.shadow_path,
        "confidence": relation.confidence,
        "target_resolved": relation.target_resolved,
        "human_decision": relation.human_decision,
        "reviewer": relation.reviewer,
        "reviewed_at": relation.reviewed_at,
        "evidence": relation.evidence_text,
        "section": relation.section,
        "page": relation.page,
        "evidence_json": stable_json_dumps(relation.evidence),
    }
