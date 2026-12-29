"""把检索、融合、生成和引用校验串成一次问答。

运行时使用已落位的正式复核语料（data/metadata/papers + data/raw）。
生成器默认取配置中的在线模型（GLM-5.3-Flash），也可注入替身用于测试。
"""

from __future__ import annotations

from pathlib import Path
from types import MappingProxyType
from dataclasses import dataclass

import time
from collections.abc import Callable, Mapping

from src.chunking.builder import build_chunks_with_parents
from src.chunking.store import active_version, load_artifacts, page_sources
from src.config.settings import Settings, load_config, validate_thinking
from src.corpus.loader import load_corpus
from src.embedding.api_model import FallbackEmbedding
from src.embedding.factory import build_embedder
from src.embedding.vector_store import InMemoryVectorStore, build_index_manifest, index_exists
from src.exceptions import CorpusNotReadyError, DependencyError, GraphQueryError
from src.fusion.deduplicator import deduplicate_results
from src.fusion.rank_fusion import rrf_fusion
from src.generation.answer_parser import is_json_payload, parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.llm_cache import LLMResponseCache, cache_key, prompt_digest
from src.generation.llm_channel import LLMCallResult, LLMChannel, LLMStatus, scrub
from src.generation.llm_client import BaseLLM, OpenAICompatibleLLM
from src.generation.prompt_builder import (
    PROMPT_VERSION,
    PROMPT_VERSION_STRUCTURED_GRAPH,
    build_prompt,
)
from src.knowledge_graph.curated_import import (
    CuratedBundle,
    DEFAULT_DATASET_ID,
    EXPECTED_ENTITY_COUNT,
    EXPECTED_RELATION_COUNT,
    is_projected_dataset,
    load_curated_bundle,
    supports_defined_as,
    to_matcher_entities,
)
from src.knowledge_graph.graph_builder import build_graph
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.status import KGCapability, kg_capability
from src.logging_utils import get_logger
from src.paths import PAPERS_META_DIR, VECTOR_DB_DIR, vector_index_path
from src.retrieval.definition_intent import DefinitionIntentResult, classify_definition_intent
from src.retrieval.definition_quota import apply_definition_slots
from src.retrieval.definition_search import DefinitionSearcher
from src.retrieval.bm25_search import BM25Searcher, bm25_search
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.entity_matcher import EntityMatcher, match_entities
from src.retrieval.entity_strategy import classify_citation_intent, resolve_entities
from src.retrieval.graph_quota import (
    apply_graph_min_slots,
    should_enable_graph_quota,
    snapshot_ranked,
)
from src.retrieval.graph_search import graph_search
from src.retrieval.index_text import filter_indexable, render_index_text
from src.retrieval.parent import expand_to_parents, parent_index
from src.retrieval.reranker import BaseReranker, FallbackReranker, build_reranker, rerank_results
from src.retrieval.vector_search import VectorSearcher, vector_search
from src.schemas.answer import AnswerResult, AnswerStatus
from src.schemas.chunk import Chunk
from src.schemas.entity import Entity, EntityType
from src.schemas.relation import Relation
from src.schemas.retrieval import Matched, SourceType
from src.schemas.runtime import RuntimeStatus

logger = get_logger("pipeline")

MODES = ("vector", "hybrid", "hybrid_kg")

#: K1-J 实验性回答入口的固定策略映射。默认调用路径不经过此表。
STRATEGY_PLANS = {
    "A": {
        "mode": "hybrid",
        "entity_strategy": "S0",
        "require_citation_intent": False,
        "graph_min_slots": 0,
    },
    "B": {
        "mode": "hybrid_kg",
        "entity_strategy": "S0",
        "require_citation_intent": False,
        "graph_min_slots": 0,
    },
    "S": {
        "mode": "hybrid_kg",
        "entity_strategy": "S",
        "require_citation_intent": True,
        "graph_min_slots": 0,
    },
    "S3": {
        "mode": "hybrid_kg",
        "entity_strategy": "S3",
        "require_citation_intent": True,
        "graph_min_slots": 3,
    },
}
PROMPT_STYLE_VERSIONS = {
    "legacy": PROMPT_VERSION,
    "structured_graph": PROMPT_VERSION_STRUCTURED_GRAPH,
}


def resolve_strategy_plan(strategy: str) -> dict:
    key = str(strategy).strip().upper()
    if key not in STRATEGY_PLANS:
        raise ValueError(f"不支持的实验策略: {strategy}（可选 A/B/S/S3）")
    return {"strategy": key, **STRATEGY_PLANS[key]}


def resolve_prompt_style(prompt_style: str) -> tuple[str, str, bool]:
    key = str(prompt_style).strip()
    if key not in PROMPT_STYLE_VERSIONS:
        raise ValueError(
            f"不支持的提示词样式: {prompt_style}（可选 legacy/structured_graph）"
        )
    return key, PROMPT_STYLE_VERSIONS[key], key == "structured_graph"

_KG_NOTE = {
    KGCapability.EMPTY: "图谱已装载 0 条关系（KG_EMPTY），本次使用文本检索。",
    KGCapability.UNAVAILABLE: "图谱不可用（KG_UNAVAILABLE），本次使用文本检索。",
    KGCapability.PARTIAL: "图谱仅部分装载（KG_PARTIAL），本次使用文本检索。",
}


class QAPipeline:
    """可注入检索器、LLM 通道与缓存的问答流程。"""

    def __init__(
        self,
        settings: Settings,
        vector_searcher: VectorSearcher,
        bm25_searcher: BM25Searcher,
        entity_matcher: EntityMatcher,
        graph_client: Neo4jClient,
        llm: BaseLLM,
        *,
        definition_searcher: DefinitionSearcher | None = None,
        chunks_by_id: Mapping[str, Chunk] | None = None,
        parents: Mapping[str, Chunk] | None = None,
        llm_channel: LLMChannel | None = None,
        cache: LLMResponseCache | None = None,
        notice: str | None = None,
        reranker: BaseReranker | None = None,
    ) -> None:
        self.settings = settings
        self.definition_searcher = definition_searcher
        self.chunks_by_id = chunks_by_id or (definition_searcher.chunks_by_id if definition_searcher else {})
        self.last_definition_decision = None
        self.vector_searcher = vector_searcher
        self.bm25_searcher = bm25_searcher
        self.entity_matcher = entity_matcher
        self.graph_client = graph_client
        self.llm = llm
        #: ``chunk_id -> 父块``。为空时所有命中 ``parent=None``，行为回到旧版。
        self.parents = parents if parents is not None else {}
        self.llm_channel = llm_channel or LLMChannel(
            llm,
            model_name=settings.llm.model_name,
            thinking=settings.llm.thinking,
            reasoning_effort=settings.llm.reasoning_effort,
            temperature=settings.llm.temperature,
            max_tokens=settings.llm.max_tokens,
            max_retries=settings.llm.max_retries,
            base_delay=settings.llm.retry_base_delay,
            max_delay=settings.llm.retry_max_delay,
            truncation_max_tokens=settings.llm.truncation_retry_max_tokens,
        )
        # 注意用 is None 判断：LLMResponseCache 定义了 __len__，空缓存是 falsy，
        # 写成 ``cache or default`` 会把注入的临时缓存悄悄换成默认文件缓存。
        self.cache = cache if cache is not None else LLMResponseCache(
            settings.cache.llm_responses_path,
            enabled=settings.cache.llm_responses_enabled,
            max_entries=settings.cache.llm_responses_max_entries,
        )
        #: 图谱能力按实际装载量判定，不按请求模式判定
        self.kg_capability = self._probe_kg()
        self._kg_reconnect_attempted = False
        self._kg_retry_after = 0.0
        self.notice = notice
        if settings.retrieval.rerank.enabled and reranker is None:
            raise DependencyError(
                "retrieval.rerank.enabled=true 但未注入 reranker，拒绝假装重排。"
            )
        self.reranker = reranker
        self.last_retrieve_timings: dict[str, float] = {}
        #: 最近一次 hybrid_kg 因图谱不可用而降级的原因；未降级时为 None
        self.last_graph_degradation: str | None = None
        self.last_rerank_degradation: str | None = None
        self.last_embedding_degradation: str | None = None
        self.last_entity_resolve = None
        self.last_quota_decision = None
        self.last_graph_hops_config = None
        self.last_graph_hops_effective = None
        self.last_retrieval_stages = None
        self.last_candidate_depth = None
        self.last_graph_use_k = None
        self.last_graph_query_attempted = False
        #: 最近一次回答的完整实验追溯（默认路径也会写入；不改变 AnswerResult 结构）
        self.last_answer_trace: dict | None = None

    def answer_question(
        self,
        question: str,
        mode: str = "hybrid",
        top_k: int = 5,
        paper_id: str | None = None,
        *,
        strategy: str | None = None,
        prompt_style: str = "legacy",
        graph_candidate_k: int | None = None,
        graph_hops: int | None = None,
        record_stages: bool = False,
        rerank: bool | None = None,
        bypass_cache: bool = False,
        on_retrieved: Callable[[list[Matched], dict], None] | None = None,
    ) -> AnswerResult:
        """按模式检索、融合，再生成带引用校验的答案。

        默认调用与历史行为完全一致。实验性调用可通过 ``strategy`` 选择
        ``A/B/S/S3``（覆盖 mode/实体策略/意图门禁/最低图配额），并通过
        ``prompt_style`` 独立选择 ``legacy`` 或 ``structured_graph``。
        ``bypass_cache=True`` 跳过读取，成功且引用有效后刷新缓存。
        最近一次完整追溯保存在 ``self.last_answer_trace``。
        """

        strategy_plan = None
        strategy_name: str | None = None
        if strategy is not None:
            strategy_plan = resolve_strategy_plan(strategy)
            strategy_name = strategy_plan["strategy"]
            mode = strategy_plan["mode"]
        prompt_style_key, prompt_version, structured_prompt = resolve_prompt_style(prompt_style)
        if mode not in MODES:
            raise ValueError(f"不支持的检索模式: {mode}")
        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        paper_id = paper_id.strip() if paper_id is not None else None
        paper_id = paper_id or None
        retrieval_kwargs = {
            "entity_strategy": (
                strategy_plan["entity_strategy"] if strategy_plan else "S0"
            ),
            "require_citation_intent": (
                bool(strategy_plan["require_citation_intent"])
                if strategy_plan
                else False
            ),
            "graph_min_slots": (
                int(strategy_plan["graph_min_slots"]) if strategy_plan else 0
            ),
            "graph_candidate_k": graph_candidate_k,
            "graph_hops": graph_hops,
            "record_stages": bool(record_stages),
        }
        self.last_answer_trace = None
        started = time.perf_counter()
        logger.info(
            "answer mode=%s top_k=%s paper_id=%s strategy=%s prompt_style=%s question_chars=%s",
            mode,
            top_k,
            paper_id or "-",
            strategy_name or "-",
            prompt_style_key,
            len(question),
        )
        try:
            return self._answer(
                question,
                mode,
                top_k,
                paper_id,
                rerank=rerank,
                strategy=strategy_name,
                prompt_style=prompt_style_key,
                prompt_version=prompt_version,
                structured_prompt=structured_prompt,
                bypass_cache=bypass_cache,
                on_retrieved=on_retrieved,
                retrieval_kwargs=retrieval_kwargs,
                started=started,
            )
        except Exception as exc:  # noqa: BLE001 — 对外返回可展示的失败，不抛出栈
            logger.error("问答流程失败：%s", type(exc).__name__)
            # 兜底异常同样要脱敏：它可能来自第三方库，消息里带什么都不确定
            reason = scrub(str(exc)) or type(exc).__name__
            trace = self._base_answer_trace(
                question=question,
                mode=mode,
                top_k=top_k,
                paper_id=paper_id,
                strategy=strategy_name,
                prompt_style=prompt_style_key,
                prompt_version=prompt_version,
                retrieval_kwargs=retrieval_kwargs,
                started=started,
                rerank=rerank,
            )
            trace.update({"status": AnswerStatus.ERROR, "failure_reason": reason})
            self.last_answer_trace = trace
            return AnswerResult(
                question=question,
                answer="问答流程没有完成。",
                status=AnswerStatus.ERROR,
                mode=mode,
                notice=reason,
                runtime=RuntimeStatus(
                    requested_mode=mode,
                    channels=self._channels(mode),
                    kg_capability=self.kg_capability.value,
                    degraded=True,
                    failure_reason=reason,
                ),
            )

    def _base_answer_trace(
        self,
        *,
        question: str,
        mode: str,
        top_k: int,
        paper_id: str | None,
        strategy: str | None,
        prompt_style: str,
        prompt_version: str,
        retrieval_kwargs: dict,
        started: float,
        rerank: bool | None = None,
    ) -> dict:
        resolved = self.last_entity_resolve
        quota = self.last_quota_decision
        rerank_enabled = (
            bool(self.settings.retrieval.rerank.enabled)
            if rerank is None
            else bool(rerank)
        )
        return {
            "question": question,
            "strategy": strategy,
            "prompt_style": prompt_style,
            "prompt_version": prompt_version,
            "mode": mode,
            "retrieval_params": {
                "scope": "paper" if paper_id else "global",
                "paper_id": paper_id,
                "top_k": int(top_k),
                "rerank": rerank_enabled,
                "entity_strategy": retrieval_kwargs.get("entity_strategy"),
                "require_citation_intent": bool(
                    retrieval_kwargs.get("require_citation_intent")
                ),
                "graph_min_slots": int(retrieval_kwargs.get("graph_min_slots") or 0),
                "graph_candidate_k": retrieval_kwargs.get("graph_candidate_k"),
                "graph_hops": retrieval_kwargs.get("graph_hops"),
                "record_stages": bool(retrieval_kwargs.get("record_stages")),
            },
            "candidate_depth": (
                dict(self.last_candidate_depth) if self.last_candidate_depth else None
            ),
            "entity_resolve": (
                {
                    "strategy": getattr(resolved, "strategy", None),
                    "reason": getattr(resolved, "reason", None),
                    "citation_intent_class": getattr(
                        resolved, "citation_intent_class", None
                    ),
                    "paper_scope_used": getattr(resolved, "paper_scope_used", None),
                    "entity_ids": [
                        getattr(entity, "entity_id", str(entity))
                        for entity in (getattr(resolved, "entities", None) or [])
                    ],
                }
                if resolved is not None
                else None
            ),
            "quota_decision": (
                quota.model_dump(mode="json") if hasattr(quota, "model_dump") else None
            ),
            "definition_decision": (self.last_definition_decision.model_dump(mode="json")
                                    if self.last_definition_decision else None),
            "graph_degradation": self.last_graph_degradation,
            "rerank_degradation": self.last_rerank_degradation,
            "embedding_degradation": self.last_embedding_degradation,
            "retrieve_timings": dict(self.last_retrieve_timings or {}),
            "elapsed_seconds": round(time.perf_counter() - started, 4),
        }

    def _answer(
        self,
        question: str,
        mode: str,
        top_k: int,
        paper_id: str | None = None,
        *,
        rerank: bool | None = None,
        strategy: str | None = None,
        prompt_style: str = "legacy",
        prompt_version: str = PROMPT_VERSION,
        structured_prompt: bool = False,
        bypass_cache: bool = False,
        on_retrieved: Callable[[list[Matched], dict], None] | None = None,
        retrieval_kwargs: dict | None = None,
        started: float | None = None,
    ) -> AnswerResult:
        """一次问答的固定顺序：检索 → 提示词 → 通道（或缓存）→ 解析 → 引用校验。"""

        started = time.perf_counter() if started is None else started
        retrieval_kwargs = dict(retrieval_kwargs or {})
        kwargs = {
            "entity_strategy": retrieval_kwargs.get("entity_strategy", "S0"),
            "require_citation_intent": bool(
                retrieval_kwargs.get("require_citation_intent", False)
            ),
            "graph_candidate_k": retrieval_kwargs.get("graph_candidate_k"),
            "graph_min_slots": int(retrieval_kwargs.get("graph_min_slots") or 0),
            "graph_hops": retrieval_kwargs.get("graph_hops"),
            "record_stages": bool(retrieval_kwargs.get("record_stages", False)),
        }
        evidence = self.retrieve(
            question,
            mode,
            top_k,
            paper_id,
            rerank=rerank,
            **kwargs,
        )
        if on_retrieved is not None:
            # 回调不能改写后续生成和校验所用的证据。
            on_retrieved([hit.model_copy(deep=True) for hit in evidence], dict(self.last_retrieve_timings))
        trace = self._base_answer_trace(
            question=question,
            mode=mode,
            top_k=top_k,
            paper_id=paper_id,
            strategy=strategy,
            prompt_style=prompt_style,
            prompt_version=prompt_version,
            retrieval_kwargs=retrieval_kwargs,
            started=started,
            rerank=rerank,
        )
        graph_relations = []
        for item in evidence:
            if item.child.source_type is not SourceType.GRAPH:
                continue
            meta = dict(item.child.metadata or {})
            graph_relations.append(
                {
                    "result_id": item.result_id,
                    "relation_id": meta.get("relation_id"),
                    "relation_type": meta.get("relation_type"),
                    "source_id": meta.get("source_id"),
                    "target_id": meta.get("target_id"),
                    "source_name": meta.get("source_name"),
                    "target_name": meta.get("target_name"),
                    "evidence": item.child.evidence,
                    "paper_id": item.paper_id,
                    "section": meta.get("section"),
                    "page": meta.get("page"),
                }
            )
        trace.update(
            {
                "result_ids": [item.result_id for item in evidence],
                "graph_relations": graph_relations,
                "graph_results": len(graph_relations),
                "evidence_count": len(evidence),
                "effective_evidence": [
                    item.child.model_dump(mode="json") for item in evidence
                ],
            }
        )
        messages = build_prompt(
            question,
            evidence,
            parent_max_chars=self.settings.retrieval.parent_context.parent_max_chars,
            structured_graph_evidence=structured_prompt,
        )
        trace["prompt_digest"] = prompt_digest(messages)
        trace["prompt_chars"] = sum(
            len(str(message.get("content") or "")) for message in messages
        )
        configured_max_tokens = self.llm_channel.max_tokens
        cache_tokens = [configured_max_tokens]
        retry_tokens = self.llm_channel.truncation_max_tokens
        if retry_tokens != configured_max_tokens:
            cache_tokens.append(retry_tokens)
        cache_extra = (
            {"strategy": strategy, "prompt_style": prompt_style}
            if strategy is not None
            else {}
        )
        trace["bypass_cache"] = bypass_cache
        trace["thinking"] = self.llm_channel.thinking
        trace["reasoning_effort"] = self.llm_channel.reasoning_effort
        keys = {
            tokens: self._cache_key(messages, max_tokens=tokens, prompt_version=prompt_version, **cache_extra)
            for tokens in cache_tokens
        }
        cached = None
        if not bypass_cache:
            for cache_hit_tokens, key in keys.items():
                cached = self.cache.get(key)
                if cached is not None:
                    break
        if cached is not None:
            raw = cached
            call = LLMCallResult(
                status=LLMStatus.OK,
                text=cached,
                model_name=self.settings.llm.model_name,
                attempts=0,
                max_tokens=cache_hit_tokens,
            )
            cache_hit = True
        else:
            call = self.llm_channel.complete(messages)
            cache_hit = False
            if not call.ok:
                answer = self._failed(question, mode, evidence, call)
                trace.update(
                    {
                        "status": answer.status,
                        "llm_status": call.status.value,
                        "llm_attempts": call.attempts,
                        "llm_latency_ms": call.latency_ms,
                        "cache_hit": False,
                        "llm_called": True,
                        "model_name": (
                            call.model_name
                            or self.llm_channel.model_name
                            or self.settings.llm.model_name
                        ),
                        "temperature": self.llm_channel.temperature,
                        "max_tokens_configured": configured_max_tokens,
                        "max_tokens_effective": call.max_tokens,
                        "failure_reason": answer.runtime.failure_reason if answer.runtime else call.detail,
                        "elapsed_seconds": round(time.perf_counter() - started, 4),
                    }
                )
                self.last_answer_trace = trace
                return answer
            raw = call.text or ""
        draft = parse_answer(raw, question=question, mode=mode)
        # 引用校验每次都跑：缓存只省模型调用，不省证据检查
        checked = validate_citations(draft, evidence)
        answer = AnswerResult.model_validate(checked.details["answer"])
        if (
            call.ok and not cache_hit and is_json_payload(raw)
            and draft.status == AnswerStatus.ANSWERED
            and answer.status == AnswerStatus.ANSWERED and answer.evidence_ids
        ):
            used_max_tokens = call.max_tokens or configured_max_tokens
            self.cache.put(
                keys[used_max_tokens],
                raw,
                # 强制重跑若在更高额度下才成功，旧的低额度响应也应失效。
                superseded_keys=tuple(keys.values()) if bypass_cache else (),
                model_name=(
                    self.llm_channel.model_name or self.settings.llm.model_name
                ),
                prompt_version=prompt_version,
                temperature=self.llm_channel.temperature,
                max_tokens=used_max_tokens,
                prompt_sha256=prompt_digest(messages),
            )
        answer.notice = self._notice(mode, checked.warnings)
        answer.runtime = self._runtime(mode, evidence, call, cache_hit=cache_hit)
        trace.update(
            {
                "status": answer.status,
                "draft_status": draft.status,
                "draft_evidence_count": len(draft.evidence_ids),
                "answer": answer.answer,
                "evidence_ids": list(answer.evidence_ids),
                "citations": list(answer.citations),
                "validation": {
                    "ok": checked.ok,
                    "dropped_sentences": checked.details.get("dropped_sentences", 0),
                    "errors": list(checked.errors),
                    "warnings": list(checked.warnings),
                },
                "cache_hit": bool(cache_hit),
                "llm_called": not cache_hit,
                "llm_status": call.status.value,
                "llm_attempts": call.attempts,
                "llm_latency_ms": call.latency_ms,
                "model_name": (
                    call.model_name
                    or self.llm_channel.model_name
                    or self.settings.llm.model_name
                ),
                "temperature": self.llm_channel.temperature,
                "max_tokens_configured": configured_max_tokens,
                "max_tokens_effective": call.max_tokens,
                "truncation_retry_max_tokens": retry_tokens,
                "failure_reason": answer.runtime.failure_reason if answer.runtime else None,
                "elapsed_seconds": round(time.perf_counter() - started, 4),
            }
        )
        self.last_answer_trace = trace
        return answer

    def answer_question_experimental(
        self,
        question: str,
        *,
        strategy: str,
        top_k: int = 5,
        paper_id: str | None = None,
        prompt_style: str = "legacy",
        graph_candidate_k: int | None = None,
        graph_hops: int | None = None,
        record_stages: bool = False,
        rerank: bool | None = None,
    ) -> dict:
        """K1-J 实验入口：固定策略检索 + 独立提示词样式，返回完整答案与追溯。"""

        answer = self.answer_question(
            question,
            mode="hybrid",
            top_k=top_k,
            paper_id=paper_id,
            strategy=strategy,
            prompt_style=prompt_style,
            graph_candidate_k=graph_candidate_k,
            graph_hops=graph_hops,
            record_stages=record_stages,
            rerank=rerank,
        )
        return {
            "answer": answer.model_dump(mode="json"),
            "trace": self.last_answer_trace,
        }


    def close(self) -> None:
        """释放图谱连接等运行时资源。"""

        client = getattr(self, "graph_client", None)
        if client is not None and hasattr(client, "close"):
            client.close()

    def retrieve(
        self,
        question: str,
        mode: str,
        top_k: int = 5,
        paper_id: str | None = None,
        rerank: bool | None = None,
        *,
        entity_strategy: str = "S0",
        require_citation_intent: bool = False,
        graph_candidate_k: int | None = None,
        graph_min_slots: int = 0,
        graph_hops: int | None = None,
        record_stages: bool = False,
        definition_channel: bool | None = None,
        definition_max_slots: int | None = None,
    ) -> list[Matched]:
        # G3.2_ENTITY_STRATEGY_HOOKS：默认 S0，行为与优化前一致。
        """公开检索接口：返回 ``list[Matched]``（子块 + 父块上下文）。

        ``mode`` 支持 ``bm25``、``vector``、``hybrid``、``hybrid_kg``。
        ``rerank=None`` 时沿用配置 ``retrieval.rerank.enabled``；显式布尔值可覆盖本次调用。
        最近一次调用的分项耗时记录在 ``self.last_retrieve_timings``。
        """

        if mode not in {"bm25", "vector", "hybrid", "hybrid_kg"}:
            raise ValueError(f"不支持的检索模式: {mode}")
        # H5.1: reset per-call entity resolve so hybrid does not inherit prior hybrid_kg state
        self._kg_reconnect_attempted = False
        self.last_entity_resolve = None
        self.last_quota_decision = None
        self.last_definition_decision = None
        self.last_graph_degradation = None
        self.last_rerank_degradation = None
        self.last_embedding_degradation = None
        self.last_retrieval_stages = None
        self.last_candidate_depth = None
        self.last_graph_use_k = None
        self.last_graph_query_attempted = False
        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        paper_id = paper_id.strip() if paper_id is not None else None
        paper_id = paper_id or None

        cfg = self.settings.retrieval.definition_channel
        use_def = mode in {"hybrid", "hybrid_kg"} and (
            cfg.enabled if definition_channel is None else definition_channel)
        slots = cfg.max_slots if definition_max_slots is None else definition_max_slots
        if use_def and self.definition_searcher is None:
            self.definition_searcher = _load_definitions(self.settings, self.chunks_by_id)
        intent = (classify_definition_intent(question, include_metrics=cfg.include_metrics)
                  if use_def else DefinitionIntentResult("none", reason="disabled"))
        via_graph = (use_def and slots > 0 and mode == "hybrid_kg" and cfg.use_kg_defined_as
                     and intent.intent in {"component_identity", "term_definition"}
                     and supports_defined_as(getattr(self.graph_client, "dataset_id", None)))
        rerank_cfg = self.settings.retrieval.rerank
        rerank_enabled = rerank_cfg.enabled if rerank is None else bool(rerank)
        if rerank_enabled and self.reranker is None:
            raise DependencyError("请求重排但未注入 reranker，拒绝假装重排。")
        fetch_k = max(top_k, rerank_cfg.candidate_k) if rerank_enabled else top_k
        # 仅扩展检索/重排查询；用户原题与 LLM prompt 仍用 question。
        search_query = expand_query_for_retrieval(question)
        timings: dict[str, float] = {
            "embed": 0.0,
            "vector_search": 0.0,
            "bm25": 0.0,
            "graph": 0.0,
            "fuse": 0.0,
            "rerank": 0.0,
            "quota": 0.0,
            "parent_expand": 0.0,
            "total": 0.0,
        }
        started = time.perf_counter()
        lists = []
        vector_results = []
        bm25_results = []
        graph_results = []
        if mode == "bm25":
            t0 = time.perf_counter()
            bm25_results = bm25_search(
                search_query,
                fetch_k,
                searcher=self.bm25_searcher,
                paper_id=paper_id,
            )
            lists.append(bm25_results)
            timings["bm25"] = time.perf_counter() - t0
        else:
            t0 = time.perf_counter()
            vector_results = vector_search(
                search_query,
                fetch_k,
                searcher=self.vector_searcher,
                paper_id=paper_id,
            )
            embedder = getattr(self.vector_searcher, "embedder", None)
            if isinstance(embedder, FallbackEmbedding):
                self.last_embedding_degradation = embedder.last_fallback_reason
            vector_elapsed = time.perf_counter() - t0
            vector_timings = getattr(self.vector_searcher, "last_timings", {}) or {}
            timings["embed"] = float(vector_timings.get("embed", 0.0))
            timings["vector_search"] = max(0.0, vector_elapsed - timings["embed"])
            lists.append(vector_results)
            if mode in {"hybrid", "hybrid_kg"}:
                t0 = time.perf_counter()
                bm25_results = bm25_search(
                    search_query,
                    fetch_k,
                    searcher=self.bm25_searcher,
                    paper_id=paper_id,
                )
                lists.append(bm25_results)
                timings["bm25"] = time.perf_counter() - t0
            if mode == "hybrid_kg" and not via_graph:
                t0 = time.perf_counter()
                graph_results = self._graph_channel(
                    question if is_projected_dataset(getattr(self.graph_client, "dataset_id", None)) else search_query,
                    top_k,
                    entity_strategy=entity_strategy,
                    require_citation_intent=require_citation_intent,
                    graph_candidate_k=graph_candidate_k,
                    paper_id_for_entities=paper_id,
                    graph_hops=graph_hops,
                )
                lists.append(graph_results)
                timings["graph"] = time.perf_counter() - t0
        t0 = time.perf_counter()
        fused_raw = rrf_fusion(lists, k=self.settings.retrieval.rrf_k)
        fused = (
            [item for item in fused_raw if item.paper_id == paper_id
             or (item.metadata.get("reference") or {}).get("paper_id") == paper_id]
            if paper_id is not None
            else list(fused_raw)
        )
        deduped = deduplicate_results(fused)
        after_dedup = deduped
        timings["fuse"] = time.perf_counter() - t0
        if rerank_enabled:
            assert self.reranker is not None
            t0 = time.perf_counter()
            deduped = rerank_results(search_query, deduped, self.reranker,
                                     local_fast_candidate_k=rerank_cfg.local_fast_candidate_k)
            if isinstance(self.reranker, FallbackReranker) and any(x.chunk_id for x in deduped):
                self.last_rerank_degradation = self.reranker.last_fallback_reason
            timings["rerank"] = time.perf_counter() - t0
        after_rerank = deduped
        t0 = time.perf_counter()
        hits = []
        if use_def and slots > 0 and intent.intent != "none":
            if via_graph:
                candidates = self.definition_searcher.candidates(question, paper_id, intent=intent, min_score=cfg.min_score)
                hits = self.definition_searcher.select(self._graph_definitions(candidates, intent), intent)
            else:
                hits = self.definition_searcher.search(question, paper_id, intent=intent, min_score=cfg.min_score)
        deduped, self.last_definition_decision = apply_definition_slots(
            deduped, hits, top_k=top_k, max_slots=slots, enabled=use_def, intent=intent)
        if use_def:
            timings["definition"] = time.perf_counter() - t0
        # I1: 图最低配额在重排之后、top_k 截断与父块扩展之前。
        t0 = time.perf_counter()
        quota_slots = max(int(graph_min_slots or 0), 0)
        enable_quota = False
        quota_reason = "graph_min_slots_disabled"
        if quota_slots > 0 and mode == "hybrid_kg":
            resolved = self.last_entity_resolve
            intent_class = getattr(resolved, "citation_intent_class", None)
            if intent_class is None:
                intent_class = classify_citation_intent(search_query)
            kg_ready = self.kg_capability is KGCapability.READY
            has_graph = any(
                (getattr(x, "source_type", None) is not None and str(getattr(x.source_type, "value", x.source_type)) == "graph")
                or str(x.result_id).startswith("graph:")
                for x in deduped
            )
            unique_resolved = bool(
                resolved is not None
                and resolved.entities
                and bool(paper_id)
                and resolved.paper_scope_used == paper_id
                and resolved.reason
                in {
                    "paper_scope_source_entity",
                    "paper_scope_unique_source",
                    "strict_outbound_paper_scope_source_entity",
                }
            )
            enable_quota, quota_reason = should_enable_graph_quota(
                graph_min_slots=quota_slots,
                citation_intent_outbound=(intent_class == "outbound"),
                explicit_paper_id=paper_id,
                unique_source_paper_resolved=unique_resolved or (
                    resolved is not None
                    and bool(paper_id)
                    and bool(resolved.entities)
                    and resolved.strategy == "S1"
                    and resolved.paper_scope_used == paper_id
                ),
                kg_ready=kg_ready,
                has_legal_outbound_graph_candidates=has_graph,
            )
        elif (
            quota_slots == 0
            and mode == "hybrid_kg"
            and entity_strategy == "S0"
            and not require_citation_intent
            and self.last_entity_resolve is not None
            and self.last_entity_resolve.strategy == "v2"
            and self.last_entity_resolve.reason.partition(":")[0]
            in {"PROPOSES", "USES", "USES_DATASET", "EVALUATES_WITH", "APPLIED_TO",
                "CITES", "CITES_INBOUND", "AUTHORED_BY"}
        ):
            has_graph = any(
                (getattr(x, "source_type", None) is not None and str(getattr(x.source_type, "value", x.source_type)) == "graph")
                or str(x.result_id).startswith("graph:")
                for x in deduped
            )
            if has_graph and self.kg_capability is KGCapability.READY:
                is_cross = (self.last_entity_resolve.paper_scope_used is None
                            or any(x.metadata.get("reference") for x in graph_results))
                desired = max(top_k // 2, 4) if is_cross else (2 if top_k <= 5 else 4)
                quota_slots = min(desired, max(top_k - 1, 1))
                enable_quota = True
                quota_reason = (
                    f"curated_relation_cross_paper:{self.last_entity_resolve.reason}"
                    if is_cross
                    else f"curated_relation_single_paper:{self.last_entity_resolve.reason}"
                )
        top, decision = apply_graph_min_slots(
            deduped,
            top_k=top_k,
            graph_min_slots=quota_slots,
            enable=enable_quota,
            enable_reason=quota_reason,
        )
        decision.elapsed_seconds = time.perf_counter() - t0
        self.last_quota_decision = decision
        timings["quota"] = float(decision.elapsed_seconds or 0.0)
        t0 = time.perf_counter()
        # top_k 不降额（FIX-4 第 5 条）：子块仍是主单位，token 增量由 parent_max_chars 控制。
        expanded = expand_to_parents(
            top, self.parents, self.settings.retrieval.parent_context
        )
        timings["parent_expand"] = time.perf_counter() - t0
        timings["total"] = time.perf_counter() - started
        self.last_retrieve_timings = timings
        candidate_depth = {
            "requested_top_k": int(top_k),
            "rerank_enabled": bool(rerank_enabled),
            "rerank_candidate_k": int(rerank_cfg.candidate_k) if rerank_enabled else None,
            "text_fetch_k": int(fetch_k),
            "vector_returned": len(vector_results),
            "bm25_returned": len(bm25_results),
            "graph_returned": len(graph_results),
            "graph_candidate_k_requested": graph_candidate_k,
            "graph_use_k": self.last_graph_use_k,
            "graph_query_attempted": bool(self.last_graph_query_attempted),
            "after_rrf": len(fused_raw),
            "after_paper_filter": len(fused),
            "after_dedup": len(after_dedup),
            "after_quota": len(top),
            "final_returned": len(expanded),
        }
        self.last_candidate_depth = candidate_depth
        if record_stages:
            self.last_retrieval_stages = {
                "candidate_depth": dict(candidate_depth),
                "graph_candidate_ids": [x.result_id for x in graph_results],
                "after_rrf_ids": [x.result_id for x in fused_raw],
                "after_paper_filter_ids": [x.result_id for x in fused],
                "after_dedup_ids": [x.result_id for x in after_dedup],
                "after_rerank_ids": [x.result_id for x in after_rerank],
                "definition_decision": self.last_definition_decision.model_dump(mode="json"),
                "after_definition_ids": [x.result_id for x in deduped],
                "before_quota_topk_ids": [x.result_id for x in deduped[: max(int(top_k), 0)]],
                "after_quota_ids": [x.result_id for x in top],
                "replaced_text_ids": list(decision.replaced_text_ids),
                "full_ranked_snapshot": snapshot_ranked(deduped),
            }
        return expanded

    def _retrieve(
        self,
        question: str,
        mode: str,
        top_k: int,
        paper_id: str | None = None,
    ) -> list[Matched]:
        """返回 ``list[Matched]``：``child`` 是命中子块，``parent`` 是附随上下文。"""

        return self.retrieve(question, mode, top_k, paper_id)

    def _probe_kg(self) -> KGCapability:
        try:
            return kg_capability(self.graph_client)
        except Exception:
            # 计数失败与 relation_count 返回 None 等价。
            return KGCapability.UNAVAILABLE

    def graph_status(self, *, refresh: bool = False) -> tuple[str, str]:
        """只读探测不会消耗下一次问题的重连机会。"""
        state = self._probe_kg() if refresh else self.kg_capability
        if state is KGCapability.READY:
            note = "本次重连成功" if self._kg_reconnect_attempted else "投影已校验"
        elif self.graph_client.is_mock:
            note = "离线模式"
        elif state is not KGCapability.UNAVAILABLE:
            note = "请核对数据集投影"
        elif time.monotonic() < self._kg_retry_after:
            note = "重连失败，冷却后下次图检索重试"
        else:
            note = "下次图检索自动重连"
        return state.value, note

    def _refresh_kg_capability(self) -> KGCapability:
        """每次图检索前探测一次。配额、通知和诊断沿用检索时的实际状态。"""
        self.kg_capability = self._probe_kg()
        if self.kg_capability is KGCapability.UNAVAILABLE:
            self._try_reconnect()
        return self.kg_capability

    def _try_reconnect(self) -> bool:
        client = self.graph_client
        if (not getattr(client, "uri", None) or client.is_mock
                or self._kg_reconnect_attempted or time.monotonic() < self._kg_retry_after):
            return False
        self._kg_reconnect_attempted = True
        try:
            client.reconnect()
            bundle = _load_graph_bundle(self.settings, client.dataset_id)
            _verify_graph_projection(client, bundle)
            if not client.dataset_verified or self._probe_kg() is not KGCapability.READY:
                raise GraphQueryError("重连后图谱投影未通过校验")
            if not self.entity_matcher.entities:
                self.entity_matcher = EntityMatcher(to_matcher_entities(bundle))
        except Exception as exc:
            self._disconnect_graph(exc)
            return False
        self.kg_capability = KGCapability.READY
        self.last_graph_degradation = None
        return True

    def _disconnect_graph(self, exc: Exception) -> None:
        self.kg_capability = KGCapability.UNAVAILABLE
        self._kg_retry_after = time.monotonic() + 5.0
        self.graph_client.last_error = f"graph_unavailable:{type(exc).__name__}"
        try:
            self.graph_client.close()
        except Exception:
            pass

    def _graph_read(self, query, *args, **kwargs):
        """只重试只读检索，和检索前的探测共享一次重连机会。"""
        try:
            return query(*args, **kwargs)
        except (GraphQueryError, OSError) as exc:
            if not self._try_reconnect():
                if self.graph_client.connected and not self.graph_client.is_mock:
                    self._disconnect_graph(exc)
                raise
        try:
            return query(*args, **kwargs)
        except (GraphQueryError, OSError) as exc:
            self._disconnect_graph(exc)
            raise

    def _graph_definitions(self, hits, intent):
        """只提升有当前索引锚点的图定义。断库和缺边均保留本地命中。"""
        from src.retrieval.graph_search import bridge_definitions

        try:
            if self._refresh_kg_capability() is not KGCapability.READY:
                self.last_graph_degradation = f"{self.kg_capability.value}，已使用本地定义索引"
                return hits
            if not hits:
                return []
            self.last_graph_query_attempted = True
            return self._graph_read(bridge_definitions, self.graph_client, hits, self.chunks_by_id, intent)
        except Exception as exc:
            self.kg_capability = KGCapability.UNAVAILABLE
            self.last_graph_degradation = f"定义查询失败，已使用本地索引：{type(exc).__name__}"
            return hits

    def _graph_channel(
        self,
        search_query: str,
        top_k: int,
        *,
        entity_strategy: str = "S0",
        require_citation_intent: bool = False,
        graph_candidate_k: int | None = None,
        paper_id_for_entities: str | None = None,
        graph_hops: int | None = None,
    ):
        """图谱可用时返回真实图结果；不可用时不查图，保留文本通道。"""

        capability = self._refresh_kg_capability()
        if capability is not KGCapability.READY:
            self.last_graph_degradation = _KG_NOTE[capability]
            self.last_entity_resolve = None
            return []
        try:
            resolved = None
            if (entity_strategy == "S0" and not require_citation_intent
                    and is_projected_dataset(getattr(self.graph_client, "dataset_id", None))):
                from src.retrieval.entity_strategy import relation_entities
                resolved = relation_entities(search_query, self.entity_matcher, paper_id_for_entities)
            resolved = resolved or resolve_entities(
                search_query,
                matcher=self.entity_matcher,
                strategy=entity_strategy,
                paper_id=paper_id_for_entities,
                require_citation_intent=require_citation_intent,
            )
            self.last_entity_resolve = resolved
            entities = resolved.entities
            use_k = top_k if graph_candidate_k is None else max(int(graph_candidate_k), 0)
            self.last_graph_use_k = use_k
            self.last_graph_hops_config = int(self.settings.retrieval.graph_max_hops)
            effective_hops = self.last_graph_hops_config if graph_hops is None else int(graph_hops)
            self.last_graph_hops_effective = effective_hops
            self.last_graph_degradation = None
            if not entities:
                # 严格路由或无实体：图查询之前即返回，不触达 Neo4j。
                return []
            self.last_graph_query_attempted = True
            rows = self._graph_read(
                graph_search,
                entities,
                search_query,
                client=self.graph_client,
                top_k=use_k,
                max_hops=effective_hops,
            )
        except Exception as exc:  # noqa: BLE001 — 断连或查询失败时降级，不伪造图谱证据
            self.kg_capability = KGCapability.UNAVAILABLE
            self.last_graph_degradation = (
                f"图谱查询失败，已降级为向量 + BM25：{type(exc).__name__}"
            )
            self.last_entity_resolve = None
            return []
        if resolved.strategy == "v2":
            from src.retrieval.graph_search import restore_graph_sections
            restore_graph_sections(rows, self.chunks_by_id)
        self.last_graph_degradation = None
        return rows

    def _channels(self, mode: str) -> list[str]:
        """实际执行的检索通道（图谱通道被执行 ≠ 拿到图谱证据）。"""

        channels = ["vector"]
        if mode in {"hybrid", "hybrid_kg"}:
            channels.append("bm25")
        if mode == "hybrid_kg":
            channels.append("graph")
        if mode in {"hybrid", "hybrid_kg"} and self.settings.retrieval.definition_channel.enabled:
            channels.append("definition")
        return channels

    def _cache_key(
        self,
        messages: list[dict],
        *,
        max_tokens: int | None = None,
        prompt_version: str = PROMPT_VERSION,
        strategy: str | None = None,
        prompt_style: str | None = None,
    ) -> str:
        return cache_key(
            model_name=(
                self.llm_channel.model_name
                or self.settings.llm.model_name
                or getattr(self.llm, "name", None)
            ),
            endpoint=self.settings.llm.base_url,
            temperature=self.llm_channel.temperature,
            thinking=self.llm_channel.thinking,
            reasoning_effort=self.llm_channel.reasoning_effort,
            max_tokens=(
                self.llm_channel.max_tokens if max_tokens is None else max_tokens
            ),
            prompt_version=prompt_version,
            messages=messages,
            strategy=strategy,
            prompt_style=prompt_style,
        )

    def _notice(self, mode: str, warnings: list[str]) -> str | None:
        notes = [self.notice] if self.notice else []
        if mode == "hybrid_kg" and self.kg_capability is not KGCapability.READY:
            notes.append(_KG_NOTE.get(self.kg_capability, ""))
        if self.last_rerank_degradation:
            notes.append(self.last_rerank_degradation)
        if self.last_embedding_degradation:
            notes.append(self.last_embedding_degradation)
        notes.extend(warnings)
        return "；".join(note for note in notes if note) or None

    def _runtime(
        self,
        mode: str,
        evidence: list[Matched],
        call: LLMCallResult,
        *,
        cache_hit: bool,
    ) -> RuntimeStatus:
        graph_results = sum(1 for item in evidence if item.child.source_type is SourceType.GRAPH)
        kg_degraded = mode == "hybrid_kg" and (
            self.kg_capability is not KGCapability.READY or bool(self.last_graph_degradation)
        )
        return RuntimeStatus(
            requested_mode=mode,
            channels=self._channels(mode),
            graph_results=graph_results,
            kg_capability=self.kg_capability.value,
            llm_called=not cache_hit,
            llm_status=call.status.value,
            llm_attempts=call.attempts,
            llm_latency_ms=call.latency_ms,
            cache_hit=cache_hit,
            degraded=(
                kg_degraded
                or not call.ok
                or bool(self.last_rerank_degradation)
                or bool(self.last_embedding_degradation)
            ),
            failure_reason="；".join(filter(None, [
                call.detail if not call.ok else None,
                self.last_graph_degradation if kg_degraded else None,
                self.last_rerank_degradation,
                self.last_embedding_degradation,
            ])) or None,
        )

    def _failed(
        self,
        question: str,
        mode: str,
        evidence: list[Matched],
        call: LLMCallResult,
    ) -> AnswerResult:
        """模型不可用：如实报错并附上已检索到的证据，不伪造正常回答。"""

        detail = call.detail or call.status.value
        return AnswerResult(
            question=question,
            answer="生成失败，本次没有可用的模型回答。",
            citations=[],
            evidence_ids=[],
            retrieval_results=[item.child.model_dump(mode="json") for item in evidence],
            status=AnswerStatus.ERROR,
            mode=mode,
            notice=f"大模型调用失败（{call.status.value}）：{detail}",
            runtime=self._runtime(mode, evidence, call, cache_hit=False),
        )


def _load_graph_bundle(settings: Settings, dataset_id: str) -> CuratedBundle:
    path = Path(settings.project_root) / settings.neo4j.curated_dir
    return load_curated_bundle(path, dataset_id=dataset_id, require_frozen_hashes=True)


def _verify_graph_projection(client: Neo4jClient, bundle: CuratedBundle) -> None:
    """启动和重连共用同一套只读校验。"""
    if is_projected_dataset(client.dataset_id):
        from src.knowledge_graph.curated_v2 import check_projection
        client.dataset_verified = check_projection(client, bundle)["ok"]
        client.partial_load = not client.dataset_verified
    else:
        report = client.verify_dataset_integrity(
            expected_entities=EXPECTED_ENTITY_COUNT,
            expected_relations=EXPECTED_RELATION_COUNT,
            expected_manifest_sha256=bundle.file_hashes.get("manifest.json"),
        )
        client.dataset_verified = report["ok"]


def _graph_data(chunks, settings):
    neo = settings.neo4j
    if neo.uri and not neo.uri.startswith("mock:"):
        try:
            bundle = _load_graph_bundle(settings, neo.dataset_id or DEFAULT_DATASET_ID)
            return to_matcher_entities(bundle), bundle, None
        except Exception as exc:
            return [], None, type(exc).__name__
    entities = [Entity(entity_id=f"paper:{pid}", entity_type=EntityType.PAPER, canonical_name=pid)
                for pid in dict.fromkeys(c.paper_id for c in chunks)]
    return entities, None, None


def _bootstrap_graph(
    chunks,
    settings: Settings | None = None,
    *,
    graph_data=None,
) -> tuple[list[Entity], list[Relation], Neo4jClient]:
    """装载图谱后端。

    - 配置了真实 Neo4j URI 时：连接真实库，按 dataset_id 验证 Curated 装载，
      EntityMatcher 使用 Curated 的 81 个 Paper（P00x_PAPER / cited id），
      不再使用 mock 的 paper:P00x ID。
    - 未配置或显式 mock URI：保留最小内存 mock（仅 Paper 节点、0 关系），
      供离线测试；不会在真实连接失败后静默回退 mock。
    """

    active = settings or load_config()
    neo = active.neo4j
    uri = neo.uri
    use_real = bool(uri) and not str(uri).startswith("mock:")

    if use_real:
        # G3.1_STARTUP_DEGRADE：真实库启动失败时仍返回文本运行时所需对象；
        # 不回退 mock，也不把未连接客户端报成 READY。
        if not neo.user or not neo.password:
            raise DependencyError("已配置 Neo4j URI 但缺少用户名或密码，拒绝静默回退 mock。")
        dataset_id = neo.dataset_id or DEFAULT_DATASET_ID
        client = Neo4jClient(
            uri=uri,
            user=neo.user,
            password=neo.password,
            database=neo.database or "neo4j",
            dataset_id=dataset_id,
            connection_timeout=3.0,
        )
        entities, bundle, bundle_error = graph_data or _graph_data(chunks, active)
        try:
            client.connect()
        except Exception as exc:  # noqa: BLE001
            # 保留真实客户端身份（非 mock），但保持未连接；文本通道可继续。
            client.last_error = (
                f"startup_connect_failed:{type(exc).__name__}"
                + (f"; curated_load_failed:{bundle_error}" if bundle_error else "")
            )
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass
            client.dataset_verified = False
            client.partial_load = False
            return entities, [], client
        if bundle_error is not None:
            # 已连接但 Curated 文件损坏/不一致：关闭连接，避免带着坏源文件虚报 READY。
            client.last_error = f"curated_load_failed:{bundle_error}"
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass
            client.dataset_verified = False
            return entities, [], client
        try:
            _verify_graph_projection(client, bundle)
        except Exception as exc:  # noqa: BLE001
            client.last_error = f"integrity_check_failed:{type(exc).__name__}"
            try:
                client.close()
            except Exception:
                pass
        return entities, [], client

    entities, _, _ = graph_data or _graph_data(chunks, active)
    client = Neo4jClient(uri=uri or "mock://reviewed-corpus", dataset_id=None)
    client.connect()
    build_graph(entities, [], client)
    return entities, [], client


def _load_or_build_chunks(settings: Settings) -> tuple[list[Chunk], list[Chunk]]:
    """优先用 ``data/chunks/{ACTIVE}`` 的产物；参数或产物不可用时才现场重算。

    这样「磁盘产物 / 索引 / 运行时」同源，改参数后不会静默用两套块。
    返回 ``(子块, 父块)``：父块是检索后的上下文单元，不参与建索引。
    """

    try:
        children, parents, report = load_artifacts()
    except (CorpusNotReadyError, ValueError):
        return build_chunks_with_parents(load_corpus(PAPERS_META_DIR), settings)
    recorded = report.get("chunking_config")
    if "page_sources" in report:
        # 增量语料可能只在未激活版本中，按实际切块限定校验范围。
        ids = {chunk.paper_id for chunk in children}
        papers = [p for p in load_corpus(PAPERS_META_DIR) if p.paper_id in ids]
        if report["page_sources"] != page_sources(papers):
            raise CorpusNotReadyError("正文或页码映射已更新，请重新生成切块和索引。")
    if recorded is not None and recorded != settings.chunking.model_dump():
        return build_chunks_with_parents(load_corpus(PAPERS_META_DIR), settings)
    return children, parents


def _load_definitions(settings, chunks_by_id):
    from src.extraction.definition_channel import load_entries

    version = active_version()
    if not version or not chunks_by_id:
        raise CorpusNotReadyError("定义通道需要激活的切块版本和原子块")
    cfg = settings.retrieval.definition_channel
    directory = Path(settings.project_root) / cfg.definitions_dir / version
    entries = load_entries(directory, version, list(chunks_by_id.values()))
    return DefinitionSearcher(entries, chunks_by_id, include_metrics=cfg.include_metrics)


@dataclass(frozen=True, repr=False)
class SharedRuntimeBackbone:
    """共享模型和只读索引。连接、生成通道、追溯字段归会话所有。"""

    settings: Settings
    vector_searcher: VectorSearcher
    bm25_searcher: BM25Searcher
    definition_searcher: DefinitionSearcher | None
    chunks_by_id: Mapping[str, Chunk]
    parents: Mapping[str, Chunk]
    entity_matcher: EntityMatcher
    reranker: BaseReranker | None
    notice: str
    bundle: CuratedBundle | None = None
    bundle_error: str | None = None


def build_shared_backbone(settings: Settings, *, reranker: BaseReranker | None = None) -> SharedRuntimeBackbone:
    active = settings.model_copy(deep=True)
    children, parents = _load_or_build_chunks(active)
    chunks_by_id = {c.chunk_id: c for c in children}
    definitions = (_load_definitions(active, chunks_by_id)
                   if active.retrieval.definition_channel.enabled else None)
    chunks = filter_indexable(children)
    index_texts = [render_index_text(chunk) for chunk in chunks]
    embedder = build_embedder(active.embedding)
    # S30：切块版本对应的索引写到 indexes/<version>/；云端模式按模型与端点摘要独立隔离目录，
    # 绝不覆盖本地 BGE-M3 快照；基于模块级 VECTOR_DB_DIR 解析以兼容测试 monkeypatch。
    chunk_version = active_version()
    versioned = vector_index_path(
        chunk_version,
        active.embedding,
        base_dir=VECTOR_DB_DIR,
    )
    if active.embedding.provider == "api":
        index_path = versioned or (VECTOR_DB_DIR / "vector_index.json")
    else:
        index_path = (
            versioned
            if versioned is not None and index_exists(versioned)
            else VECTOR_DB_DIR / "vector_index.json"
        )
    expected_manifest = build_index_manifest(
        active.embedding,
        chunks,
        index_texts,
    )
    # local/api 均复用脚本产出的持久化索引；显式 hash 只用于测试/离线对照，每次现场建库。
    use_persisted = active.embedding.provider in {"local", "api"} and index_exists(index_path)
    store = InMemoryVectorStore(index_path) if use_persisted else InMemoryVectorStore()
    if store.manifest != expected_manifest or len(store) != len(chunks):
        if active.embedding.provider == "api":
            raise CorpusNotReadyError(
                "云端向量索引缺失或与当前模型/切块版本不一致，禁止启动时在线全量重编码；"
                f"预期路径: {index_path}。请先运行 `python -X utf8 scripts/build_vector_index.py` 构建索引。"
            )
        logger.info("向量索引缺失或与当前配置/索引文本不一致，在内存中重建（未写回磁盘）")
        store = InMemoryVectorStore()
        store.add_documents(chunks, embedder.encode(index_texts))
    rerank_cfg = active.retrieval.rerank
    if reranker is None and rerank_cfg.enabled:
        reranker = build_reranker(rerank_cfg, project_root=Path(active.project_root))
    entities, bundle, problem = _graph_data(chunks, active)
    return SharedRuntimeBackbone(
        settings=active, vector_searcher=VectorSearcher(embedder, store),
        bm25_searcher=BM25Searcher(chunks, texts=index_texts), entity_matcher=EntityMatcher(entities),
        definition_searcher=definitions, chunks_by_id=MappingProxyType(chunks_by_id),
        parents=MappingProxyType(parent_index(parents)), reranker=reranker,
        notice=f"语料来源：{len({c.paper_id for c in children})} 篇已复核文献（PASS_WITH_REVIEW）。",
        bundle=bundle, bundle_error=problem,
    )


def build_session_pipeline(backbone: SharedRuntimeBackbone, *, llm: BaseLLM | None = None,
                           cache: LLMResponseCache | None = None) -> QAPipeline:
    active = backbone.settings.model_copy(deep=True)
    _, _, client = _bootstrap_graph(
        (), active, graph_data=(backbone.entity_matcher.entities, backbone.bundle, backbone.bundle_error)
    )
    generator = llm or OpenAICompatibleLLM(
        api_key=active.llm.api_key,
        base_url=active.llm.base_url,
        model_name=active.llm.model_name,
        thinking=active.llm.thinking,
        reasoning_effort=active.llm.reasoning_effort,
        temperature=active.llm.temperature,
        max_tokens=active.llm.max_tokens,
        timeout_seconds=active.llm.timeout_seconds,
    )
    # VectorSearcher 的 last_timings 必须独立，底层模型和矩阵共享。
    vector = backbone.vector_searcher
    return QAPipeline(
        settings=active, vector_searcher=VectorSearcher(vector.embedder, vector.store),
        bm25_searcher=backbone.bm25_searcher, entity_matcher=backbone.entity_matcher,
        graph_client=client, llm=generator, definition_searcher=backbone.definition_searcher,
        chunks_by_id=backbone.chunks_by_id, parents=backbone.parents, cache=cache,
        notice=backbone.notice, reranker=backbone.reranker,
    )


def build_runtime(
    settings: Settings | None = None,
    llm: BaseLLM | None = None,
    *,
    thinking: str | None = None,
    cache: LLMResponseCache | None = None,
    reranker: BaseReranker | None = None,
) -> QAPipeline:
    """用正式复核语料组装可运行的问答链。

    ``llm`` 不传时按配置构造在线模型（需 .env 填写 LLM_API_KEY）。
    ``cache`` 不传时按配置构造（测试应注入临时目录，避免互相污染）。
    """

    active = settings or load_config()
    if thinking is not None:
        active = active.model_copy(deep=True)
        active.llm.thinking = validate_thinking(thinking)
    backbone = build_shared_backbone(active, reranker=reranker)
    return build_session_pipeline(backbone, llm=llm, cache=cache)


def answer_question(
    question: str,
    mode: str = "hybrid",
    top_k: int = 5,
    paper_id: str | None = None,
    *,
    bypass_cache: bool = False,
) -> AnswerResult:
    """默认入口：正式复核语料 + 配置中的在线模型。"""

    return build_runtime().answer_question(
        question,
        mode=mode,
        top_k=top_k,
        paper_id=paper_id,
        bypass_cache=bypass_cache,
    )
