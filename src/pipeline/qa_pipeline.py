"""把检索、融合、生成和引用校验串成一次问答。

运行时使用已落位的正式复核语料（data/metadata/papers + data/raw）。
生成器默认取配置中的在线模型（GLM-4.7-Flash），也可注入替身用于测试。
"""

from __future__ import annotations

import time
from collections.abc import Mapping

from src.chunking.builder import build_chunks_with_parents
from src.chunking.store import active_version, load_artifacts
from src.config.settings import Settings, load_config
from src.corpus.loader import load_corpus
from src.embedding.factory import build_embedder
from src.embedding.vector_store import InMemoryVectorStore, build_index_manifest
from src.exceptions import CorpusNotReadyError, DependencyError
from src.fusion.deduplicator import deduplicate_results
from src.fusion.rank_fusion import rrf_fusion
from src.generation.answer_parser import is_json_payload, parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.llm_cache import LLMResponseCache, cache_key, prompt_digest
from src.generation.llm_channel import LLMCallResult, LLMChannel, LLMStatus, scrub
from src.generation.llm_client import BaseLLM, OpenAICompatibleLLM
from src.generation.prompt_builder import PROMPT_VERSION, build_prompt
from src.knowledge_graph.graph_builder import build_graph
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.status import KGCapability, kg_capability
from src.logging_utils import get_logger
from src.paths import PAPERS_META_DIR, VECTOR_DB_DIR
from src.retrieval.bm25_search import BM25Searcher, bm25_search
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.entity_matcher import EntityMatcher, match_entities
from src.retrieval.graph_search import graph_search
from src.retrieval.index_text import filter_indexable, render_index_text
from src.retrieval.parent import expand_to_parents, parent_index
from src.retrieval.reranker import BaseReranker, BgeReranker, rerank_results
from src.retrieval.vector_search import VectorSearcher, vector_search
from src.schemas.answer import AnswerResult, AnswerStatus
from src.schemas.chunk import Chunk
from src.schemas.entity import Entity, EntityType
from src.schemas.relation import Relation
from src.schemas.retrieval import Matched, SourceType
from src.schemas.runtime import RuntimeStatus

logger = get_logger("pipeline")

MODES = ("vector", "hybrid", "hybrid_kg")

_KG_NOTE = {
    KGCapability.EMPTY: "图谱已装载 0 条关系（KG_EMPTY），本次实际只有向量 + BM25 两路。",
    KGCapability.UNAVAILABLE: "图谱不可用（KG_UNAVAILABLE），本次实际只有向量 + BM25 两路。",
    KGCapability.PARTIAL: "图谱仅部分装载（KG_PARTIAL），关系检索可能不完整。",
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
        parents: Mapping[str, Chunk] | None = None,
        llm_channel: LLMChannel | None = None,
        cache: LLMResponseCache | None = None,
        notice: str | None = None,
        reranker: BaseReranker | None = None,
    ) -> None:
        self.settings = settings
        self.vector_searcher = vector_searcher
        self.bm25_searcher = bm25_searcher
        self.entity_matcher = entity_matcher
        self.graph_client = graph_client
        self.llm = llm
        #: ``chunk_id -> 父块``。为空时所有命中 ``parent=None``，行为回到旧版。
        self.parents = dict(parents or {})
        self.llm_channel = llm_channel or LLMChannel(
            llm,
            model_name=settings.llm.model_name,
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
        self.kg_capability = kg_capability(graph_client)
        self.notice = notice
        if settings.retrieval.rerank.enabled and reranker is None:
            raise DependencyError(
                "retrieval.rerank.enabled=true 但未注入 reranker，拒绝假装重排。"
            )
        self.reranker = reranker
        self.last_retrieve_timings: dict[str, float] = {}

    def answer_question(
        self,
        question: str,
        mode: str = "hybrid",
        top_k: int = 5,
        paper_id: str | None = None,
    ) -> AnswerResult:
        """按模式检索、融合，再生成带引用校验的答案。"""

        if mode not in MODES:
            raise ValueError(f"不支持的检索模式: {mode}")
        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        paper_id = paper_id.strip() if paper_id is not None else None
        paper_id = paper_id or None
        logger.info(
            "answer mode=%s top_k=%s paper_id=%s question_chars=%s",
            mode,
            top_k,
            paper_id or "-",
            len(question),
        )
        try:
            return self._answer(question, mode, top_k, paper_id)
        except Exception as exc:  # noqa: BLE001 — 对外返回可展示的失败，不抛出栈
            logger.exception("问答流程失败")
            # 兜底异常同样要脱敏：它可能来自第三方库，消息里带什么都不确定
            reason = scrub(str(exc)) or type(exc).__name__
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

    def _answer(
        self,
        question: str,
        mode: str,
        top_k: int,
        paper_id: str | None = None,
    ) -> AnswerResult:
        """一次问答的固定顺序：检索 → 提示词 → 通道（或缓存）→ 解析 → 引用校验。"""

        evidence = self._retrieve(question, mode, top_k, paper_id)
        messages = build_prompt(
            question,
            evidence,
            parent_max_chars=self.settings.retrieval.parent_context.parent_max_chars,
        )
        configured_max_tokens = self.llm_channel.max_tokens
        cache_tokens = [configured_max_tokens]
        retry_tokens = self.llm_channel.truncation_max_tokens
        if retry_tokens != configured_max_tokens:
            cache_tokens.append(retry_tokens)
        cached = None
        key = self._cache_key(messages, max_tokens=configured_max_tokens)
        cache_hit_tokens = configured_max_tokens
        for token_candidate in cache_tokens:
            candidate_key = self._cache_key(messages, max_tokens=token_candidate)
            cached = self.cache.get(candidate_key)
            if cached is not None:
                key = candidate_key
                cache_hit_tokens = token_candidate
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
                return self._failed(question, mode, evidence, call)
            raw = call.text or ""
        draft = parse_answer(raw, question=question, mode=mode)
        # 引用校验每次都跑：缓存只省模型调用，不省证据检查
        checked = validate_citations(draft, evidence)
        answer = AnswerResult.model_validate(checked.details["answer"])
        if call.ok and not cache_hit and is_json_payload(raw):
            used_max_tokens = call.max_tokens or configured_max_tokens
            store_key = self._cache_key(messages, max_tokens=used_max_tokens)
            self.cache.put(
                store_key,
                raw,
                model_name=self.llm_channel.model_name or self.settings.llm.model_name,
                prompt_version=PROMPT_VERSION,
                temperature=self.llm_channel.temperature,
                max_tokens=used_max_tokens,
                prompt_sha256=prompt_digest(messages),
            )
        answer.notice = self._notice(mode, checked.warnings)
        answer.runtime = self._runtime(mode, evidence, call, cache_hit=cache_hit)
        return answer

    def retrieve(
        self,
        question: str,
        mode: str,
        top_k: int = 5,
        paper_id: str | None = None,
        rerank: bool | None = None,
    ) -> list[Matched]:
        """公开检索接口：返回 ``list[Matched]``（子块 + 父块上下文）。

        ``mode`` 支持 ``bm25``、``vector``、``hybrid``、``hybrid_kg``。
        ``rerank=None`` 时沿用配置 ``retrieval.rerank.enabled``；显式布尔值可覆盖本次调用。
        最近一次调用的分项耗时记录在 ``self.last_retrieve_timings``。
        """

        if mode not in {"bm25", "vector", "hybrid", "hybrid_kg"}:
            raise ValueError(f"不支持的检索模式: {mode}")
        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        paper_id = paper_id.strip() if paper_id is not None else None
        paper_id = paper_id or None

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
            "parent_expand": 0.0,
            "total": 0.0,
        }
        started = time.perf_counter()
        lists = []
        if mode == "bm25":
            t0 = time.perf_counter()
            lists.append(
                bm25_search(
                    search_query,
                    fetch_k,
                    searcher=self.bm25_searcher,
                    paper_id=paper_id,
                )
            )
            timings["bm25"] = time.perf_counter() - t0
        else:
            t0 = time.perf_counter()
            vector_results = vector_search(
                search_query,
                fetch_k,
                searcher=self.vector_searcher,
                paper_id=paper_id,
            )
            vector_elapsed = time.perf_counter() - t0
            vector_timings = getattr(self.vector_searcher, "last_timings", {}) or {}
            timings["embed"] = float(vector_timings.get("embed", 0.0))
            timings["vector_search"] = max(0.0, vector_elapsed - timings["embed"])
            lists.append(vector_results)
            if mode in {"hybrid", "hybrid_kg"}:
                t0 = time.perf_counter()
                lists.append(
                    bm25_search(
                        search_query,
                        fetch_k,
                        searcher=self.bm25_searcher,
                        paper_id=paper_id,
                    )
                )
                timings["bm25"] = time.perf_counter() - t0
            if mode == "hybrid_kg":
                t0 = time.perf_counter()
                entities = match_entities(search_query, matcher=self.entity_matcher)
                lists.append(
                    graph_search(
                        entities,
                        search_query,
                        client=self.graph_client,
                        top_k=top_k,
                        max_hops=self.settings.retrieval.graph_max_hops,
                    )
                )
                timings["graph"] = time.perf_counter() - t0
        t0 = time.perf_counter()
        fused = rrf_fusion(lists, k=self.settings.retrieval.rrf_k)
        if paper_id is not None:
            fused = [item for item in fused if item.paper_id == paper_id]
        deduped = deduplicate_results(fused)
        timings["fuse"] = time.perf_counter() - t0
        if rerank_enabled:
            assert self.reranker is not None
            t0 = time.perf_counter()
            deduped = rerank_results(search_query, deduped, self.reranker)
            timings["rerank"] = time.perf_counter() - t0
        t0 = time.perf_counter()
        # top_k 不降额（FIX-4 第 5 条）：子块仍是主单位，token 增量由 parent_max_chars 控制。
        top = deduped[:top_k]
        expanded = expand_to_parents(
            top, self.parents, self.settings.retrieval.parent_context
        )
        timings["parent_expand"] = time.perf_counter() - t0
        timings["total"] = time.perf_counter() - started
        self.last_retrieve_timings = timings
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

    def _channels(self, mode: str) -> list[str]:
        """实际执行的检索通道（图谱通道被执行 ≠ 拿到图谱证据）。"""

        channels = ["vector"]
        if mode in {"hybrid", "hybrid_kg"}:
            channels.append("bm25")
        if mode == "hybrid_kg":
            channels.append("graph")
        return channels

    def _cache_key(self, messages: list[dict], *, max_tokens: int | None = None) -> str:
        return cache_key(
            model_name=(
                self.llm_channel.model_name
                or self.settings.llm.model_name
                or getattr(self.llm, "name", None)
            ),
            endpoint=self.settings.llm.base_url,
            temperature=self.llm_channel.temperature,
            max_tokens=(
                self.llm_channel.max_tokens if max_tokens is None else max_tokens
            ),
            prompt_version=PROMPT_VERSION,
            messages=messages,
        )

    def _notice(self, mode: str, warnings: list[str]) -> str | None:
        notes = [self.notice] if self.notice else []
        if mode == "hybrid_kg" and self.kg_capability is not KGCapability.READY:
            notes.append(_KG_NOTE.get(self.kg_capability, ""))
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
        kg_degraded = mode == "hybrid_kg" and self.kg_capability is not KGCapability.READY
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
            degraded=kg_degraded or not call.ok,
            failure_reason=None if call.ok else call.detail,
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


def _bootstrap_graph(chunks) -> tuple[list[Entity], list[Relation], Neo4jClient]:
    """用已切块文献的题录构造最小内存图谱。

    复核数据中没有实体/关系抽取产物，这里只按文献标题建立 Paper 实体，
    不产生 PROPOSES/USES 等未复核关系，避免把臆造关系写进结果。
    """

    entities: list[Entity] = []
    for chunk in chunks:
        entity_id = f"paper:{chunk.paper_id}"
        if any(item.entity_id == entity_id for item in entities):
            continue
        entities.append(
            Entity(
                entity_id=entity_id,
                entity_type=EntityType.PAPER,
                canonical_name=chunk.paper_id,
                aliases=[],
            )
        )
    client = Neo4jClient(uri="mock://reviewed-corpus")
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
    if recorded is not None and recorded != settings.chunking.model_dump():
        return build_chunks_with_parents(load_corpus(PAPERS_META_DIR), settings)
    return children, parents


def build_runtime(
    settings: Settings | None = None,
    llm: BaseLLM | None = None,
    *,
    cache: LLMResponseCache | None = None,
    reranker: BaseReranker | None = None,
) -> QAPipeline:
    """用正式复核语料组装可运行的问答链。

    ``llm`` 不传时按配置构造在线模型（需 .env 填写 LLM_API_KEY）。
    ``cache`` 不传时按配置构造（测试应注入临时目录，避免互相污染）。
    """

    active = settings or load_config()
    children, parents = _load_or_build_chunks(active)
    chunks = filter_indexable(children)
    index_texts = [render_index_text(chunk) for chunk in chunks]
    embedder = build_embedder(active.embedding)
    # S30：切块版本对应的索引写到 indexes/<version>/；基于模块级 VECTOR_DB_DIR 解析，
    # 测试替换 VECTOR_DB_DIR 时不会串到正式 storage，也仍兼容旧的根目录索引。
    chunk_version = active_version()
    versioned = (
        VECTOR_DB_DIR / "indexes" / chunk_version / "vector_index.json"
        if chunk_version
        else None
    )
    index_path = (
        versioned
        if versioned is not None and versioned.is_file()
        else VECTOR_DB_DIR / "vector_index.json"
    )
    expected_manifest = build_index_manifest(
        active.embedding.model_dump(),
        chunks,
        index_texts,
    )
    # 正式 local 后端复用脚本产出的索引；显式 hash 只用于测试/离线对照，每次现场建库，
    # 避免把仓库里旧的 64 维哈希快照误当成当前配置的索引。
    use_persisted = active.embedding.provider == "local" and index_path.is_file()
    store = InMemoryVectorStore(index_path) if use_persisted else InMemoryVectorStore()
    if store.manifest != expected_manifest or len(store) != len(chunks):
        logger.info("向量索引缺失或与当前配置/索引文本不一致，在内存中重建（未写回磁盘）")
        store = InMemoryVectorStore()
        store.add_documents(chunks, embedder.encode(index_texts))
    rerank_cfg = active.retrieval.rerank
    if reranker is None and rerank_cfg.enabled:
        if not rerank_cfg.model_path:
            raise DependencyError(
                "retrieval.rerank.enabled=true 但未配置 model_path，拒绝假装重排。"
            )
        configured = BgeReranker(
            rerank_cfg.model_path,
            max_length=rerank_cfg.max_length,
            batch_size=rerank_cfg.batch_size,
        )
        configured.load_model()
        reranker = configured
    entities, relations, client = _bootstrap_graph(chunks)
    generator = llm or OpenAICompatibleLLM(
        api_key=active.llm.api_key,
        base_url=active.llm.base_url,
        model_name=active.llm.model_name,
        temperature=active.llm.temperature,
        max_tokens=active.llm.max_tokens,
        timeout_seconds=active.llm.timeout_seconds,
    )
    return QAPipeline(
        settings=active,
        vector_searcher=VectorSearcher(embedder, store),
        bm25_searcher=BM25Searcher(chunks, texts=index_texts),
        entity_matcher=EntityMatcher(entities),
        graph_client=client,
        llm=generator,
        parents=parent_index(parents),
        cache=cache,
        notice="语料来源：19 篇已复核文献（PASS_WITH_REVIEW）。",
        reranker=reranker,
    )


def answer_question(
    question: str,
    mode: str = "hybrid",
    top_k: int = 5,
    paper_id: str | None = None,
) -> AnswerResult:
    """默认入口：正式复核语料 + 配置中的在线模型。"""

    return build_runtime().answer_question(
        question,
        mode=mode,
        top_k=top_k,
        paper_id=paper_id,
    )
