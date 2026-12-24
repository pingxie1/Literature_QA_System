"""按论文、术语和角色选取定义，每个槽位最多一个原文块。"""
from __future__ import annotations

import re
from collections import defaultdict

from src.retrieval.definition_intent import classify_definition_intent
from src.retrieval.entity_matcher import _name_in_text
from src.schemas.definition import DefinitionRole, TermDefinitionEntry
from src.schemas.retrieval import RetrievalResult, SourceType


def materialize(entry: TermDefinitionEntry, chunk, score: float) -> RetrievalResult:
    meta = dict(chunk.metadata, page=chunk.page, section=chunk.section, block_type=chunk.block_type.value,
                retrieval_path="definition", retrieval_paths=["definition"], definition_entry_id=entry.entry_id,
                matched_term=entry.term, matched_role=entry.role.value, definition_summary=entry.definition_summary,
                bypass_rerank=True)
    return RetrievalResult(result_id=f"def:{chunk.chunk_id}", source_type=SourceType.DEFINITION,
                           content=chunk.content, evidence=chunk.content, score=score,
                           paper_id=chunk.paper_id, chunk_id=chunk.chunk_id,
                           entity_ids=[entry.entity_id] if entry.entity_id else [], metadata=meta)


class DefinitionSearcher:
    def __init__(self, entries, chunks_by_id, *, include_metrics=True):
        self.chunks_by_id = chunks_by_id
        self.include_metrics = include_metrics
        self.by_paper = defaultdict(list)
        self.titles = {}
        self.by_id = {}
        for e in entries:
            c = chunks_by_id.get(e.chunk_id)
            if not c or c.paper_id != e.paper_id or c.metadata.get("chunk_uid") != e.chunk_uid:
                continue
            if not include_metrics and e.role == DefinitionRole.METRIC:
                continue
            self.by_paper[e.paper_id].append(e)
            self.by_id[e.entry_id] = e
            self.titles[e.paper_id] = c.metadata.get("paper_title", "").lower()

    def scope(self, query, paper_id=None):
        low = query.lower()
        scopes = set(re.findall(r"(?<![A-Z0-9])P\d{3}(?![A-Z0-9])", query.upper()))
        scopes.update(pid for pid, title in self.titles.items() if title and title in low)
        if paper_id:
            scopes.add(paper_id)
        if scopes:
            return list(scopes) if len(scopes) == 1 else []
        # 全局问法只接受具体专名；跨篇同名保留候选，按证据质量择优。
        return [pid for pid, rows in self.by_paper.items() if any(
            e.role != DefinitionRole.METRIC and _name_in_text(
                [n for n in (e.term, e.canonical_name, *e.aliases) if len(n) >= 3 and
                 n.lower() not in {"retriever", "generator", "encoder", "检索器", "生成器", "双编码器"}], low)
            for e in rows)]

    def candidates(self, query, paper_id=None, *, intent=None, min_score=1.0):
        intent = intent or classify_definition_intent(query, include_metrics=self.include_metrics)
        if intent.intent == "none":
            return []
        component = intent.intent == "component_identity"
        metric = intent.intent == "metric_definition"
        low = query.lower()
        candidates = []
        for pid in self.scope(query, paper_id):
            for e in self.by_paper.get(pid, []):
                if (e.role == DefinitionRole.METRIC) != metric:
                    continue
                names = [e.term, e.canonical_name, *e.aliases]
                if not metric:
                    names.extend(zh for en, zh in (("dense passage retrieval", "稠密段落检索"),
                                                   ("retrieval-augmented generation", "检索增强生成"))
                                 if en == e.canonical_name.lower())
                    if e.role in {DefinitionRole.ARCHITECTURE, DefinitionRole.RETRIEVER, DefinitionRole.GENERATOR}:
                        names.append(e.definition_target)
                if metric:
                    names.extend(zh for en, zh in (("accuracy", "准确率"), ("recall", "召回率"),
                                                   ("precision", "精确率")) if en in e.term.lower())
                length = max((len(n) for n in names if _name_in_text([n], low)), default=0)
                slot = e.role.value
                if component:
                    if slot == "component":
                        slot = next((r for r in intent.roles if r in e.definition_target.lower()), "")
                    if slot not in intent.roles:
                        continue
                elif not length:
                    continue
                else:
                    slot = "term"
                context = " ".join([*e.section_path, e.definition_summary, e.evidence_text]).lower()
                overlap = sum(_name_in_text([t], context) for t in intent.terms)
                score = (1.0 + min(length, 32) * .04 + min(overlap, 5) * .04
                         + .5 * (e.confidence == "high") + .6 * (e.verified_by != "none")
                         + .3 * (e.role in (DefinitionRole.RETRIEVER, DefinitionRole.GENERATOR)))
                if score >= min_score:
                    hit = materialize(e, self.chunks_by_id[e.chunk_id], score)
                    hit.metadata["definition_slot"] = slot
                    candidates.append(hit)
        return sorted(candidates, key=lambda h: (-h.score, h.chunk_id, h.result_id))

    @staticmethod
    def select(candidates, intent):
        slots = intent.roles if intent.intent == "component_identity" else ("term",)
        chosen = {}
        for hit in candidates:
            chosen.setdefault(hit.metadata["definition_slot"], hit)
        return [chosen[slot] for slot in slots if slot in chosen]

    def search(self, query, paper_id=None, *, intent=None, min_score=1.0):
        intent = intent or classify_definition_intent(query, include_metrics=self.include_metrics)
        return self.select(self.candidates(query, paper_id, intent=intent, min_score=min_score), intent)