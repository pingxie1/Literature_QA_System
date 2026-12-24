"""保留重排顺序，只替换末尾未受保护的文本。"""
from pydantic import BaseModel, Field

from src.schemas.retrieval import SourceType


class DefinitionQuotaDecision(BaseModel):
    enabled: bool
    reason: str
    intent: str
    matched_roles: list[str] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)
    before_ids: list[str]
    after_ids: list[str]
    injected_chunk_ids: list[str] = Field(default_factory=list)
    kept_chunk_ids: list[str] = Field(default_factory=list)
    replaced_ids: list[str] = Field(default_factory=list)
    bypassed_rerank: bool = False


def apply_definition_slots(ranked, hits, *, intent, top_k, max_slots=2, enabled=True):
    """返回完整排序，以便后续图配额仍能访问截断线下候选。"""
    head = list(ranked[:top_k])
    before = [x.result_id for x in head]
    active = enabled and max_slots > 0 and intent.intent != "none"
    decision = DefinitionQuotaDecision(enabled=active, reason="no_hit" if active else
        (intent.reason if enabled and max_slots else "disabled"), intent=intent.intent,
        before_ids=before, after_ids=before)
    if not active:
        return list(ranked), decision
    unique = {}
    for hit in hits:
        if hit.chunk_id and hit.source_type == SourceType.DEFINITION:
            unique.setdefault(hit.chunk_id, hit)
    limit = len(intent.roles) if intent.intent == "component_identity" else 1
    selected = list(unique.values())[:min(top_k, max_slots, 2, limit)]
    protected = {h.chunk_id for h in selected}
    for hit in selected:
        existing = next((idx for idx, x in enumerate(head) if x.chunk_id == hit.chunk_id), None)
        if existing is not None:
            item = head[existing]
            meta = {**hit.metadata, **item.metadata}
            paths = item.metadata.get("retrieval_paths") or [item.source_type.value]
            # RRF 来源包含分数、名次等字典字段，不能使用哈希去重。
            merged = list(paths)
            for path in hit.metadata.get("retrieval_paths", ["definition"]):
                if path not in merged:
                    merged.append(path)
            meta["retrieval_paths"] = merged
            meta["bypass_rerank"] = False
            head[existing] = item.model_copy(update=dict(metadata=meta, content=hit.content, evidence=hit.content))
            decision.kept_chunk_ids.append(hit.chunk_id)
        else:
            if len(head) == top_k:
                pos = next((i for i in reversed(range(len(head))) if head[i].chunk_id
                            and head[i].chunk_id not in protected
                            and head[i].source_type in {SourceType.VECTOR, SourceType.BM25}), None)
                if pos is None:
                    decision.reason = "protected"
                    continue
                decision.replaced_ids.append(head.pop(pos).result_id)
            # 指标可能有多种评测口径，保留原来的第一条解释。
            offset = 1 if intent.intent == "metric_definition" else 0
            head.insert(offset + len(decision.injected_chunk_ids), hit)
            decision.injected_chunk_ids.append(hit.chunk_id)
        decision.matched_roles.append(hit.metadata.get("matched_role", ""))
        decision.matched_terms.append(hit.metadata.get("matched_term", ""))
    decision.bypassed_rerank = bool(decision.injected_chunk_ids)
    if decision.bypassed_rerank or decision.kept_chunk_ids:
        decision.reason = "injected" if decision.bypassed_rerank else "already_present"
    decision.after_ids = [x.result_id for x in head]
    tail = [x for x in ranked[top_k:] if x.chunk_id not in decision.injected_chunk_ids]
    return head + tail, decision