"""对固定 gold 快照比较 BM25、向量、Hybrid 与 Hybrid+reranker。"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.chunking.store import active_version
from src.config.settings import load_config
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.bm25_search import bm25_search
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.reranker import BgeReranker, rerank_results
from src.retrieval.vector_search import vector_search
from src.paths import vector_index_path

GOLD_DIR = ROOT / "data" / "evaluation"
OUT_DIR = GOLD_DIR / "baselines"
TOP_K = 30


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _tasks(names: list[str]) -> list[dict]:
    tasks: list[dict] = []
    sources = {
        "dev": (GOLD_DIR / "s24_gold.json", "probes"),
        "heldout": (GOLD_DIR / "s29_heldout.json", "probes"),
    }
    for name in names:
        path, key = sources[name] if name in sources else (GOLD_DIR / "s29_eval19_v2.json", "tasks")
        data = json.loads(path.read_text(encoding="utf-8"))
        records = data[key]
        for row in records:
            tasks.append({
                "set": name,
                "paper_id": data.get("paper_id", row.get("paper_id")),
                "id": row.get("probe_id", f"{row.get('paper_id')}:{row.get('field')}"),
                "question": row["question"],
                "gold": list(row["gold_chunk_ids"]),
            })
    return tasks


def _metrics(ids: list[str], gold: list[str]) -> dict:
    g = set(gold)
    hit5, hit10 = len(g & set(ids[:5])), len(g & set(ids[:10]))
    first = next((i + 1 for i, item in enumerate(ids) if item in g), None)
    dcg = sum(1 / math.log2(i + 2) for i, item in enumerate(ids[:10]) if item in g)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(g), 10)))
    return {
        "recall_at_5": [hit5, len(g)],
        "recall_at_10": [hit10, len(g)],
        "mrr": 1 / first if first else 0.0,
        "ndcg_at_10": dcg / ideal if ideal else 0.0,
        "first_gold_rank": first,
        "gold_ranks": {item: ids.index(item) + 1 if item in ids else None for item in gold},
    }


def _search(runtime, task: dict, mode: str, reranker=None) -> list:
    question = expand_query_for_retrieval(task["question"])
    if mode == "bm25":
        return bm25_search(question, TOP_K, searcher=runtime.bm25_searcher, paper_id=task["paper_id"])
    if mode == "vector":
        return vector_search(question, TOP_K, searcher=runtime.vector_searcher, paper_id=task["paper_id"])
    items = [matched.child for matched in runtime._retrieve(task["question"], "hybrid", TOP_K, paper_id=task["paper_id"])]
    if mode == "hybrid_rerank":
        items = rerank_results(question, items, reranker)
    return items[:TOP_K]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sets", default="dev,heldout,19", help="dev,heldout,19")
    parser.add_argument("--output", default="", help="输出 JSON 路径；默认 data/evaluation/baselines/<timestamp>.json")
    parser.add_argument("--resume", action="store_true", help="从指定输出文件续跑；输入快照不一致时拒绝")
    args = parser.parse_args()
    sets = [part.strip() for part in args.sets.split(",") if part.strip()]
    unknown = set(sets) - {"dev", "heldout", "19"}
    if unknown:
        parser.error(f"未知数据集: {sorted(unknown)}")
    tasks = _tasks(sets)
    settings = load_config()
    # 先加载一次真实检索运行时但关闭自动 rerank，方便比较纯 Hybrid 和重排结果。
    settings = settings.model_copy(update={
        "retrieval": settings.retrieval.model_copy(update={
            "rerank": settings.retrieval.rerank.model_copy(update={"enabled": False})
        })
    })
    started = time.perf_counter()
    runtime = build_runtime(settings, llm=MockLLM())
    runtime_load_s = time.perf_counter() - started
    reranker = BgeReranker(
        load_config().retrieval.rerank.model_path,
        max_length=load_config().retrieval.rerank.max_length,
        batch_size=load_config().retrieval.rerank.batch_size,
    )
    reranker.load_model()
    gold_paths = [GOLD_DIR / "s24_gold.json", GOLD_DIR / "s29_heldout.json", GOLD_DIR / "s29_eval19_v2.json"]
    target = Path(args.output) if args.output else OUT_DIR / f"retrieval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    if not target.is_absolute():
        target = ROOT / target
    gold_hashes = {p.name: _sha(p) for p in gold_paths if p.is_file()}
    index_path = vector_index_path()
    data = {
        "schema": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "chunk_version": active_version(),
        "embedding_model": settings.embedding.model_name,
        "reranker_model": "BAAI/bge-reranker-v2-m3",
        "gold_sha256": gold_hashes,
        "index_sha256": _sha(index_path) if index_path and index_path.is_file() else None,
        "sets": sets,
        "runtime_load_seconds": round(runtime_load_s, 3),
        "top_k": TOP_K,
        "rows": [],
    }
    if args.resume and target.is_file():
        previous = json.loads(target.read_text(encoding="utf-8"))
        for key in ("chunk_version", "gold_sha256", "index_sha256", "embedding_model", "reranker_model"):
            if previous.get(key) != data.get(key):
                parser.error(f"--resume 输入不匹配: {key}")
        if previous.get("sets") != sets:
            parser.error("--resume 的 --sets 必须与原报告一致")
        data["rows"] = previous.get("rows", [])
    completed = {(row["set"], row["id"], row["mode"]) for row in data["rows"]}
    modes = ("bm25", "vector", "hybrid", "hybrid_rerank")
    for task in tasks:
        for mode in modes:
            if (task["set"], task["id"], mode) in completed:
                continue
            t0 = time.perf_counter()
            results = _search(runtime, task, mode, reranker)
            elapsed = time.perf_counter() - t0
            ids = [item.chunk_id for item in results if item.chunk_id]
            row = {
                "set": task["set"], "id": task["id"], "paper_id": task["paper_id"],
                "mode": mode, "question": task["question"], "gold_chunk_ids": task["gold"],
                **_metrics(ids, task["gold"]), "elapsed_seconds": round(elapsed, 4),
                "top30": [{"rank": i + 1, "chunk_id": item.chunk_id,
                           "score": item.score, "source": item.source_type.value,
                           "retrieval_paths": item.metadata.get("retrieval_paths", []),
                           "rerank_score": item.metadata.get("rerank_score")}
                          for i, item in enumerate(results) if item.chunk_id],
            }
            data["rows"].append(row)
            completed.add((task["set"], task["id"], mode))
            _save(target, data)
            print(f"{task['set']}:{task['id']} {mode} rank={row['first_gold_rank']} {elapsed:.2f}s", flush=True)

    summaries = {}
    for set_name in sets:
        summaries[set_name] = {}
        for mode in modes:
            rows = [r for r in data["rows"] if r["set"] == set_name and r["mode"] == mode]
            n = len(rows)
            if not n:
                continue
            summaries[set_name][mode] = {
                "queries": n,
                "recall_at_5": [sum(r["recall_at_5"][0] for r in rows), sum(r["recall_at_5"][1] for r in rows)],
                "recall_at_10": [sum(r["recall_at_10"][0] for r in rows), sum(r["recall_at_10"][1] for r in rows)],
                "mrr": round(sum(r["mrr"] for r in rows) / n, 4),
                "ndcg_at_10": round(sum(r["ndcg_at_10"] for r in rows) / n, 4),
                "mean_latency_seconds": round(sum(r["elapsed_seconds"] for r in rows) / n, 4),
            }
    data["summary"] = summaries
    _save(target, data)
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    print(f"report={target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
