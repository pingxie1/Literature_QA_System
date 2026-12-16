"""A4：人工复核表导出与应用（不得自动标记 verified）。"""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

from src.schemas.chunk import Chunk

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_export_gold_review_does_not_mark_verified(tmp_path, monkeypatch):
    module = _load("export_gold_review")
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    items = [
        {
            "id": "s24:Q1",
            "paper_id": "P002",
            "split": "dev",
            "origin": "s24",
            "question": "RAG 使用什么检索器？",
            "gold_chunk_ids": ["P002:c0001", "P002:c9999"],
            "verified": False,
        }
    ]
    (eval_dir / "gold.json").write_text(
        json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8"
    )
    chunk = Chunk(
        chunk_id="P002:c0001",
        paper_id="P002",
        content="DPR 是 dense retriever。",
        section="2.1",
        page=2,
        block_type="paragraph",
    )
    monkeypatch.setattr(module, "EVAL_DIR", eval_dir)
    monkeypatch.setattr(module, "load_artifacts", lambda: ([chunk], [], {}))
    output = tmp_path / "gold_review.csv"
    result = module.export(output)
    assert result["rows"] == 1
    assert result["missing_chunk_snippets"] == 1
    with output.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["verdict"] == ""
    assert rows[0]["verified"] == "False"
    assert "DPR 是 dense retriever" in rows[0]["gold_chunk_snippets"]
    assert "MISSING_CHUNK" in rows[0]["gold_chunk_snippets"]
    # 原 gold 文件未被修改
    stored = json.loads((eval_dir / "gold.json").read_text(encoding="utf-8"))
    assert stored["items"][0]["verified"] is False
    with pytest.raises(FileExistsError):
        module.export(output)


def test_apply_gold_review_updates_verified_only_from_csv(tmp_path):
    module = _load("apply_gold_review")
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    items = [
        {"id": "a", "question": "qa", "gold_chunk_ids": ["P001:c0001"], "verified": False},
        {"id": "b", "question": "qb", "gold_chunk_ids": ["P001:c0002"], "verified": True},
        {"id": "c", "question": "qc", "gold_chunk_ids": ["P001:c0003"], "verified": False},
        {"id": "d", "question": "qd", "gold_chunk_ids": ["P001:c0004"], "verified": False},
    ]
    gold_payload = {"schema": 1, "items": items}
    (eval_dir / "gold.json").write_text(
        json.dumps(gold_payload, ensure_ascii=False), encoding="utf-8"
    )
    (eval_dir / "splits.json").write_text(
        json.dumps({"schema": 1, "gold_sha256": "old"}, ensure_ascii=False), encoding="utf-8"
    )
    csv_path = tmp_path / "gold_review.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "verdict", "note"])
        writer.writeheader()
        writer.writerow({"id": "a", "verdict": "ok", "note": "证据支持"})
        writer.writerow({"id": "b", "verdict": "reject", "note": "gold 错"})
        writer.writerow({"id": "c", "verdict": "", "note": ""})
        writer.writerow({"id": "d", "verdict": "maybe", "note": ""})
        writer.writerow({"id": "zzz", "verdict": "ok", "note": ""})

    result = module.apply_review(csv_path, eval_dir)
    assert result["updated_true"] == 1
    assert result["updated_false"] == 1
    assert result["verified_total"] == 1  # b 被改为 False，a 改为 True
    assert len(result["invalid_verdicts"]) == 1
    assert result["unknown_ids"] == ["zzz"]
    stored = json.loads((eval_dir / "gold.json").read_text(encoding="utf-8"))
    by_id = {item["id"]: item for item in stored["items"]}
    assert by_id["a"]["verified"] is True
    assert by_id["a"]["review_note"] == "证据支持"
    assert by_id["b"]["verified"] is False
    assert by_id["c"]["verified"] is False
    assert by_id["d"]["verified"] is False
    splits = json.loads((eval_dir / "splits.json").read_text(encoding="utf-8"))
    assert splits["gold_sha256"] != "old"
    assert "reviews_applied_at_utc" in splits
