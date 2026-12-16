"""A3：评测统计函数（Wilson、bootstrap、汇总）。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load_module():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    path = SCRIPTS / "evaluate_retrieval_modes.py"
    spec = importlib.util.spec_from_file_location("evaluate_retrieval_modes_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _row(identifier: str, mrr: float, *, hit5: int = 1, total: int = 2, mode: str = "bm25") -> dict:
    return {
        "set": "dev",
        "id": identifier,
        "paper_id": "P002",
        "mode": mode,
        "verified": False,
        "recall_at_5": [hit5, total],
        "recall_at_10": [hit5, total],
        "mrr": mrr,
        "ndcg_at_10": mrr / 2,
        "elapsed_seconds": 0.5,
        "timings": {
            "embed": 0.1,
            "vector_search": 0.05,
            "bm25": 0.02,
            "graph": 0.0,
            "fuse": 0.01,
            "rerank": 0.0,
            "parent_expand": 0.0,
            "total": 0.5,
        },
    }


def test_wilson_interval_bounds():
    module = _load_module()
    assert module.wilson_interval(0, 0) is None
    low, high = module.wilson_interval(5, 10)
    assert low == pytest.approx(0.2366, abs=1e-3)
    assert high == pytest.approx(0.7634, abs=1e-3)
    low0, high0 = module.wilson_interval(0, 5)
    assert low0 == 0.0 and high0 > 0
    low1, high1 = module.wilson_interval(5, 5)
    assert high1 == 1.0 and low1 < 1.0


def test_paired_bootstrap_identical_and_shifted():
    module = _load_module()
    rows_a = [_row("1", 1.0), _row("2", 0.5)]
    rows_b = [_row("1", 1.0), _row("2", 0.5)]
    same = module.paired_bootstrap(rows_a, rows_b)
    assert same["mrr"]["delta_mean"] == 0.0
    assert same["mrr"]["ci95"] == [0.0, 0.0]
    assert same["mrr"]["p_delta_positive"] == 0.0

    rows_low = [_row("1", 0.0), _row("2", 0.0)]
    better = module.paired_bootstrap(rows_a, rows_low)
    assert better["mrr"]["delta_mean"] == 0.75
    assert better["mrr"]["ci95"] == [0.5, 1.0]
    assert better["mrr"]["p_delta_positive"] == 1.0


def test_summarize_rows_metrics_and_latency_breakdown():
    module = _load_module()
    rows = [_row("1", 1.0, hit5=2, total=2), _row("2", 0.0, hit5=0, total=2)]
    summary = module.summarize_rows(rows, seed=123)
    entry = summary["bm25"]
    assert entry["queries"] == 2
    assert entry["recall_at_5"] == [2, 4]
    assert entry["recall_at_5_rate"] == 0.5
    assert entry["mrr"] == 0.5
    assert entry["mrr"] == pytest.approx((1.0 + 0.0) / 2)
    assert entry["mean_latency_seconds"] == 0.5
    assert entry["latency_breakdown_seconds"]["embed"] == 0.1
    assert entry["latency_breakdown_seconds"]["rerank"] == 0.0
    # per-query macro recall CI 基于 bootstrap，固定种子应可复现
    again = module.summarize_rows(rows, seed=123)
    assert again == summary


def test_verified_summary_and_csv_labels():
    module = _load_module()
    rows = [_row("1", 1.0), _row("2", 0.0)]
    rows[0]["verified"] = True
    summary_all, summary_verified, by_paper = module._summaries_for_rows(
        rows, ["dev"], ["bm25"], seed=1
    )
    assert summary_all["dev"]["bm25"]["queries"] == 2
    assert summary_verified["dev"]["bm25"]["queries"] == 1
    assert by_paper["P002"]["bm25"]["queries"] == 2
    csv_rows = module._csv_rows("global", ["dev"], ["bm25"], summary_all, summary_verified)
    labels = {item["verified_scope"] for item in csv_rows}
    assert labels == {"all", "verified"}

    empty = module._summaries_for_rows(rows, ["dev"], ["bm25"], seed=1)[1]
    assert empty["dev"]["bm25"]["queries"] == 1
    rows_unverified = [_row("1", 1.0)]
    unverified_summary = module._summaries_for_rows(
        rows_unverified, ["dev"], ["bm25"], seed=1
    )[1]
    assert unverified_summary["dev"]["bm25"]["queries"] == 0
