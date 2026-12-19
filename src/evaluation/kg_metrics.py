"""K1-H5 metric helpers. Metric version is independent of retrieval version."""

from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

METRIC_VERSION = "h5_metric_v2_full_gold_idcg"

# Empty gold / empty expected-set convention:
# - natural QA with empty gold_chunk_ids -> metrics are None (not 0.0 success)
# - citation probe with expected_n == 0 -> use rejection rates, not recall=1.0 as success


def _as_chunk_id(item: Any) -> str | None:
    if item is None:
        return None
    if isinstance(item, str):
        return item or None
    cid = getattr(item, "chunk_id", None)
    if cid:
        return str(cid)
    if isinstance(item, dict):
        c = item.get("chunk_id")
        return str(c) if c else None
    return None


def ranked_chunk_ids(results: Sequence[Any], k: int | None = None) -> list[str | None]:
    seq = list(results) if k is None else list(results)[:k]
    return [_as_chunk_id(r) for r in seq]


def dedupe_preserve(ids: Iterable[str | None]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for x in ids:
        if not x or x in seen:
            continue
        seen.add(x)
        out.append(x)
    return out


def recall_at_k(ranked: Sequence[Any], gold: Sequence[str], k: int) -> float | None:
    gold_u = dedupe_preserve(gold)
    if not gold_u:
        return None
    if k <= 0:
        return 0.0
    window = ranked_chunk_ids(ranked, k)
    hit = set(dedupe_preserve(window)) & set(gold_u)
    return len(hit) / len(gold_u)


def mrr_at_k(ranked: Sequence[Any], gold: Sequence[str], k: int) -> float | None:
    gold_u = set(dedupe_preserve(gold))
    if not gold_u:
        return None
    if k <= 0:
        return 0.0
    seen: set[str] = set()
    for i, cid in enumerate(ranked_chunk_ids(ranked, k), start=1):
        if cid and cid in gold_u and cid not in seen:
            return 1.0 / i
        if cid:
            seen.add(cid)
    return 0.0


def _dcg(rels: Sequence[float]) -> float:
    return sum((2**x - 1) / math.log2(i + 1) for i, x in enumerate(rels, start=1))


def ndcg_at_k(ranked: Sequence[Any], gold: Sequence[str], k: int) -> float | None:
    """Binary nDCG@k with IDCG from full deduplicated gold and k (not only recalled hits)."""

    gold_u = dedupe_preserve(gold)
    if not gold_u:
        return None
    if k <= 0:
        return 0.0
    gold_set = set(gold_u)
    seen: set[str] = set()
    rels: list[float] = []
    for cid in ranked_chunk_ids(ranked, k):
        if cid and cid in gold_set and cid not in seen:
            rels.append(1.0)
            seen.add(cid)
        else:
            rels.append(0.0)
    while len(rels) < k:
        rels.append(0.0)
    ideal_n = min(k, len(gold_u))
    ideal = [1.0] * ideal_n + [0.0] * (k - ideal_n)
    denom = _dcg(ideal)
    if denom <= 0:
        return 0.0
    return _dcg(rels) / denom


def ndcg_at_k_legacy_recalled_ideal(ranked: Sequence[Any], gold: Sequence[str], k: int) -> float | None:
    """Old buggy ideal=sorted(observed rels). Kept only for audit diffs."""

    gold_u = set(dedupe_preserve(gold))
    if not gold_u:
        return None
    seen: set[str] = set()
    rels: list[float] = []
    for cid in ranked_chunk_ids(ranked, k):
        if cid and cid in gold_u and cid not in seen:
            rels.append(1.0)
            seen.add(cid)
        else:
            rels.append(0.0)
    if not any(rels):
        return 0.0
    ideal = sorted(rels, reverse=True)
    denom = _dcg(ideal)
    return _dcg(rels) / denom if denom else 0.0


def text_budget_recall_at_k(ranked: Sequence[Any], gold: Sequence[str], k: int) -> float | None:
    """Auxiliary: drop non-text slots then take first k text chunk_ids."""

    gold_u = dedupe_preserve(gold)
    if not gold_u:
        return None
    text_only = [cid for cid in ranked_chunk_ids(ranked) if cid]
    hit = set(text_only[:k]) & set(gold_u)
    return len(hit) / len(gold_u)


def metrics_for_request(
    ranked: Sequence[Any],
    gold: Sequence[str],
    *,
    request_k: int,
    report_ks: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Compute metrics only for depths that were requested / measurable.

    If request_k=5, Recall@10 / nDCG@10 are marked unmeasured rather than fabricated
    from a shorter list presented as @10.
    """

    ks = list(report_ks) if report_ks is not None else [request_k]
    out: dict[str, Any] = {
        "metric_version": METRIC_VERSION,
        "request_k": request_k,
        "n_returned": len(list(ranked)),
        "n_gold_unique": len(dedupe_preserve(gold)),
        "empty_gold": len(dedupe_preserve(gold)) == 0,
    }
    for k in ks:
        measurable = k <= request_k
        key_suffix = f"at_{k}"
        if not measurable:
            out[f"recall_{key_suffix}"] = None
            out[f"mrr_{key_suffix}"] = None
            out[f"ndcg_{key_suffix}"] = None
            out[f"recall_{key_suffix}_status"] = "unmeasured_request_depth"
            continue
        out[f"recall_{key_suffix}"] = recall_at_k(ranked, gold, k)
        out[f"mrr_{key_suffix}"] = mrr_at_k(ranked, gold, k)
        out[f"ndcg_{key_suffix}"] = ndcg_at_k(ranked, gold, k)
        out[f"recall_{key_suffix}_text_budget"] = text_budget_recall_at_k(ranked, gold, k)
        out[f"recall_{key_suffix}_status"] = "ok"
        if out[f"n_returned"] < k:
            out[f"depth_note_{k}"] = "returned_lt_request_k"
    return out


def negative_rejection_stats(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """For expected-empty probes: false-trigger vs correct-reject. Do not treat recall=1.0 as success."""

    n = len(rows)
    ft_final = sum(1 for r in rows if r.get("got_final"))
    ft_full = sum(1 for r in rows if r.get("got_full"))
    return {
        "n": n,
        "false_trigger_final": ft_final,
        "false_trigger_full": ft_full,
        "correct_reject_final": n - ft_final,
        "correct_reject_full": n - ft_full,
        "false_trigger_rate_final": (ft_final / n) if n else None,
        "correct_reject_rate_final": ((n - ft_final) / n) if n else None,
        "note": "empty expected-set must not use recall=1.0 as graph-success",
    }

def resolve_row_task_type(
    row: dict,
    task_type_by_key: dict[str, str] | None = None,
) -> str | None:
    """Prefer result-row task_type; fall back to tasks.jsonl map by task_key."""

    if not isinstance(row, dict):
        return None
    tt = row.get("task_type")
    if tt:
        return str(tt)
    if task_type_by_key and row.get("task_key"):
        mapped = task_type_by_key.get(str(row.get("task_key")))
        if mapped:
            return str(mapped)
    return None


CITATION_TASK_TYPES = frozenset({"citation_probe", "citation_positive", "citation_negative"})
CITATION_CASES = frozenset({"citation_positive", "citation_negative"})


def resolve_row_task_case(row: dict, task_type_by_key: dict[str, str] | None = None) -> str | None:
    """Resolve natural / citation_positive / citation_negative case without relying on source."""

    if not isinstance(row, dict):
        return None
    tc = row.get("task_case")
    if tc:
        return str(tc)
    cm = row.get("citation_metrics")
    if isinstance(cm, dict):
        case = cm.get("case")
        if case == "positive":
            return "citation_positive"
        if case == "negative":
            return "citation_negative"
    tt = resolve_row_task_type(row, task_type_by_key)
    if tt in CITATION_TASK_TYPES:
        if tt in CITATION_CASES:
            return tt
        return None
    if tt == "natural":
        return "natural"
    return None


def load_task_case_by_key(tasks_path) -> dict[str, str]:
    """Read task_key -> task_case from tasks.jsonl without mutating it."""

    from pathlib import Path as _Path
    import json as _json

    p = _Path(tasks_path)
    out: dict[str, str] = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            obj = _json.loads(s)
        except Exception:
            continue
        tk = obj.get("task_key")
        tc = obj.get("task_case")
        if not tc and obj.get("task_type") in CITATION_TASK_TYPES:
            tc = "citation_negative" if not (obj.get("item") or {}).get("expected_relation_ids") else "citation_positive"
        if tk and tc:
            out[str(tk)] = str(tc)
    return out


def is_citation_eval_row(
    row: dict,
    task_type_by_key: dict[str, str] | None = None,
) -> bool:
    """Only citation task rows participate in citation aggregate stats.

    Natural questions may still carry stale citation_metrics from older writers.
    When result rows omit task_type, callers may pass task_type_by_key from tasks.jsonl.
    """

    return resolve_row_task_type(row, task_type_by_key) in CITATION_TASK_TYPES


def load_task_type_by_key(tasks_path) -> dict[str, str]:
    """Read task_key -> task_type from tasks.jsonl without mutating it."""

    from pathlib import Path as _Path
    import json as _json

    p = _Path(tasks_path)
    out: dict[str, str] = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            obj = _json.loads(s)
        except Exception:
            continue
        tk = obj.get("task_key")
        tt = obj.get("task_type")
        if tk and tt:
            out[str(tk)] = str(tt)
    return out
