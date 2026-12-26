"""V3 独立留出关系集与 V4.2 gold_v2 契约回归测试。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from src.paths import PROJECT_ROOT


def test_gold_v2_preserves_original_and_revises_17_pending_items():
    v1_path = PROJECT_ROOT / "eval/gold.json"
    v2_path = PROJECT_ROOT / "eval/gold_v2.json"
    v1 = json.loads(v1_path.read_text(encoding="utf-8"))
    v2 = json.loads(v2_path.read_text(encoding="utf-8"))

    assert v2["schema"] == 2
    assert v2["base_gold_sha256"] == hashlib.sha256(v1_path.read_bytes()).hexdigest()
    assert len(v2["items"]) == len(v1["items"]) == 48
    assert v2["counts"] == {
        "total": 48,
        "k1_kept": 31,
        "replaced": 1,
        "supplemented": 13,
        "marked_abstain_expected": 3,
    }
    by_id = {it["id"]: it for it in v2["items"]}
    assert by_id["s29_eval19:P018:datasets"]["gold_chunk_ids"] == ["P018:c0077", "P018:c0207"]
    assert "P009:c0033" not in by_id["s29_eval19:P009:datasets"]["gold_chunk_ids"]
    for qid in ("s29_eval19:P002:metrics", "s29_eval19:P005:metrics", "s29_eval19:P017:metrics"):
        assert by_id[qid]["expect_abstain_for_definition"] is True


def test_kg_relation_heldout_v1_has_zero_overlap_with_dev_probe():
    dev = json.loads((PROJECT_ROOT / "eval/kg_relation_probe_v1.json").read_text(encoding="utf-8"))
    heldout = json.loads((PROJECT_ROOT / "eval/kg_relation_heldout_v1.json").read_text(encoding="utf-8"))
    dev_qs = {it["question"].strip() for it in dev["items"]}
    held_qs = {it["question"].strip() for it in heldout["items"]}
    assert len(heldout["items"]) == 24
    assert dev_qs.isdisjoint(held_qs)
    refusals = [it for it in heldout["items"] if it.get("expect_refusal")]
    assert len(refusals) == 3
    valid_papers = {f"P{i:03d}" for i in range(1, 21)}
    for it in heldout["items"]:
        assert set(it["papers"]) <= valid_papers
    hrel20 = next(it for it in heldout["items"] if it["id"] == "HREL20")
    assert hrel20["papers"] == ["P001", "P009"]


def test_evaluate_kg_heldout_judge_answer():
    import sys

    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
    from evaluate_kg_heldout import _judge_answer

    item = {
        "id": "HREL19",
        "category": "cross",
        "papers": ["P002", "P010", "P013"],
        "required": [["FEVER"]],
    }
    good = SimpleNamespace(
        status="answered",
        answer="P002、P010 和 P013 均使用了 FEVER 数据集。",
        evidence_ids=["graph:1"],
        citations=[{"evidence_id": "graph:1"}],
    )
    partial = SimpleNamespace(
        status="answered",
        answer="P002 使用了 FEVER 数据集。",
        evidence_ids=["graph:1"],
        citations=[{"evidence_id": "graph:1"}],
    )
    assert _judge_answer(item, good)["correct"] is True
    assert _judge_answer(item, partial)["correct"] is False

    ref_item = {"id": "HREL22", "category": "refusal", "papers": ["P001"], "required": [], "expect_refusal": True}
    refused = SimpleNamespace(status="insufficient_evidence", answer="根据当前检索证据，无法确定。", evidence_ids=[], citations=[])
    errored = SimpleNamespace(status="error", answer="生成失败", evidence_ids=[], citations=[])
    assert _judge_answer(ref_item, refused)["correct"] is True
    assert _judge_answer(ref_item, errored)["correct"] is False


def test_paired_resume_keeps_pilot_and_rejects_incompatible_settings(tmp_path, monkeypatch):
    import pytest
    from src.config.settings import Settings
    from src.knowledge_graph.status import KGCapability
    from src.schemas.answer import AnswerResult
    from src.schemas.runtime import RuntimeStatus

    monkeypatch.syspath_prepend(str(PROJECT_ROOT / "scripts"))
    import evaluate_kg_heldout as ev

    cfg = Settings()
    cfg.llm.api_key = "fixture"
    cfg.llm.reasoning_effort = "low"
    monkeypatch.setattr(ev, "load_config", lambda: cfg)
    monkeypatch.setattr(ev, "_build_shared_backbone", lambda *args: {})
    calls = []

    def group(name, config, shared, llm):
        def answer(question, **kwargs):
            assert kwargs["bypass_cache"] and llm.reasoning_effort == "low"
            calls.append((name, question))
            return AnswerResult(question=question, answer="无法确定", status="insufficient_evidence",
                                runtime=RuntimeStatus(requested_mode=kwargs["mode"]))

        pipe = SimpleNamespace(answer_question=answer, last_answer_trace={"elapsed_seconds": 1},
                               kg_capability=KGCapability.READY, last_retrieve_timings={}, close=lambda: None)
        return pipe, "hybrid" if name == "none" else "hybrid_kg"

    monkeypatch.setattr(ev, "_make_group_pipeline", group)
    bench = tmp_path / "bench.json"
    bench.write_text(json.dumps({"items": [
        dict(id=q, question=q, category="refusal", expect_refusal=True) for q in ("a", "b")
    ]}), encoding="utf8")
    out = tmp_path / "out.json"
    args = ["--groups", "none", "v3", "--with-answers", "--top-k", "5", "--interval-seconds", "0",
            "--bench", str(bench), "--output", str(out), "--resume", "--chunks-version", "fixture"]
    ev.main(args + ["--only-selected", "--answer-ids", "b"])
    assert calls == [("none", "b"), ("v3", "b")]
    ev.main(args)
    assert calls[2:] == [("none", "a"), ("v3", "a")]
    saved = json.loads(out.read_bytes())
    assert [row["id"] for row in saved["results"]["none"]] == ["a", "b"]
    assert saved["summary"]["v3"]["qa_refusal_correct"] == 2
    assert saved["summary"]["v3"]["hit_at_10"] is None
    cfg.llm.reasoning_effort = "max"
    with pytest.raises(ValueError, match="拒绝混用"):
        ev.main(args)
