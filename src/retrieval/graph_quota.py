"""图关系最低配额（实验策略，默认关闭）。

在 RRF、范围过滤、去重、文本重排之后，最终 top_k 截断与父块扩展之前执行。
不改变 RRF / 候选深度 / 文本排序；只在显式 graph_min_slots>0 且满足启用条件时补位。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from src.schemas.retrieval import RetrievalResult, SourceType


@dataclass
class GraphQuotaDecision:
    enabled: bool
    reason: str
    graph_min_slots: int
    target_graph_count: int
    before_ids: list[str] = field(default_factory=list)
    after_ids: list[str] = field(default_factory=list)
    replaced_text_ids: list[str] = field(default_factory=list)
    added_graph_ids: list[str] = field(default_factory=list)
    kept_graph_ids: list[str] = field(default_factory=list)
    available_unique_graph: int = 0
    elapsed_seconds: float | None = None


def _is_graph(item: RetrievalResult) -> bool:
    return item.source_type == SourceType.GRAPH or str(item.result_id).startswith("graph:")


def _relation_id(item: RetrievalResult) -> str | None:
    meta = item.metadata or {}
    rid = meta.get("relation_id")
    if rid:
        return str(rid)
    rid = str(item.result_id)
    if rid.startswith("graph:"):
        return rid.split(":", 1)[1]
    return None


def _unique_key(item: RetrievalResult) -> str:
    rel = _relation_id(item)
    if rel:
        return f"rel:{rel}"
    return f"id:{item.result_id}"


def apply_graph_min_slots(
    ranked: Sequence[RetrievalResult],
    *,
    top_k: int,
    graph_min_slots: int = 0,
    enable: bool = False,
    enable_reason: str = "",
) -> tuple[list[RetrievalResult], GraphQuotaDecision]:
    """按最低图配额生成最终 top_k 列表。"""

    items = list(ranked)
    before = [x.result_id for x in items[: max(int(top_k or 0), 0)]]
    slots = max(int(graph_min_slots or 0), 0)
    k = max(int(top_k or 0), 0)

    if k <= 0:
        return [], GraphQuotaDecision(
            enabled=False,
            reason="top_k_non_positive",
            graph_min_slots=slots,
            target_graph_count=0,
            before_ids=before,
            after_ids=[],
        )

    available_unique = len({_unique_key(x) for x in items if _is_graph(x)})
    if slots <= 0 or not enable:
        out = items[:k]
        return out, GraphQuotaDecision(
            enabled=False,
            reason=enable_reason
            or ("graph_min_slots_disabled" if slots <= 0 else "quota_not_enabled"),
            graph_min_slots=slots,
            target_graph_count=0,
            before_ids=before,
            after_ids=[x.result_id for x in out],
            available_unique_graph=available_unique,
        )

    seen_graph: set[str] = set()
    unique_graphs: list[RetrievalResult] = []
    for item in items:
        if not _is_graph(item):
            continue
        key = _unique_key(item)
        if key in seen_graph:
            continue
        seen_graph.add(key)
        unique_graphs.append(item)

    available = len(unique_graphs)
    target = min(slots, k, available)
    head = items[:k]

    head_graph_items: list[RetrievalResult] = []
    seen_head: set[str] = set()
    for g in head:
        if not _is_graph(g):
            continue
        key = _unique_key(g)
        if key in seen_head:
            continue
        seen_head.add(key)
        head_graph_items.append(g)

    if len(head_graph_items) >= target:
        out = list(head)
        return out, GraphQuotaDecision(
            enabled=True,
            reason=enable_reason or "already_satisfied",
            graph_min_slots=slots,
            target_graph_count=target,
            before_ids=before,
            after_ids=[x.result_id for x in out],
            kept_graph_ids=[x.result_id for x in head_graph_items],
            available_unique_graph=available,
        )

    need = target - len(head_graph_items)
    extras: list[RetrievalResult] = []
    for g in unique_graphs:
        key = _unique_key(g)
        if key in seen_head:
            continue
        extras.append(g)
        if len(extras) >= need:
            break

    head_texts = [x for x in head if not _is_graph(x) and not x.metadata.get("definition_entry_id")]
    n_replace = min(len(head_texts), len(extras))
    replaced = head_texts[len(head_texts) - n_replace :] if n_replace else []
    added = extras[:n_replace]
    replaced_ids = {x.result_id for x in replaced}
    selected_graph_keys = {_unique_key(x) for x in head_graph_items + added}

    out: list[RetrievalResult] = []
    used_keys: set[str] = set()
    for item in head:
        if _is_graph(item):
            key = _unique_key(item)
            if key in selected_graph_keys and key not in used_keys:
                out.append(item)
                used_keys.add(key)
            continue
        if item.result_id in replaced_ids:
            continue
        out.append(item)

    for g in added:
        key = _unique_key(g)
        if key in used_keys:
            continue
        if len(out) >= k:
            break
        out.append(g)
        used_keys.add(key)

    if len(out) > k:
        out = out[:k]

    return out, GraphQuotaDecision(
        enabled=True,
        reason=enable_reason or "quota_applied",
        graph_min_slots=slots,
        target_graph_count=target,
        before_ids=before,
        after_ids=[x.result_id for x in out],
        replaced_text_ids=[x.result_id for x in replaced],
        added_graph_ids=[x.result_id for x in added],
        kept_graph_ids=[x.result_id for x in head_graph_items],
        available_unique_graph=available,
    )


def should_enable_graph_quota(
    *,
    graph_min_slots: int,
    citation_intent_outbound: bool,
    explicit_paper_id: str | None,
    unique_source_paper_resolved: bool,
    kg_ready: bool,
    has_legal_outbound_graph_candidates: bool,
) -> tuple[bool, str]:
    """Q3 启用门禁：全部满足才启用。"""

    slots = int(graph_min_slots or 0)
    if slots <= 0:
        return False, "graph_min_slots_disabled"
    if not citation_intent_outbound:
        return False, "no_outbound_citation_intent"
    if not explicit_paper_id:
        return False, "no_explicit_paper_id"
    if not unique_source_paper_resolved:
        return False, "source_paper_not_uniquely_resolved"
    if not kg_ready:
        return False, "kg_not_ready"
    if not has_legal_outbound_graph_candidates:
        return False, "no_legal_outbound_graph_candidates"
    return True, "quota_gates_passed"


def snapshot_ranked(ranked: Sequence[RetrievalResult]) -> list[dict[str, Any]]:
    """保存截断前的完整有序候选快照，供纯排序/配额参数离线复算复用。

    仅保留身份与排序所需字段（不保存长正文），顺序与 ``ranked`` 一致。
    """

    out: list[dict[str, Any]] = []
    for rank, item in enumerate(ranked, start=1):
        meta = dict(getattr(item, "metadata", None) or {})
        source = getattr(item, "source_type", None)
        source_value = str(getattr(source, "value", source))
        is_graph = source_value == "graph" or str(item.result_id).startswith("graph:")
        entry: dict[str, Any] = {
            "rank": rank,
            "result_id": str(item.result_id),
            "chunk_id": getattr(item, "chunk_id", None),
            "paper_id": getattr(item, "paper_id", None),
            "source_type": source_value,
            "score": float(getattr(item, "score", 0.0) or 0.0),
            "is_graph": is_graph,
            **({"rerank_score": meta["rerank_score"]} if "rerank_score" in meta else {}),
            **({"definition_entry_id": meta["definition_entry_id"]} if meta.get("definition_entry_id") else {}),
        }
        if is_graph:
            entry.update(
                {
                    "relation_id": meta.get("relation_id") or _relation_id(item),
                    "relation_type": meta.get("relation_type"),
                    "source_id": meta.get("source_id"),
                    "target_id": meta.get("target_id"),
                    "source_name": meta.get("source_name"),
                    "target_name": meta.get("target_name"),
                    "section": meta.get("section"),
                    "page": meta.get("page"),
                    "review_key": meta.get("review_key"),
                }
            )
        out.append(entry)
    return out


def restore_ranked_from_snapshot(
    snapshot: Sequence[dict[str, Any]],
) -> list[RetrievalResult]:
    """从快照重建最小 ``RetrievalResult``（仅身份/图关系字段），供正式配额函数复算。"""

    restored: list[RetrievalResult] = []
    for entry in snapshot:
        if not isinstance(entry, dict) or not entry.get("result_id"):
            continue
        rid = str(entry["result_id"])
        src_raw = str(entry.get("source_type") or "")
        is_graph = bool(entry.get("is_graph")) or src_raw == "graph" or rid.startswith("graph:")
        try:
            source_type = SourceType(src_raw) if src_raw in {"vector", "bm25", "graph", "definition"} else (
                SourceType.GRAPH if is_graph else SourceType.VECTOR
            )
        except ValueError:
            source_type = SourceType.GRAPH if is_graph else SourceType.VECTOR
        meta: dict[str, Any] = {"retrieval_path": "graph" if is_graph else "text"}
        if source_type == SourceType.DEFINITION:
            meta["retrieval_path"] = "definition"
        if entry.get("definition_entry_id"):
            meta["definition_entry_id"] = entry["definition_entry_id"]
        if is_graph:
            for key in (
                "relation_id",
                "relation_type",
                "source_id",
                "target_id",
                "source_name",
                "target_name",
                "section",
                "page",
                "review_key",
            ):
                if entry.get(key) is not None:
                    meta[key] = entry.get(key)
            content = (
                f"{meta.get('source_name') or meta.get('source_id') or ''} "
                f"-[{meta.get('relation_type') or 'CITES'}]-> "
                f"{meta.get('target_name') or meta.get('target_id') or rid}"
            ).strip()
        else:
            content = rid
        restored.append(
            RetrievalResult(
                result_id=rid,
                source_type=source_type,
                content=content or rid,
                score=float(entry.get("score") or 0.0),
                paper_id=str(entry.get("paper_id") or "graph"),
                chunk_id=entry.get("chunk_id"),
                evidence=None,
                metadata=meta,
            )
        )
    return restored


def recompute_quota_from_snapshot(
    snapshot: Sequence[dict[str, Any]],
    *,
    top_k: int,
    graph_min_slots: int,
    enable: bool,
    enable_reason: str = "",
) -> dict[str, Any]:
    """纯配额离线复算：复用正式 ``apply_graph_min_slots``，不重跑向量/BM25/重排。"""

    ranked = restore_ranked_from_snapshot(snapshot)
    out, decision = apply_graph_min_slots(
        ranked,
        top_k=top_k,
        graph_min_slots=graph_min_slots,
        enable=enable,
        enable_reason=enable_reason,
    )
    return {
        "enabled": decision.enabled,
        "reason": decision.reason,
        "graph_min_slots": decision.graph_min_slots,
        "target_graph_count": decision.target_graph_count,
        "before_ids": list(decision.before_ids),
        "after_ids": list(decision.after_ids),
        "replaced_text_ids": list(decision.replaced_text_ids),
        "added_graph_ids": list(decision.added_graph_ids),
        "kept_graph_ids": list(decision.kept_graph_ids),
        "available_unique_graph": decision.available_unique_graph,
    }
