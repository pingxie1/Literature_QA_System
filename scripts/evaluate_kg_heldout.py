"""V3 独立留出关系评测脚本：固定 BGE-M3 + BM25 + bge-reranker 对比无图谱 / curated_v1 / curated_v3+定义通道。

支持：
- 三组共享同一已加载的 BGE-M3 向量检索器、BM25 检索器与 BGE 重排器（单进程常驻，消除模型加载抖动）；
- 自动同时统计 Hit@5 / 完整覆盖@5 / Hit@10 / 完整覆盖@10 与拒答题误触发率；
- 可选 `--with-answers` 在指定题子集或全集上发起真实在线 LLM 对比（温度 0、禁缓存、逐题落盘支持断点续跑）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from evaluate_retrieval_modes import wilson_interval
from kg_relation_probe import coverage, includes
from src.chunking.store import active_version, load_artifacts
from src.config.settings import load_config
from src.embedding.factory import build_embedder
from src.embedding.vector_store import InMemoryVectorStore, build_index_manifest
from src.extraction.definition_channel import load_entries
from src.generation.llm_cache import LLMResponseCache
from src.generation.llm_client import OpenAICompatibleLLM
from src.generation.prompt_builder import PROMPT_VERSION
from src.knowledge_graph.neo4j_client import Neo4jClient
from src.knowledge_graph.status import KGCapability, kg_capability
from src.paths import VECTOR_DB_DIR
from src.pipeline.batch_runner import _atomic_write
from src.pipeline.qa_pipeline import QAPipeline, _bootstrap_graph
from src.retrieval.bm25_search import BM25Searcher
from src.retrieval.definition_search import DefinitionSearcher
from src.retrieval.entity_matcher import EntityMatcher
from src.retrieval.index_text import filter_indexable, render_index_text
from src.retrieval.parent import parent_index
from src.retrieval.reranker import BaseReranker, BgeReranker
from src.retrieval.vector_search import VectorSearcher
from src.schemas.answer import AnswerStatus
from src.schemas.retrieval import RetrievalResult

DEFAULT_BENCH = ROOT / "eval/kg_relation_heldout_v1.json"


def _judge_answer(item: dict, answer_result) -> dict:
    status = getattr(answer_result.status, "value", str(answer_result.status))
    answered_val = getattr(AnswerStatus.ANSWERED, "value", str(AnswerStatus.ANSWERED))
    insuff_val = getattr(AnswerStatus.INSUFFICIENT, "value", str(AnswerStatus.INSUFFICIENT))
    error_val = getattr(AnswerStatus.ERROR, "value", str(AnswerStatus.ERROR))
    text = answer_result.answer or ""
    if item.get("expect_refusal"):
        refused_or_denied = (
            status == insuff_val
            or any(
                cue in text
                for cue in ("无法确定", "未提及", "没有", "未在", "并未", "不是", "无证据", "未进行", "未使用")
            )
        )
        return {
            "status": status,
            "answer": text,
            "evidence_ids": list(answer_result.evidence_ids),
            "citation_count": len(answer_result.citations),
            "correct": bool(refused_or_denied and status != error_val),
        }
    terms = list(item.get("required") or [])
    if item["category"] == "cross":
        terms.extend([[p] for p in item["papers"]])
    ok = (
        status == answered_val
        and bool(answer_result.citations)
        and all(any(includes(text, x) for x in group) for group in terms)
    )
    return {
        "status": status,
        "answer": text,
        "evidence_ids": list(answer_result.evidence_ids),
        "citation_count": len(answer_result.citations),
        "correct": bool(ok),
    }


class _MemoReranker(BaseReranker):
    """同一评测进程内对完全相同的 (query, text) 复用确定性 BGE 重排分。"""

    def __init__(self, inner: BaseReranker) -> None:
        self.inner = inner
        self._cache: dict[tuple[str, str], float] = {}

    def score(self, query: str, texts: list[str]) -> list[float]:
        missing = [t for t in texts if (query, t) not in self._cache]
        if missing:
            uniq = list(dict.fromkeys(missing))
            for t, s in zip(uniq, self.inner.score(query, uniq)):
                self._cache[(query, t)] = float(s)
        return [self._cache[(query, t)] for t in texts]


def _build_shared_backbone(config, chunks_version: str):
    children, parents, _ = load_artifacts(chunks_version)
    chunks_by_id = {c.chunk_id: c for c in children}
    indexable = filter_indexable(children)
    index_texts = [render_index_text(c) for c in indexable]
    embedder = build_embedder(config.embedding)
    index_path = VECTOR_DB_DIR / "indexes" / chunks_version / "vector_index.json"
    if not index_path.is_file():
        raise FileNotFoundError(f"缺少向量索引: {index_path}")
    store = InMemoryVectorStore(index_path)
    expected = build_index_manifest(config.embedding.model_dump(), indexable, index_texts)
    if store.manifest != expected or len(store) != len(indexable):
        raise RuntimeError(f"向量索引与 {chunks_version} manifest 不一致")
    reranker = BgeReranker(
        config.retrieval.rerank.model_path,
        max_length=config.retrieval.rerank.max_length,
        batch_size=config.retrieval.rerank.batch_size,
    )
    reranker.load_model()
    memo_reranker = _MemoReranker(reranker)
    def_dir = ROOT / config.retrieval.definition_channel.definitions_dir / chunks_version
    def_entries = load_entries(def_dir, chunks_version, children)
    def_searcher = DefinitionSearcher(
        def_entries,
        chunks_by_id,
        include_metrics=config.retrieval.definition_channel.include_metrics,
    )
    return {
        "chunks_by_id": chunks_by_id,
        "indexable": indexable,
        "vector_searcher": VectorSearcher(embedder, store),
        "bm25_searcher": BM25Searcher(indexable, texts=index_texts),
        "parents": parent_index(parents),
        "reranker": memo_reranker,
        "def_searcher": def_searcher,
    }


def _make_group_pipeline(group_name: str, base_config, shared: dict, llm):
    cfg = base_config.model_copy(deep=True)
    cfg.llm.temperature = 0.0
    cfg.cache.llm_responses_enabled = False
    if group_name == "none":
        cfg.retrieval.definition_channel.enabled = False
        client = Neo4jClient(uri="mock://no-kg", dataset_id=None)
        client.connect()
        matcher = EntityMatcher([])
        mode = "hybrid"
    elif group_name == "v1":
        cfg.retrieval.definition_channel.enabled = False
        cfg.neo4j.dataset_id = "curated_v1"
        cfg.neo4j.curated_dir = "data/graph/curated/v1"
        entities, _, client = _bootstrap_graph(shared["indexable"], cfg)
        if client.is_mock or kg_capability(client) != KGCapability.READY:
            raise RuntimeError("curated_v1 真实图谱未就绪")
        matcher = EntityMatcher(entities)
        mode = "hybrid_kg"
    elif group_name == "v3":
        cfg.retrieval.definition_channel.enabled = True
        cfg.retrieval.definition_channel.use_kg_defined_as = True
        cfg.neo4j.dataset_id = "curated_v3"
        cfg.neo4j.curated_dir = "data/graph/curated/v3"
        entities, _, client = _bootstrap_graph(shared["indexable"], cfg)
        if client.is_mock or kg_capability(client) != KGCapability.READY:
            raise RuntimeError("curated_v3 真实图谱未就绪")
        matcher = EntityMatcher(entities)
        mode = "hybrid_kg"
    else:
        raise ValueError(f"未知组别: {group_name}")

    pipe = QAPipeline(
        settings=cfg,
        vector_searcher=shared["vector_searcher"],
        bm25_searcher=shared["bm25_searcher"],
        entity_matcher=matcher,
        graph_client=client,
        llm=llm,
        definition_searcher=shared["def_searcher"] if cfg.retrieval.definition_channel.enabled else None,
        chunks_by_id=shared["chunks_by_id"],
        parents=shared["parents"],
        cache=LLMResponseCache(enabled=False),
        reranker=shared["reranker"],
    )
    return pipe, mode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench", default=str(DEFAULT_BENCH))
    parser.add_argument("--chunks-version", default="")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--with-answers", action="store_true")
    parser.add_argument("--answer-ids", default="", help="逗号分隔的题号子集，空则全部参与回答")
    parser.add_argument("--groups", nargs="+", choices=("none", "v1", "v3"), default=["none", "v1", "v3"])
    parser.add_argument("--only-selected", action="store_true", help="只运行 answer-ids 指定的试跑题")
    parser.add_argument("--resume", action="store_true", help="在相同实验设置下复用已完成的题目")
    parser.add_argument("--interval-seconds", type=float, default=2.0)
    parser.add_argument("--output", default=str(ROOT / "storage/logs/kg_heldout_v3_eval.json"))
    args = parser.parse_args(argv)
    if args.top_k < 5 or len(set(args.groups)) != len(args.groups):
        parser.error("top-k 至少为 5 且组别不能重复")

    config = load_config()
    chunks_version = args.chunks_version or active_version()
    bench = json.loads(Path(args.bench).read_text(encoding="utf-8"))
    items = bench["items"]
    answer_id_set = (
        {s.strip() for s in args.answer_ids.split(",") if s.strip()}
        if args.answer_ids
        else {it["id"] for it in items}
    )

    if not answer_id_set or answer_id_set - {it["id"] for it in items}:
        parser.error("answer-ids 含未知题号或为空")
    if args.only_selected:
        items = [it for it in items if it["id"] in answer_id_set]
    if args.with_answers and not config.llm.api_key:
        raise RuntimeError("启用 --with-answers 需要有效 LLM_API_KEY")

    llm = OpenAICompatibleLLM(
        api_key=config.llm.api_key,
        base_url=config.llm.base_url,
        model_name=config.llm.model_name,
        thinking=config.llm.thinking,
        reasoning_effort=config.llm.reasoning_effort,
        temperature=0.0,
        max_tokens=config.llm.max_tokens,
        timeout_seconds=config.llm.timeout_seconds,
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report: dict = {
        "benchmark": bench.get("version", Path(args.bench).name),
        "chunks_version": chunks_version,
        "embedding_model": config.embedding.model_name,
        "reranker_enabled": config.retrieval.rerank.enabled,
        "llm_model": config.llm.model_name if args.with_answers else None,
        "reasoning_effort": config.llm.reasoning_effort if args.with_answers else None,
        "thinking": config.llm.thinking if args.with_answers else None,
        "temperature": 0.0,
        "groups": args.groups,
        "benchmark_sha256": hashlib.sha256(Path(args.bench).read_bytes()).hexdigest(),
        "top_k": args.top_k,
        "with_answers": bool(args.with_answers),
        "prompt_version": PROMPT_VERSION,
        "summary": {},
        "results": {},
    }

    previous = {}
    if args.resume and out_path.is_file():
        old = json.loads(out_path.read_text(encoding="utf-8"))
        if any(old.get(k) != val for k, val in report.items()
               if k not in {"results", "summary"}):
            raise ValueError("评测设置变化，拒绝混用已有结果")
        previous = old["results"]
        selected = {item["id"] for item in items}
        if any(row["id"] not in selected for rows in previous.values() for row in rows):
            raise ValueError("续跑不能缩小已有题目范围")
        report["results"] = previous.copy()

    t0 = time.perf_counter()
    shared = _build_shared_backbone(config, chunks_version)
    report["backbone_load_seconds"] = round(time.perf_counter() - t0, 2)
    print(f"Shared backbone loaded ({chunks_version}) in {report['backbone_load_seconds']}s", flush=True)

    for group in args.groups:
        pipe, mode = _make_group_pipeline(group, config, shared, llm)
        done = {r["id"]: r for r in previous.get(group, [])}
        rows_out = report["results"][group] = list(done.values())
        try:
            for item in items:
                prior = done.get(item["id"])
                if prior and (not args.with_answers or item["id"] not in answer_id_set or "qa" in prior):
                    continue
                q = item["question"]
                scope = re.search(r"P\d{3}", q)
                pid = scope.group() if scope else None
                if args.with_answers and item["id"] in answer_id_set:
                    ans = pipe.answer_question(q, mode=mode, top_k=args.top_k, paper_id=pid, bypass_cache=True)
                    children = [RetrievalResult.model_validate(r) for r in ans.retrieval_results]
                    qa_info = _judge_answer(item, ans)
                    trace = pipe.last_answer_trace
                    qa_info.update(runtime=ans.runtime.model_dump(), validation=trace.get("validation"),
                                   elapsed_s=trace["elapsed_seconds"], usage=llm.last_usage,
                                   draft_status=trace.get("draft_status"))
                else:
                    matched_list = pipe.retrieve(q, mode=mode, top_k=args.top_k, paper_id=pid)
                    children = [m.child for m in matched_list]
                    qa_info = None
                if item.get("expect_refusal"):
                    rec = {
                        "id": item["id"],
                        "category": item["category"],
                        "expect_refusal": True,
                        "hit5": None,
                        "hit10": None,
                        "complete5": None,
                        "complete10": None,
                        "graph_count": sum(1 for c in children if c.source_type.value == "graph"),
                        "ids": [c.result_id for c in children],
                    }
                else:
                    m5 = coverage(item, children[:5])
                    m10 = coverage(item, children[:10])
                    rec = {
                        "id": item["id"],
                        "category": item["category"],
                        "expect_refusal": False,
                        "hit5": bool(m5),
                        "hit10": bool(m10),
                        "complete5": len(m5) == len(item["papers"]),
                        "complete10": len(m10) == len(item["papers"]),
                        "matched5": m5,
                        "matched10": m10,
                        "graph_count": sum(1 for c in children if c.source_type.value == "graph"),
                        "ids": [c.result_id for c in children],
                    }

                if group != "none" and pipe.kg_capability != KGCapability.READY:
                    raise RuntimeError(f"{group} 图谱降级，中止以免混用文本结果")
                rec["retrieve_timings"] = pipe.last_retrieve_timings
                if args.top_k < 10:
                    rec["hit10"] = rec["complete10"] = None
                    rec.pop("matched10", None)
                if qa_info is not None:
                    rec["qa"] = qa_info

                if prior:
                    rows_out.remove(prior)
                rows_out.append(rec)
                _atomic_write(out_path, report)
                if qa_info is not None and args.interval_seconds > 0:
                    time.sleep(args.interval_seconds)
                print(
                    f"[{group}] {item['id']} hit5={rec['hit5']} hit10={rec['hit10']} "
                    f"g={rec['graph_count']}"
                    + (f" qa_ok={rec['qa']['correct']}({rec['qa']['status']})" if "qa" in rec else ""),
                    flush=True,
                )
        finally:
            pipe.close()

        order = {item["id"]: i for i, item in enumerate(items)}
        rows_out.sort(key=lambda r: order[r["id"]])
        pos = [r for r in rows_out if not r["expect_refusal"]]
        ref = [r for r in rows_out if r["expect_refusal"]]
        qa_rows = [r for r in rows_out if "qa" in r]
        qa_pos = [r for r in qa_rows if not r["expect_refusal"]]
        qa_ref = [r for r in qa_rows if r["expect_refusal"]]
        h5 = sum(1 for r in pos if r["hit5"])
        h10 = sum(1 for r in pos if r["hit10"])
        c5 = sum(1 for r in pos if r["complete5"])
        c10 = sum(1 for r in pos if r["complete10"])
        report["results"][group] = rows_out
        report["summary"][group] = {
            "positive_questions": len(pos),
            "refusal_questions": len(ref),
            "hit_at_5": h5,
            "hit_at_5_rate": round(h5 / len(pos), 4) if pos else None,
            "wilson95_hit5": wilson_interval(h5, len(pos)) if pos else None,
            "complete_at_5": c5,
            "hit_at_10": h10 if args.top_k >= 10 else None,
            "hit_at_10_rate": round(h10 / len(pos), 4) if pos and args.top_k >= 10 else None,
            "wilson95_hit10": wilson_interval(h10, len(pos)) if pos and args.top_k >= 10 else None,
            "complete_at_10": c10 if args.top_k >= 10 else None,
            "qa_evaluated": len(qa_rows),
            "qa_correct": sum(1 for r in qa_rows if r["qa"]["correct"]) if qa_rows else None,
            "qa_positive_correct": sum(1 for r in qa_pos if r["qa"]["correct"]) if qa_pos else None,
            "qa_refusal_correct": sum(1 for r in qa_ref if r["qa"]["correct"]) if qa_ref else None,
            "qa_errors": sum(1 for r in qa_rows if r["qa"]["status"] == "error") if qa_rows else None,
        }
        _atomic_write(out_path, report)
        print(f"=== SUMMARY [{group}] === {report['summary'][group]}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
