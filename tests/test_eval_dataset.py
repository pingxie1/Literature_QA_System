"""A2：gold 迁移到 eval/ 的统一格式、划分规则与泄漏识别。"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_module():
    path = ROOT / "scripts" / "convert_gold_to_eval.py"
    spec = importlib.util.spec_from_file_location("convert_gold_to_eval_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _write_sources(tmp_path: Path) -> None:
    gold = tmp_path / "data" / "evaluation"
    gold.mkdir(parents=True)
    (gold / "s24_gold.json").write_text(
        json.dumps(
            {
                "paper_id": "P002",
                "probes": [
                    {
                        "probe_id": "Q1",
                        "question": "RAG 使用什么检索器？",
                        "gold_chunk_ids": ["P002:c0001"],
                        "rationale": "包含正文理由，不应进入 eval",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (gold / "s29_heldout.json").write_text(
        json.dumps(
            {
                "paper_id": "P002",
                "probes": [
                    {
                        "probe_id": "H1",
                        "question": "RAG 使用什么生成器？",
                        "gold_chunk_ids": ["P002:c0002"],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    tasks = [
        {"paper_id": "P001", "field": "datasets", "question": "Q-P001", "gold_chunk_ids": ["P001:c0001"]},
        {"paper_id": "P011", "field": "metrics", "question": "Q-P011", "gold_chunk_ids": ["P011:c0001"]},
        {"paper_id": "P012", "field": "datasets", "question": "Q-P012", "gold_chunk_ids": ["P012:c0001"]},
    ]
    (gold / "s29_eval19_v2.json").write_text(
        json.dumps({"tasks": tasks}, ensure_ascii=False), encoding="utf-8"
    )


def test_convert_splits_and_strips_text(tmp_path, monkeypatch):
    module = _load_module()
    _write_sources(tmp_path)
    monkeypatch.setattr(module, "GOLD_DIR", tmp_path / "data" / "evaluation")
    gold, splits = module.convert(skip_leakage_scan=True)
    by_id = {item["id"]: item for item in gold["items"]}
    assert len(by_id) == 5
    # P002 专有探针全部归 dev（即使来自 s29_heldout）
    assert by_id["s24:Q1"]["split"] == "dev"
    assert by_id["s29_heldout:H1"]["split"] == "dev"
    assert by_id["s29_eval19:P001:datasets"]["split"] == "dev"
    assert by_id["s29_eval19:P011:metrics"]["split"] == "heldout"
    assert by_id["s29_eval19:P012:datasets"]["split"] == "heldout"
    assert splits["counts"] == {"all": 5, "dev": 3, "heldout": 2}
    assert splits["leakage"]["heldout_was_contaminated"] is False
    assert splits["leakage"]["new_heldout_questions_needed_for_target"] == 28
    # 不保存正文/rationale，只保存题目与哈希
    assert "rationale" not in by_id["s24:Q1"]
    assert "包含正文理由" not in json.dumps(gold, ensure_ascii=False)
    assert len(by_id["s24:Q1"]["question_sha256"]) == 64
    assert set(gold["sources"]) == {"s24_gold.json", "s29_heldout.json", "s29_eval19_v2.json"}


def test_leakage_scan_moves_mentioned_items_to_dev(tmp_path, monkeypatch):
    module = _load_module()
    _write_sources(tmp_path)
    monkeypatch.setattr(module, "GOLD_DIR", tmp_path / "data" / "evaluation")
    monkeypatch.setattr(
        module,
        "_scan_corpus",
        lambda: {"docs/S30_OPTIMIZATION_REPORT.md": "P011:metrics 在诊断里出现过"},
    )
    gold, splits = module.convert()
    by_id = {item["id"]: item for item in gold["items"]}
    assert by_id["s29_eval19:P011:metrics"]["split"] == "dev"
    assert by_id["s29_eval19:P012:datasets"]["split"] == "heldout"
    assert splits["leakage"]["heldout_was_contaminated"] is True
    moved_ids = {entry["id"] for entry in splits["leakage"]["matched_items"]}
    assert "s29_eval19:P011:metrics" in moved_ids
    assert splits["leakage"]["heldout_remaining_questions"] == 1
