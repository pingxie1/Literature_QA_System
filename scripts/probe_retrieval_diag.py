"""S24+ 检索诊断：通道名次、候选池、重排、要点覆盖率、candidate_k 扫描。

只跑检索与本地 rerank，不调用在线 LLM。输出写入 data/evaluation/。
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.fusion.rank_fusion import rrf_fusion
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.bm25_search import bm25_search
from src.retrieval.reranker import rerank_results
from src.retrieval.vector_search import vector_search
from src.schemas.retrieval import RetrievalResult

GOLD_PATH = ROOT / "data" / "evaluation" / "s24_gold.json"
OUT_DIR = ROOT / "data" / "evaluation"

# 英文对照题：与中文题同金标，仅改提问语言
EN_QUESTIONS: dict[str, str] = {
    "Q1": "What retriever and generator does RAG use?",
    "Q2": "How does RAG feed retrieved documents into the generator?",
    "Q3": "On which open-domain QA datasets is RAG evaluated?",
    "Q4": "What evaluation metrics does RAG use for open-domain QA and FEVER?",
    "Q5": "When answers cannot be extracted from retrieved documents, what accuracy does RAG achieve on NQ?",
}


@dataclass(frozen=True)
class ProbeCase:
    case_id: str
    probe_id: str
    variant: str
    question: str
    paper_id: str
    gold_chunk_ids: list[str]
    gold_facts: list[str]
    not_in_index: list[str]
    supporting_chunk_ids: list[str]


def _section_of(item: RetrievalResult) -> str:
    metadata = item.metadata or {}
    path = metadata.get("section_path") or []
    if path:
        return " > ".join(str(x) for x in path)
    return str(metadata.get("section") or "")


def _rank_map(results: list[RetrievalResult], limit: int | None = None) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, item in enumerate(results[:limit] if limit else results, start=1):
        cid = item.chunk_id
        if cid and cid not in out:
            out[cid] = i
    return out


def _gold_status(
    gold_ids: list[str],
    not_in_index: set[str],
    ranks: dict[str, int],
    *,
    beyond_label: str,
) -> dict[str, dict[str, Any]]:
    status: dict[str, dict[str, Any]] = {}
    for gid in gold_ids:
        if gid in not_in_index:
            status[gid] = {"rank": None, "status": "not_in_index"}
        elif gid in ranks:
            status[gid] = {"rank": ranks[gid], "status": "hit"}
        else:
            status[gid] = {"rank": None, "status": beyond_label}
    return status


def _fact_coverage(texts: list[str], facts: list[str]) -> dict[str, Any]:
    joined = "\n".join(texts).casefold()
    hits = []
    misses = []
    for fact in facts:
        ok = fact.casefold() in joined
        (hits if ok else misses).append(fact)
    return {
        "numer": len(hits),
        "denom": len(facts),
        "value": (len(hits) / len(facts)) if facts else 0.0,
        "hits": hits,
        "misses": misses,
    }


def _recall(top_ids: list[str], gold_ids: list[str]) -> dict[str, Any]:
    gold = set(gold_ids)
    hit = len(gold.intersection(top_ids))
    return {
        "numer": hit,
        "denom": len(gold_ids),
        "value": (hit / len(gold_ids)) if gold_ids else 0.0,
        "hit_ids": sorted(gold.intersection(top_ids)),
    }


def load_cases(gold: dict[str, Any]) -> list[ProbeCase]:
    cases: list[ProbeCase] = []
    for probe in gold["probes"]:
        pid = probe["probe_id"]
        paper_id = gold["paper_id"]
        gold_ids = list(probe["gold_chunk_ids"])
        facts = list(probe.get("gold_facts") or [])
        not_in = list(probe.get("not_in_index") or [])
        supporting = list(probe.get("supporting_chunk_ids") or [])
        cases.append(
            ProbeCase(
                case_id=f"{pid}:zh",
                probe_id=pid,
                variant="zh",
                question=probe["question"],
                paper_id=paper_id,
                gold_chunk_ids=gold_ids,
                gold_facts=facts,
                not_in_index=not_in,
                supporting_chunk_ids=supporting,
            )
        )
        # 手工补英文术语：把 gold_facts 拼到原问题后
        if facts:
            term_q = probe["question"] + " " + " ".join(facts)
            cases.append(
                ProbeCase(
                    case_id=f"{pid}:zh_terms",
                    probe_id=pid,
                    variant="zh_terms",
                    question=term_q,
                    paper_id=paper_id,
                    gold_chunk_ids=gold_ids,
                    gold_facts=facts,
                    not_in_index=not_in,
                    supporting_chunk_ids=supporting,
                )
            )
        en = EN_QUESTIONS.get(pid)
        if en:
            cases.append(
                ProbeCase(
                    case_id=f"{pid}:en",
                    probe_id=pid,
                    variant="en",
                    question=en,
                    paper_id=paper_id,
                    gold_chunk_ids=gold_ids,
                    gold_facts=facts,
                    not_in_index=not_in,
                    supporting_chunk_ids=supporting,
                )
            )
    return cases


def diagnose_case(
    runtime,
    case: ProbeCase,
    *,
    candidate_ks: list[int],
    channel_k: int,
    top_k: int,
    do_rerank: bool,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    vector_hits = vector_search(
        case.question,
        channel_k,
        searcher=runtime.vector_searcher,
        paper_id=case.paper_id,
    )
    bm25_hits = bm25_search(
        case.question,
        channel_k,
        searcher=runtime.bm25_searcher,
        paper_id=case.paper_id,
    )
    channel_s = time.perf_counter() - t0
    vector_ranks = _rank_map(vector_hits)
    bm25_ranks = _rank_map(bm25_hits)
    not_in = set(case.not_in_index)

    by_k: dict[str, Any] = {}
    for ck in candidate_ks:
        t1 = time.perf_counter()
        v_top = vector_hits[:ck]
        b_top = bm25_hits[:ck]
        fused = rrf_fusion([v_top, b_top], k=runtime.settings.retrieval.rrf_k)
        fused = [item for item in fused if item.paper_id == case.paper_id]
        # 与管线一致：deduplicate_results
        from src.fusion.deduplicator import deduplicate_results

        pool = deduplicate_results(fused)
        pool_ids = [item.chunk_id for item in pool if item.chunk_id]
        pool_ranks = _rank_map(pool)

        reranked = pool
        rerank_s = 0.0
        if do_rerank:
            assert runtime.reranker is not None
            t2 = time.perf_counter()
            reranked = rerank_results(case.question, pool, runtime.reranker)
            rerank_s = time.perf_counter() - t2
        top = reranked[:top_k]
        top_ids = [item.chunk_id for item in top if item.chunk_id]
        top_texts = [item.content or "" for item in top]
        rerank_ranks = _rank_map(reranked)

        elapsed = time.perf_counter() - t1
        by_k[str(ck)] = {
            "candidate_k": ck,
            "pool_size": len(pool),
            "pool_ids": pool_ids,
            "gold_vector_rank": _gold_status(
                case.gold_chunk_ids, not_in, vector_ranks, beyond_label=f"miss_beyond_{channel_k}"
            ),
            "gold_bm25_rank": _gold_status(
                case.gold_chunk_ids, not_in, bm25_ranks, beyond_label=f"miss_beyond_{channel_k}"
            ),
            "gold_pool_rank": _gold_status(
                case.gold_chunk_ids, not_in, pool_ranks, beyond_label="miss_not_in_pool"
            ),
            "gold_rerank_rank": _gold_status(
                case.gold_chunk_ids, not_in, rerank_ranks, beyond_label="miss_after_rerank_or_absent"
            ),
            "top5": [
                {
                    "rank": i,
                    "chunk_id": item.chunk_id,
                    "section": _section_of(item),
                    "score": float(item.score) if item.score is not None else None,
                }
                for i, item in enumerate(top, start=1)
            ],
            "recall_at_5": _recall(top_ids, case.gold_chunk_ids),
            "fact_coverage_top5": _fact_coverage(top_texts, case.gold_facts),
            "elapsed_s": elapsed,
            "rerank_s": rerank_s,
        }

    return {
        "case_id": case.case_id,
        "probe_id": case.probe_id,
        "variant": case.variant,
        "question": case.question,
        "paper_id": case.paper_id,
        "gold_chunk_ids": case.gold_chunk_ids,
        "gold_facts": case.gold_facts,
        "channel_k": channel_k,
        "channel_elapsed_s": channel_s,
        "by_candidate_k": by_k,
    }


def aggregate_zh(rows: list[dict[str, Any]], candidate_k: int) -> dict[str, Any]:
    """只汇总 variant=zh 的金标 Recall@5 与要点覆盖。"""
    zh = [r for r in rows if r["variant"] == "zh"]
    numer = denom = 0
    fact_n = fact_d = 0
    per = []
    for r in zh:
        cell = r["by_candidate_k"][str(candidate_k)]
        rc = cell["recall_at_5"]
        fc = cell["fact_coverage_top5"]
        numer += rc["numer"]
        denom += rc["denom"]
        fact_n += fc["numer"]
        fact_d += fc["denom"]
        per.append(
            {
                "probe_id": r["probe_id"],
                "recall_at_5": rc,
                "fact_coverage_top5": fc,
                "pool_size": cell["pool_size"],
                "elapsed_s": cell["elapsed_s"],
                "rerank_s": cell["rerank_s"],
            }
        )
    return {
        "candidate_k": candidate_k,
        "gold_recall_at_5": {
            "numer": numer,
            "denom": denom,
            "value": (numer / denom) if denom else 0.0,
        },
        "fact_coverage": {
            "numer": fact_n,
            "denom": fact_d,
            "value": (fact_n / fact_d) if fact_d else 0.0,
        },
        "per_probe": per,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="检索诊断（不调用在线 LLM）")
    parser.add_argument("--candidate-ks", default="30,60,80")
    parser.add_argument("--channel-k", type=int, default=200)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--variants", default="zh,zh_terms,en", help="逗号分隔: zh,zh_terms,en")
    parser.add_argument("--out", default=str(OUT_DIR / "s24_retrieval_diag.json"))
    parser.add_argument("--no-rerank", action="store_true")
    args = parser.parse_args()

    candidate_ks = [int(x) for x in args.candidate_ks.split(",") if x.strip()]
    want_variants = {x.strip() for x in args.variants.split(",") if x.strip()}

    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    cases = [c for c in load_cases(gold) if c.variant in want_variants]

    settings = load_config()
    # 诊断时强制打开 rerank 配置（除非 --no-rerank）；candidate_k 由本脚本按扫描值模拟
    if not args.no_rerank:
        settings.retrieval.rerank.enabled = True
    else:
        settings.retrieval.rerank.enabled = False

    t_load = time.perf_counter()
    runtime = build_runtime(settings=settings, llm=MockLLM())
    load_s = time.perf_counter() - t_load

    active = (ROOT / "data" / "chunks" / "ACTIVE").read_text(encoding="utf-8").strip()
    rows = []
    for i, case in enumerate(cases, start=1):
        print(f"[{i}/{len(cases)}] {case.case_id} ...", flush=True)
        row = diagnose_case(
            runtime,
            case,
            candidate_ks=candidate_ks,
            channel_k=args.channel_k,
            top_k=args.top_k,
            do_rerank=not args.no_rerank,
        )
        rows.append(row)
        # 简短进度
        for ck in candidate_ks:
            cell = row["by_candidate_k"][str(ck)]
            rc = cell["recall_at_5"]
            fc = cell["fact_coverage_top5"]
            print(
                f"  k={ck} pool={cell['pool_size']} R@5={rc['numer']}/{rc['denom']} "
                f"facts={fc['numer']}/{fc['denom']} rerank_s={cell['rerank_s']:.1f}",
                flush=True,
            )

    summaries = [aggregate_zh(rows, ck) for ck in candidate_ks]
    out = {
        "baseline_on": f"{active}+bge-m3+diag",
        "active_chunks": active,
        "rerank_enabled": not args.no_rerank,
        "channel_k": args.channel_k,
        "candidate_ks": candidate_ks,
        "load_s": load_s,
        "summaries_zh": summaries,
        "rows": rows,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== ZH summaries ===", flush=True)
    for s in summaries:
        g = s["gold_recall_at_5"]
        f = s["fact_coverage"]
        print(
            f"candidate_k={s['candidate_k']}: gold_R@5={g['numer']}/{g['denom']} "
            f"facts={f['numer']}/{f['denom']}",
            flush=True,
        )
    print(f"wrote {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
