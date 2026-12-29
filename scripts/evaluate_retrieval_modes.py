"""对冻结 gold 评测集比较 BM25、向量、Hybrid 与 Hybrid+reranker。

支持 global（跨 19 篇，默认）与 paper（限定题目所属论文）两种检索范围；
输出 JSON 报告与 CSV 汇总（均不含论文正文），包含配对 bootstrap 95% 置信区间、
Wilson 区间、按论文分层结果与可复现元数据，并支持 --resume 断点续跑。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import platform
import random
import subprocess
import sys
import time
from datetime import datetime, timezone
from importlib import metadata as importlib_metadata
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.chunking.store import active_version
from src.config.settings import load_config
from src.generation.llm_client import MockLLM
from src.embedding.vector_store import snapshot_paths
from src.paths import vector_index_path
from src.pipeline.qa_pipeline import build_runtime

EVAL_DIR = ROOT / "eval"
OUT_DIR = EVAL_DIR / "baselines"
MODELS_MANIFEST = ROOT / "models" / "MANIFEST.sha256"
TOP_K = 30
SCHEMA = 2
BOOTSTRAP_SAMPLES = 10000
BOOTSTRAP_SEED = 20261216
Z_95 = 1.959963984540054
METRIC_MODES = ("bm25", "vector", "hybrid", "hybrid_rerank")
SET_NAMES = ("dev", "heldout", "all")


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _git_state() -> dict:
    def _run(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    head = _run("rev-parse", "HEAD")
    status = _run("status", "--porcelain", "--untracked-files=no")
    return {"git_head": head, "git_dirty": bool(status) if status is not None else None}


def _package_version(name: str) -> str | None:
    try:
        return importlib_metadata.version(name)
    except importlib_metadata.PackageNotFoundError:
        return None


def _config_digest(settings) -> str:
    redacted = settings.redacted()
    # 绝对路径不参与身份，保证换目录重跑得到同一配置哈希。
    redacted.pop("project_root", None)
    return _sha_bytes(
        json.dumps(redacted, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )


def _load_eval() -> tuple[list[dict], dict, dict]:
    gold_path = EVAL_DIR / "gold.json"
    splits_path = EVAL_DIR / "splits.json"
    if not gold_path.is_file() or not splits_path.is_file():
        raise SystemExit("缺少 eval/gold.json 或 eval/splits.json，请先运行 scripts/convert_gold_to_eval.py")
    gold_raw = gold_path.read_bytes()
    splits_raw = splits_path.read_bytes()
    gold = json.loads(gold_raw.decode("utf-8"))
    splits = json.loads(splits_raw.decode("utf-8"))
    sources = {
        "eval_gold_sha256": _sha_bytes(gold_raw),
        "eval_splits_sha256": _sha_bytes(splits_raw),
        "gold_sha256": splits.get("gold_sha256"),
    }
    return gold["items"], splits, sources


def _tasks(items: list[dict], names: list[str]) -> list[dict]:
    tasks: list[dict] = []
    for name in names:
        for item in items:
            if name == "all" or item["split"] == name:
                tasks.append(
                    {
                        "set": name,
                        "id": item["id"],
                        "paper_id": item["paper_id"],
                        "question": item["question"],
                        "gold": list(item["gold_chunk_ids"]),
                        "verified": bool(item.get("verified")),
                        "origin": item.get("origin"),
                    }
                )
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


def _search(runtime, task: dict, mode: str, scope: str) -> tuple[list, dict]:
    paper_id = task["paper_id"] if scope == "paper" else None
    if mode == "bm25":
        matched = runtime.retrieve(task["question"], "bm25", TOP_K, paper_id=paper_id, rerank=False)
    elif mode == "vector":
        matched = runtime.retrieve(task["question"], "vector", TOP_K, paper_id=paper_id, rerank=False)
    elif mode == "hybrid":
        matched = runtime.retrieve(task["question"], "hybrid", TOP_K, paper_id=paper_id, rerank=False)
    elif mode == "hybrid_rerank":
        matched = runtime.retrieve(task["question"], "hybrid", TOP_K, paper_id=paper_id, rerank=True)
    else:
        raise ValueError(f"未知 mode: {mode}")
    timings = dict(getattr(runtime, "last_retrieve_timings", {}) or {})
    return [item.child for item in matched], timings


def wilson_interval(successes: int, total: int, z: float = Z_95) -> list[float] | None:
    if total <= 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def _quantile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    position = q * (len(sorted_values) - 1)
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return sorted_values[low]
    weight = position - low
    return sorted_values[low] * (1 - weight) + sorted_values[high] * weight


def bootstrap_mean_ci(values: list[float], seed: int) -> dict | None:
    if not values:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(BOOTSTRAP_SAMPLES):
        total = 0.0
        for _ in range(n):
            total += values[rng.randrange(n)]
        means.append(total / n)
    means.sort()
    return {
        "mean": round(sum(values) / n, 4),
        "ci95": [round(_quantile(means, 0.025), 4), round(_quantile(means, 0.975), 4)],
    }


def _row_values(rows: list[dict], metric: str) -> list[float]:
    if metric in {"recall_at_5_macro", "recall_at_10_macro"}:
        key = "recall_at_5" if metric.startswith("recall_at_5") else "recall_at_10"
        return [
            (row[key][0] / row[key][1]) if row[key][1] else 0.0
            for row in rows
        ]
    return [float(row[metric]) for row in rows]


def paired_bootstrap(
    rows_a: list[dict],
    rows_b: list[dict],
    metrics: tuple[str, ...] = ("recall_at_5_macro", "recall_at_10_macro", "mrr", "ndcg_at_10"),
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    by_id_a = {row["id"]: row for row in rows_a}
    by_id_b = {row["id"]: row for row in rows_b}
    common = sorted(set(by_id_a) & set(by_id_b))
    result: dict[str, dict] = {}
    if not common:
        return result
    for offset, metric in enumerate(metrics):
        a_values = _row_values([by_id_a[i] for i in common], metric)
        b_values = _row_values([by_id_b[i] for i in common], metric)
        deltas = [a - b for a, b in zip(a_values, b_values)]
        rng = random.Random(seed + offset)
        n = len(deltas)
        means = []
        for _ in range(BOOTSTRAP_SAMPLES):
            total = 0.0
            for _ in range(n):
                total += deltas[rng.randrange(n)]
            means.append(total / n)
        means.sort()
        result[metric] = {
            "delta_mean": round(sum(deltas) / n, 4),
            "ci95": [round(_quantile(means, 0.025), 4), round(_quantile(means, 0.975), 4)],
            "p_delta_positive": round(
                sum(1 for value in means if value > 0) / len(means), 4
            ),
            "queries": n,
        }
    return result


def _latency_summary(rows: list[dict]) -> tuple[float, dict[str, float]]:
    n = len(rows)
    if not n:
        return 0.0, {}
    keys = ("embed", "vector_search", "bm25", "graph", "fuse", "rerank", "parent_expand", "total")
    breakdown = {
        key: round(
            sum(float(row.get("timings", {}).get(key, 0.0)) for row in rows) / n, 6
        )
        for key in keys
    }
    mean_latency = round(sum(float(row["elapsed_seconds"]) for row in rows) / n, 4)
    return mean_latency, breakdown


def summarize_rows(rows: list[dict], seed: int) -> dict:
    by_mode: dict[str, list[dict]] = {}
    for row in rows:
        by_mode.setdefault(row["mode"], []).append(row)
    summary: dict = {}
    for mode, mode_rows in by_mode.items():
        n = len(mode_rows)
        sums = {
            key: [sum(r[key][0] for r in mode_rows), sum(r[key][1] for r in mode_rows)]
            for key in ("recall_at_5", "recall_at_10")
        }
        mean_latency, breakdown = _latency_summary(mode_rows)
        entry: dict = {
            "queries": n,
            "recall_at_5": sums["recall_at_5"],
            "recall_at_5_rate": round(sums["recall_at_5"][0] / sums["recall_at_5"][1], 4)
            if sums["recall_at_5"][1]
            else None,
            "recall_at_10": sums["recall_at_10"],
            "recall_at_10_rate": round(sums["recall_at_10"][0] / sums["recall_at_10"][1], 4)
            if sums["recall_at_10"][1]
            else None,
            "recall_at_5_wilson95": wilson_interval(*sums["recall_at_5"]),
            "recall_at_10_wilson95": wilson_interval(*sums["recall_at_10"]),
            "mrr": round(sum(r["mrr"] for r in mode_rows) / n, 4),
            "ndcg_at_10": round(sum(r["ndcg_at_10"] for r in mode_rows) / n, 4),
            "mean_latency_seconds": mean_latency,
            "latency_breakdown_seconds": breakdown,
            "bootstrap_ci95": {
                "recall_at_5_macro": bootstrap_mean_ci(
                    _row_values(mode_rows, "recall_at_5_macro"), seed + 1
                ),
                "recall_at_10_macro": bootstrap_mean_ci(
                    _row_values(mode_rows, "recall_at_10_macro"), seed + 2
                ),
                "mrr": bootstrap_mean_ci(_row_values(mode_rows, "mrr"), seed + 3),
                "ndcg_at_10": bootstrap_mean_ci(
                    _row_values(mode_rows, "ndcg_at_10"), seed + 4
                ),
            },
        }
        summary[mode] = entry
    return summary


def _by_paper(rows: list[dict]) -> dict:
    result: dict = {}
    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        grouped.setdefault((row["paper_id"], row["mode"]), []).append(row)
    for (paper_id, mode), mode_rows in sorted(grouped.items()):
        n = len(mode_rows)
        hit5 = sum(r["recall_at_5"][0] for r in mode_rows)
        total5 = sum(r["recall_at_5"][1] for r in mode_rows)
        hit10 = sum(r["recall_at_10"][0] for r in mode_rows)
        total10 = sum(r["recall_at_10"][1] for r in mode_rows)
        mean_latency, breakdown = _latency_summary(mode_rows)
        result.setdefault(paper_id, {})[mode] = {
            "queries": n,
            "recall_at_5": [hit5, total5],
            "recall_at_5_wilson95": wilson_interval(hit5, total5),
            "recall_at_10": [hit10, total10],
            "recall_at_10_wilson95": wilson_interval(hit10, total10),
            "mrr": round(sum(r["mrr"] for r in mode_rows) / n, 4),
            "ndcg_at_10": round(sum(r["ndcg_at_10"] for r in mode_rows) / n, 4),
            "mean_latency_seconds": mean_latency,
            "latency_breakdown_seconds": breakdown,
        }
    return result


def _csv_rows(
    scope: str,
    sets: list[str],
    modes: list[str],
    summary_all: dict,
    summary_verified: dict,
) -> list[dict]:
    rows: list[dict] = []
    for label, summary in (("all", summary_all), ("verified", summary_verified)):
        for set_name in sets:
            for mode in modes:
                entry = (summary.get(set_name) or {}).get(mode)
                if not entry:
                    continue
                ci = entry.get("bootstrap_ci95") or {}
                breakdown = entry.get("latency_breakdown_seconds") or {}
                rows.append(
                    {
                        "scope": scope,
                        "verified_scope": label,
                        "set": set_name,
                        "mode": mode,
                        "queries": entry.get("queries", 0),
                        "recall_at_5_hits": entry.get("recall_at_5", [None, None])[0],
                        "recall_at_5_total": entry.get("recall_at_5", [None, None])[1],
                        "recall_at_5_rate": entry.get("recall_at_5_rate"),
                        "recall_at_5_wilson_low": (entry.get("recall_at_5_wilson95") or [None, None])[0],
                        "recall_at_5_wilson_high": (entry.get("recall_at_5_wilson95") or [None, None])[1],
                        "recall_at_10_hits": entry.get("recall_at_10", [None, None])[0],
                        "recall_at_10_total": entry.get("recall_at_10", [None, None])[1],
                        "recall_at_10_rate": entry.get("recall_at_10_rate"),
                        "recall_at_10_wilson_low": (entry.get("recall_at_10_wilson95") or [None, None])[0],
                        "recall_at_10_wilson_high": (entry.get("recall_at_10_wilson95") or [None, None])[1],
                        "mrr": entry.get("mrr"),
                        "mrr_ci_low": (ci.get("mrr") or {}).get("ci95", [None, None])[0],
                        "mrr_ci_high": (ci.get("mrr") or {}).get("ci95", [None, None])[1],
                        "ndcg_at_10": entry.get("ndcg_at_10"),
                        "ndcg_at_10_ci_low": (ci.get("ndcg_at_10") or {}).get("ci95", [None, None])[0],
                        "ndcg_at_10_ci_high": (ci.get("ndcg_at_10") or {}).get("ci95", [None, None])[1],
                        "mean_latency_seconds": entry.get("mean_latency_seconds"),
                        "embed_seconds": breakdown.get("embed"),
                        "vector_search_seconds": breakdown.get("vector_search"),
                        "bm25_seconds": breakdown.get("bm25"),
                        "fuse_seconds": breakdown.get("fuse"),
                        "rerank_seconds": breakdown.get("rerank"),
                    }
                )
    return rows


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(buffer.getvalue(), encoding="utf-8")
    temp.replace(path)


def _summaries_for_rows(
    rows: list[dict], sets: list[str], modes: list[str], seed: int
) -> tuple[dict, dict, dict]:
    all_rows = [r for r in rows if r.get("set") in sets and r.get("mode") in modes]
    verified_rows = [r for r in all_rows if r.get("verified")]
    summary_all: dict = {}
    summary_verified: dict = {}
    for set_name in sets:
        set_rows = [r for r in all_rows if r["set"] == set_name]
        summary_all[set_name] = summarize_rows(set_rows, seed + 10)
        verified_set_rows = [r for r in verified_rows if r["set"] == set_name]
        if verified_set_rows:
            summary_verified[set_name] = summarize_rows(verified_set_rows, seed + 20)
        else:
            summary_verified[set_name] = {
                mode: {"queries": 0, "note": "没有 verified 题（见 scripts/export_gold_review.py）"}
                for mode in modes
            }
    return summary_all, summary_verified, _by_paper(all_rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sets", default="dev,heldout", help="dev,heldout,all 的逗号组合")
    parser.add_argument(
        "--scope",
        choices=("global", "paper"),
        default="global",
        help="global=跨 19 篇检索（默认）；paper=限定题目所属论文",
    )
    parser.add_argument(
        "--modes",
        default=",".join(METRIC_MODES),
        help=f"逗号组合，可选 {','.join(METRIC_MODES)}",
    )
    parser.add_argument("--output", default="", help="输出 JSON 路径；默认 eval/baselines/")
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="JSON 只写元数据与汇总（不含逐题 rows/top30）；完整明细写到 storage/logs/<name>.full.json",
    )
    parser.add_argument(
        "--task-ids",
        default="",
        help="逗号分隔的题目 ID（仅用于小样本冒烟测试；正式评测留空）",
    )
    parser.add_argument("--resume", action="store_true", help="从已有输出续跑；输入快照不一致时拒绝")
    args = parser.parse_args()

    sets = [part.strip() for part in args.sets.split(",") if part.strip()]
    unknown = set(sets) - set(SET_NAMES)
    if unknown:
        parser.error(f"未知数据集: {sorted(unknown)}")
    modes = [part.strip() for part in args.modes.split(",") if part.strip()]
    unknown_modes = set(modes) - set(METRIC_MODES)
    if unknown_modes:
        parser.error(f"未知 modes: {sorted(unknown_modes)}")
    if not sets or not modes:
        parser.error("--sets 与 --modes 不能为空")
    if args.summary_only and args.resume:
        parser.error("--summary-only 不保留逐题 rows，不能与 --resume 同时使用")

    items, splits, source_hashes = _load_eval()
    tasks = _tasks(items, sets)
    task_ids = [part.strip() for part in args.task_ids.split(",") if part.strip()]
    if task_ids:
        known_ids = {item["id"] for item in items}
        unknown_ids = set(task_ids) - known_ids
        if unknown_ids:
            parser.error(f"未知题目 ID: {sorted(unknown_ids)}")
        tasks = [task for task in tasks if task["id"] in set(task_ids)]
        if not tasks:
            parser.error("--task-ids 过滤后没有题目")
    settings = load_config()
    if "hybrid_rerank" in modes and not settings.retrieval.rerank.enabled:
        parser.error("请求 hybrid_rerank 但 config.yaml 中 retrieval.rerank.enabled=false")

    started = time.perf_counter()
    runtime = build_runtime(settings, llm=MockLLM())
    runtime_load_s = time.perf_counter() - started
    reranker = runtime.reranker
    if "hybrid_rerank" in modes and reranker is None:
        raise SystemExit("请求 hybrid_rerank 但运行时未加载重排器")

    target = (
        Path(args.output)
        if args.output
        else OUT_DIR / f"retrieval_{args.scope}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    if not target.is_absolute():
        target = ROOT / target
    csv_path = target.with_suffix(".csv")
    # summary-only 时逐题明细（rows/top30）仍逐行落盘到被忽略的 storage/logs；
    # eval/baselines 里的 JSON 只保留元数据、汇总、置信区间与分论文结果。
    full_target = target
    if args.summary_only:
        full_target = ROOT / "storage" / "logs" / f"{target.stem}.full.json"

    index_path = vector_index_path(embedding=settings.embedding)
    index_hash_file = None
    if index_path is not None:
        legacy_idx, meta_idx, _ = snapshot_paths(index_path)
        if meta_idx.is_file():
            index_hash_file = meta_idx
        elif legacy_idx.is_file():
            index_hash_file = legacy_idx
    git_state = _git_state()
    data = {
        "schema": SCHEMA,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "torch": _package_version("torch"),
        "FlagEmbedding": _package_version("FlagEmbedding"),
        "transformers": _package_version("transformers"),
        "numpy": _package_version("numpy"),
        "git_head": git_state["git_head"],
        "git_dirty": git_state["git_dirty"],
        "scope": args.scope,
        "sets": sets,
        "modes": modes,
        "task_ids": sorted(task_ids) if task_ids else None,
        "chunk_version": active_version(),
        "embedding_provider": settings.embedding.provider,
        "embedding_model": settings.embedding.model_name,
        "reranker_model": "BAAI/bge-reranker-v2-m3",
        "models_manifest_sha256": _sha_file(MODELS_MANIFEST) if MODELS_MANIFEST.is_file() else None,
        "config_sha256": _config_digest(settings),
        "index_sha256": _sha_file(index_hash_file) if index_hash_file else None,
        **source_hashes,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "bootstrap_samples": BOOTSTRAP_SAMPLES,
        "runtime_load_seconds": round(runtime_load_s, 3),
        "top_k": TOP_K,
        "rows": [],
    }
    if args.resume and target.is_file():
        previous = json.loads(target.read_text(encoding="utf-8"))
        strict_keys = (
            "schema",
            "scope",
            "sets",
            "modes",
            "task_ids",
            "eval_gold_sha256",
            "eval_splits_sha256",
            "gold_sha256",
            "chunk_version",
            "index_sha256",
            "embedding_model",
            "reranker_model",
            "models_manifest_sha256",
            "config_sha256",
            "git_head",
            "git_dirty",
            "bootstrap_seed",
            "bootstrap_samples",
        )
        for key in strict_keys:
            if previous.get(key) != data.get(key):
                parser.error(f"--resume 输入不匹配: {key}")
        data["rows"] = previous.get("rows", [])

    completed = {(row["set"], row["id"], row["mode"]) for row in data["rows"]}
    for task in tasks:
        for mode in modes:
            key = (task["set"], task["id"], mode)
            if key in completed:
                continue
            t0 = time.perf_counter()
            results, timings = _search(runtime, task, mode, args.scope)
            elapsed = time.perf_counter() - t0
            ids = [item.chunk_id for item in results if item.chunk_id]
            row = {
                "set": task["set"],
                "id": task["id"],
                "paper_id": task["paper_id"],
                "origin": task["origin"],
                "verified": task["verified"],
                "mode": mode,
                "question": task["question"],
                "gold_chunk_ids": task["gold"],
                **_metrics(ids, task["gold"]),
                "elapsed_seconds": round(elapsed, 4),
                "timings": {k: round(float(v), 6) for k, v in timings.items()},
                "top30": [
                    {
                        "rank": i + 1,
                        "chunk_id": item.chunk_id,
                        "score": item.score,
                        "source": item.source_type.value,
                        "retrieval_paths": item.metadata.get("retrieval_paths", []),
                        "rerank_score": item.metadata.get("rerank_score"),
                    }
                    for i, item in enumerate(results)
                    if item.chunk_id
                ],
            }
            data["rows"].append(row)
            completed.add(key)
            _save_json(full_target, data)
            print(
                f"{task['set']}:{task['id']} {mode} score={row['first_gold_rank']} "
                f"{elapsed:.2f}s",
                flush=True,
            )

    summary_all, summary_verified, by_paper = _summaries_for_rows(
        data["rows"], sets, modes, BOOTSTRAP_SEED
    )
    paired: dict = {}
    for set_name in sets:
        set_pairs: dict = {}
        for i, mode_a in enumerate(modes):
            rows_a = [r for r in data["rows"] if r["set"] == set_name and r["mode"] == mode_a]
            for mode_b in modes[i + 1 :]:
                rows_b = [r for r in data["rows"] if r["set"] == set_name and r["mode"] == mode_b]
                comparison = paired_bootstrap(rows_a, rows_b)
                if comparison:
                    set_pairs[f"{mode_a}__vs__{mode_b}"] = comparison
        paired[set_name] = set_pairs
    data["summary"] = summary_all
    data["summary_verified"] = summary_verified
    data["paired_bootstrap"] = paired
    data["by_paper"] = by_paper
    final_payload = (
        {key: value for key, value in data.items() if key != "rows"}
        if args.summary_only
        else data
    )
    _save_json(target, final_payload)
    _write_csv(
        csv_path,
        _csv_rows(args.scope, sets, modes, summary_all, summary_verified),
    )
    print(json.dumps(summary_all, ensure_ascii=False, indent=2))
    print(f"report={target}")
    if args.summary_only:
        print(f"full_report={full_target}")
    print(f"csv={csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
