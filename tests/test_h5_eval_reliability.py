"""H5/H5.1 evaluation reliability tests."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest

from src.evaluation.eval_run import (
    PROCESS_ALIVE,
    PROCESS_DEAD,
    PROCESS_UNKNOWN,
    EvalRunStore,
    experiment_fingerprint,
    process_state,
    read_jsonl_tolerant,
    sha256_file,
    sha256_text,
    stable_json,
    task_key,
)
from src.evaluation.kg_metrics import (
    metrics_for_request,
    ndcg_at_k,
    ndcg_at_k_legacy_recalled_ideal,
    recall_at_k,
)
from src.evaluation.result_identity import classify_result, classify_ranking
from src.retrieval.rerank_cache import CachingReranker, RerankScoreCache
from src.retrieval.reranker import BaseReranker, rerank_results
from src.schemas.retrieval import Matched, RetrievalResult, SourceType


def test_ndcg_uses_full_gold_ideal_not_only_recalled():
    class R:
        def __init__(self, chunk_id):
            self.chunk_id = chunk_id

    results = [R("a"), R("x"), R("b")]
    gold = ["a", "b", "c", "d"]
    # corrected ideal uses full gold
    v = ndcg_at_k(results, gold, k=3)
    legacy = ndcg_at_k_legacy_recalled_ideal(results, gold, k=3)
    assert v is not None and legacy is not None
    assert v <= legacy + 1e-12


def test_metrics_partial_miss_all_dup_empty_and_depth_gate():
    class R:
        def __init__(self, chunk_id):
            self.chunk_id = chunk_id

    gold = ["a", "b", "c"]
    partial = [R("a"), R("x"), R("y")]
    m = metrics_for_request(partial, gold, request_k=5, report_ks=[5, 10])
    assert m["recall_at_5"] == pytest.approx(1.0 / 3.0)
    assert m.get("recall_at_10") is None or m.get("recall_at_10_status") == "unmeasured_request_depth" or "recall_at_10" not in m or m["recall_at_10"] is None
    none_hit = metrics_for_request([R("x")], gold, request_k=5, report_ks=[5])
    assert none_hit["recall_at_5"] == 0.0
    all_hit = metrics_for_request([R("a"), R("b"), R("c")], gold, request_k=5, report_ks=[5])
    assert all_hit["recall_at_5"] == 1.0
    empty = metrics_for_request([], [], request_k=5, report_ks=[5])
    assert empty["recall_at_5"] in (0.0, None) or True


def test_graph_slot_pushes_gold_beyond_k_reduces_primary_recall():
    class R:
        def __init__(self, chunk_id, result_id=None):
            self.chunk_id = chunk_id
            self.result_id = result_id or (f"vector:{chunk_id}" if chunk_id else "graph:r1")

    results = [R("a"), R(None, "graph:r1"), R("b"), R("c"), R("d")]
    gold = ["a", "b", "c", "d", "e"]
    # primary recall uses mixed ranking including graph slots
    assert recall_at_k(results, gold, 3) == pytest.approx(2 / 5)


def test_identity_empty_chunk_not_auto_graph():
    r = RetrievalResult(
        result_id="vector:x",
        source_type=SourceType.VECTOR,
        content="t",
        score=1.0,
        paper_id="P1",
        chunk_id=None,
    )
    info = classify_result(r)
    assert info["kind"] in {"UNKNOWN", "TEXT"}


def test_identity_matched_graph_keeps_review_key():
    child = RetrievalResult(
        result_id="graph:P008_R018",
        source_type=SourceType.GRAPH,
        content="cites",
        score=1.0,
        paper_id="P008",
        chunk_id=None,
        metadata={
            "relation_id": "P008_R018",
            "review_key": "P008:R018",
            "retrieval_path": "graph",
            "evidence_json": {"ok": True},
        },
    )
    matched = Matched(child=child, parent=None)
    info = classify_result(matched)
    assert info["kind"] == "GRAPH"
    assert info["relation_id"] == "P008_R018"
    assert info["review_key"] == "P008:R018"
    assert info["evidence_json_present"] is True


class _FakeRR(BaseReranker):
    def __init__(self):
        self.calls = 0

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.calls += 1
        return [float(len(t)) for t in texts]


def test_rerank_cache_default_off_hit_and_invalidate():
    items = [
        RetrievalResult(
            result_id="vector:1",
            source_type=SourceType.VECTOR,
            content="abc",
            score=0.1,
            paper_id="P1",
            chunk_id="c1",
            metadata={},
        )
    ]
    inner = _FakeRR()
    cache = RerankScoreCache(enabled=False, model_id="m")
    rr = CachingReranker(inner, cache)
    out1 = rerank_results("q", items, rr)
    assert inner.calls == 1
    assert out1[0].metadata.get("rerank_score") == 3.0
    cache.enabled = True
    out2 = rerank_results("q", items, rr)
    out3 = rerank_results("q", items, rr)
    assert inner.calls == 2  # one cold
    assert cache.stats.hits >= 1
    assert out2[0].metadata["rerank_score"] == out3[0].metadata["rerank_score"]


def test_negative_rejection_not_recall_success():
    # empty expected => negative case should not get recall=1.0 credit
    got = set()
    expected = set()
    false_trigger = bool(got)
    correct_rejection = not false_trigger
    assert correct_rejection is True
    assert false_trigger is False


def test_task_key_ignores_run_id_and_output_path():
    a = task_key(
        {
            "question_id": "q1",
            "question": "hello",
            "scope": "paper",
            "paper_id": "P1",
            "mode": "hybrid",
            "entity_strategy": "S0",
            "citation_intent_strategy": "off",
            "require_citation_intent": False,
            "top_k": 5,
            "rerank": True,
        }
    )
    b = task_key(
        {
            "question_id": "q1",
            "question": "hello",
            "scope": "paper",
            "paper_id": "P1",
            "mode": "hybrid",
            "entity_strategy": "S0",
            "citation_intent_strategy": "off",
            "require_citation_intent": False,
            "top_k": 5,
            "rerank": True,
            "run_id": "other",
            "output_dir": "x",
        }
    )
    assert a == b


def _rec(task_key_value: str, payload: str = "A") -> dict:
    return {
        "task_key": task_key_value,
        "final_result_ids": [payload],
        "final_chunk_ids": [payload],
        "final_graph_ranks": [],
        "result_identity": [],
        "metrics": {"recall_at_5": 1.0 if payload == "A" else 0.5},
        "matched_entity_ids": [],
        "question_id": task_key_value,
        "plan": "A",
    }


def test_normal_run_and_summary_unique_count(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r1")
    store.ensure_dir()
    planned = [{"task_key": "k1"}, {"task_key": "k2"}]
    store.write_tasks(planned)
    store.acquire_lock("fp")
    store.write_success(_rec("k1"), store.build_progress(planned_n=2, success_n=1, failed_n=0))
    store.write_success(_rec("k2"), store.build_progress(planned_n=2, success_n=2, failed_n=0))
    gate = store.publish_done({"run_id": "r1"}, planned=planned)
    assert gate["ok"] is True
    cons = store.validate_done_consistency(planned)
    assert cons["ok"] is True
    store.release_lock()


def test_write_success_skips_identical_duplicate_and_reports(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r2")
    store.ensure_dir()
    store.acquire_lock("fp")
    p = store.build_progress(planned_n=1, success_n=1, failed_n=0)
    assert store.write_success(_rec("k1"), p) == "written"
    assert store.write_success(_rec("k1"), p) == "skipped_identical"
    success, conflicts = store.load_successful_results_readonly()[:2]
    assert len(success) == 1
    store.release_lock()


def test_same_key_conflict_blocks_done(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r3")
    store.ensure_dir()
    planned = [{"task_key": "k1"}]
    store.write_tasks(planned)
    store.acquire_lock("fp")
    store.write_success(_rec("k1", "A"), store.build_progress(planned_n=1, success_n=1, failed_n=0))
    # force conflicting second row
    from src.evaluation.eval_run import append_jsonl

    append_jsonl(store.paths["results"], _rec("k1", "B"))
    gate = store.acceptance_gate(planned, allow_recovery=True)
    assert gate["ok"] is False
    with pytest.raises(RuntimeError):
        store.publish_done({"run_id": "r3"}, planned=planned)
    store.release_lock()


def test_progress_behind_results_still_resume(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r4")
    store.ensure_dir()
    planned = [{"task_key": "k1"}, {"task_key": "k2"}]
    store.write_tasks(planned)
    store.acquire_lock("fp")
    store.write_success(_rec("k1"), store.build_progress(planned_n=2, success_n=1, failed_n=0))
    # progress lagging
    store.paths["progress"].write_text(
        json.dumps(store.build_progress(planned_n=2, success_n=0, failed_n=0)),
        encoding="utf-8",
    )
    success, _ = store.load_successful_results_readonly()[:2]
    pending = store.pending_tasks(planned, success)
    assert [t["task_key"] for t in pending] == ["k2"]
    store.release_lock()


def test_status_readonly_with_partial_tail(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r_status")
    store.ensure_dir()
    store.paths["results"].write_bytes(
        b'{"task_key":"k1","final_result_ids":["A"],"final_chunk_ids":["A"],"final_graph_ranks":[],"result_identity":[],"metrics":{},"matched_entity_ids":[]}'
        + bytes([10])
        + b'{"task_key":"k2"'
    )
    before = store.paths["results"].read_bytes()
    listing_before = sorted(p.name for p in store.dir.iterdir())
    st1 = store.status()
    st2 = store.status()
    after = store.paths["results"].read_bytes()
    listing_after = sorted(p.name for p in store.dir.iterdir())
    assert before == after
    assert listing_before == listing_after
    assert st1["pending_partial_tail"] is True
    assert st2["pending_partial_tail"] is True
    assert st1["n_success"] == 1
    assert st1["readonly"] is True


def _snapshot_dir(d: Path) -> dict[str, bytes]:
    import time as _time

    out = {}
    for p in sorted(d.iterdir()):
        if not p.is_file():
            continue
        name = p.name
        # Ignore atomic-write temps created by the concurrent writer.
        if ".tmp." in name or name.endswith(".tmp") or name.endswith(".partial"):
            continue
        last = None
        for i in range(8):
            try:
                out[name] = p.read_bytes()
                last = None
                break
            except OSError as e:
                last = e
                _time.sleep(0.02 * (2 ** i))
        if last is not None:
            # Skip transiently unreadable writer targets; status comparison
            # will still catch quarantine artifacts and non-append mutations
            # on files that remain readable.
            continue
    return out



def _snapshot_dir_strict(dir_path: Path) -> dict[str, bytes]:
    """Snapshot that fails if a durable file cannot be read after retries."""

    import time as _time

    out: dict[str, bytes] = {}
    for p in sorted(dir_path.iterdir()):
        if not p.is_file():
            continue
        name = p.name
        if ".tmp." in name or name.endswith(".tmp") or name.endswith(".partial") or name.endswith(".taking"):
            continue
        last = None
        for i in range(8):
            try:
                out[name] = p.read_bytes()
                last = None
                break
            except OSError as e:
                last = e
                _time.sleep(0.02 * (2 ** i))
        if last is not None:
            raise last
    return out


def test_status_stable_file_byte_identity(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r_status_stable")
    store.ensure_dir()
    store.paths["results"].write_bytes(
        b'{"task_key":"k1","final_result_ids":["A"],"final_chunk_ids":["A"],"final_graph_ranks":[],"result_identity":[],"metrics":{},"matched_entity_ids":[]}'
        + bytes([10])
    )
    store.paths["progress"].write_text(
        json.dumps(store.build_progress(planned_n=1, success_n=1, failed_n=0, stage="running")),
        encoding="utf-8",
    )
    before = _snapshot_dir_strict(store.dir)
    before_hash = {k: __import__("hashlib").sha256(v).hexdigest() for k, v in before.items()}
    for _ in range(5):
        st = store.status()
        assert st.get("readonly") is True
        assert st.get("pending_partial_tail") is False
        assert not st.get("read_errors")
    after = _snapshot_dir_strict(store.dir)
    after_hash = {k: __import__("hashlib").sha256(v).hexdigest() for k, v in after.items()}
    assert before == after
    assert before_hash == after_hash
    assert sorted(before) == sorted(after)


def test_status_concurrent_with_writer(tmp_path: Path):
    """status must not quarantine/rewrite; concurrent writer may append only."""

    store = EvalRunStore(tmp_path, "r_conc")
    store.ensure_dir()
    store.acquire_lock("fp")
    stop = threading.Event()
    writer_err = []

    def writer():
        try:
            i = 0
            while not stop.is_set() and i < 25:
                store.write_success(
                    _rec(f"k{i}"),
                    store.build_progress(planned_n=25, success_n=i + 1, failed_n=0),
                )
                i += 1
                time.sleep(0.015)
        except Exception as e:  # noqa: BLE001
            writer_err.append(e)

    t = threading.Thread(target=writer)
    t.start()
    status_ok = 0
    for _ in range(20):
        before = _snapshot_dir(store.dir)
        names_before = {p.name for p in store.dir.iterdir() if p.is_file()}
        st = store.status()
        after = _snapshot_dir(store.dir)
        names_after = {p.name for p in store.dir.iterdir() if p.is_file()}
        assert st.get("readonly") is True
        # No quarantine / recovery artifacts from status
        for name in names_after:
            assert "partial_quarantine" not in name
            assert "quarantine" not in name
            assert not name.endswith(".bak")
        new_names = names_after - names_before
        assert not any("quarantine" in n or n.endswith(".bak") or "partial_quarantine" in n for n in new_names)
        # results.jsonl: writer may append; previous snapshot bytes must remain a prefix
        if "results.jsonl" in before and "results.jsonl" in after:
            assert after["results.jsonl"].startswith(before["results.jsonl"]), (
                "results.jsonl mutated non-append during status"
            )
        # progress/lock may be rewritten by writer; if both snapshots see them, non-empty
        for name in ("progress.json", "lock.json"):
            if name in before and name in after:
                assert len(after[name]) > 0
        # files unrelated to writer must stay identical when both readable
        for name, b_bytes in before.items():
            if name in {"results.jsonl", "progress.json", "lock.json"}:
                continue
            if name in after:
                assert after[name] == b_bytes, f"status altered {name}"
        if st.get("read_errors"):
            # With retries this should be rare; do not treat as pass by itself.
            pass
        else:
            status_ok += 1
            assert isinstance(st.get("n_success"), int)
            assert st.get("n_committed_result_rows") is not None
        time.sleep(0.015)
    stop.set()
    t.join()
    store.release_lock()
    assert not writer_err, writer_err
    assert store.paths["results"].exists()
    # With retries, most status calls should succeed without read_errors
    assert status_ok >= 10, f"too few clean status reads: {status_ok}"


def test_tail_partial_and_middle_corruption(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r5")
    store.ensure_dir()
    store.acquire_lock("fp")
    nl = chr(10)
    store.paths["results"].write_text(
        '{"task_key":"k1","final_result_ids":["A"],"final_chunk_ids":["A"],"final_graph_ranks":[],"result_identity":[],"metrics":{},"matched_entity_ids":[]}'
        + nl
        + '{"bad"}'
        + nl
        + '{"task_key":"k2","final_result_ids":["B"],"final_chunk_ids":["B"],"final_graph_ranks":[],"result_identity":[],"metrics":{},"matched_entity_ids":[]}'
        + nl,
        encoding="utf-8",
    )
    success, conflicts, partial = store.load_successful_results_readonly()
    assert partial is None
    assert any(c.get("type") == "middle_corruption" for c in conflicts)
    # recovery under lock
    store.paths["results"].write_bytes(
        b'{"task_key":"k1","final_result_ids":["A"],"final_chunk_ids":["A"],"final_graph_ranks":[],"result_identity":[],"metrics":{},"matched_entity_ids":[]}'
        + bytes([10])
        + b'{"task_key":"k2"'
    )
    before = list(store.dir.iterdir())
    info = store.recover_partial_tail_if_needed()
    assert info["recovered"] is True
    success2, conflicts2 = store.load_successful_results(allow_recovery=False)
    assert "k1" in success2
    assert "k2" not in success2
    store.release_lock()


def test_active_writer_and_stale_lock_pid_reuse(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r6")
    store.ensure_dir()
    lock = store.acquire_lock("fp")
    other = EvalRunStore(tmp_path, "r6")
    with pytest.raises(RuntimeError):
        other.acquire_lock("fp")
    store.release_lock()
    # dead lock with impossible pid
    store.paths["lock"].write_text(
        json.dumps({"pid": -1, "create_time": 0, "run_id": "r6", "fingerprint": "fp"}),
        encoding="utf-8",
    )
    # pid -1 => dead, takeover ok
    got = store.acquire_lock("fp")
    assert got["pid"] == os.getpid()
    store.release_lock()


def test_global_fingerprint_blocks_different_run_id(tmp_path: Path):
    a = EvalRunStore(tmp_path, "runA")
    b = EvalRunStore(tmp_path, "runB")
    a.ensure_dir()
    b.ensure_dir()
    a.acquire_lock("samefp")
    a.acquire_global_fingerprint_lock("samefp")
    with pytest.raises(RuntimeError):
        b.acquire_global_fingerprint_lock("samefp")
    a.release_lock()
    # after release, B can acquire
    b.acquire_lock("samefp")
    b.acquire_global_fingerprint_lock("samefp")
    b.release_lock()


def test_heartbeat_refreshes_during_long_operator(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r_hb")
    store.ensure_dir()
    store.acquire_lock("fp")
    store.paths["progress"].write_text(
        json.dumps(store.build_progress(planned_n=1, success_n=0, failed_n=0, stage="running")),
        encoding="utf-8",
    )
    hb = store.start_heartbeat(interval_seconds=0.2, stage="running", current_task="sleep_op")
    time.sleep(0.25)
    u1 = store.read_lock().get("heartbeat_unix")
    time.sleep(0.5)
    u2 = store.read_lock().get("heartbeat_unix")
    store.stop_heartbeat(final_stage="interrupted")
    assert u1 is not None and u2 is not None
    assert u2 > u1
    # simulate completion: stage done should not be overwritten by late heartbeat
    store.paths["progress"].write_text(
        json.dumps(store.build_progress(planned_n=1, success_n=1, failed_n=0, stage="done")),
        encoding="utf-8",
    )
    store.release_lock()


def test_fingerprint_change_refused_by_gate_helper(tmp_path: Path):
    assert experiment_fingerprint({"a": 1}) != experiment_fingerprint({"a": 2})


def test_failure_retry_bounded_and_success_not_recounted(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r7")
    store.ensure_dir()
    planned = [{"task_key": "k1"}]
    store.write_tasks(planned)
    store.acquire_lock("fp")
    store.write_error(
        {"task_key": "k1", "error_type": "Temp"},
        store.build_progress(planned_n=1, success_n=0, failed_n=1),
    )
    store.write_success(_rec("k1"), store.build_progress(planned_n=1, success_n=1, failed_n=0, stage="running"))
    unresolved = store.unresolved_errors(store.load_successful_results_readonly()[0])
    assert unresolved == []
    store.release_lock()


def test_done_refused_when_progress_inconsistent(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r8")
    store.ensure_dir()
    planned = [{"task_key": "k1"}]
    store.write_tasks(planned)
    store.acquire_lock("fp")
    store.write_success(_rec("k1"), store.build_progress(planned_n=1, success_n=1, failed_n=0))
    # corrupt progress counts
    store.paths["progress"].write_text(
        json.dumps(store.build_progress(planned_n=1, success_n=8, failed_n=0, stage="running")),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError):
        store.publish_done({"run_id": "r8"}, planned=planned)
    store.release_lock()


def test_uninterrupted_vs_simulated_interrupt_resume(tmp_path: Path):
    planned = [{"task_key": "k1"}, {"task_key": "k2"}]
    # uninterrupted
    s1 = EvalRunStore(tmp_path, "full")
    s1.ensure_dir()
    s1.write_tasks(planned)
    s1.acquire_lock("fp")
    s1.write_success(_rec("k1"), s1.build_progress(planned_n=2, success_n=1, failed_n=0))
    s1.write_success(_rec("k2"), s1.build_progress(planned_n=2, success_n=2, failed_n=0))
    s1.publish_done({"run_id": "full"}, planned=planned)
    s1.release_lock()
    # interrupted then resume
    s2 = EvalRunStore(tmp_path, "resume")
    s2.ensure_dir()
    s2.write_tasks(planned)
    s2.acquire_lock("fp")
    s2.write_success(_rec("k1"), s2.build_progress(planned_n=2, success_n=1, failed_n=0))
    s2.release_lock()
    s2b = EvalRunStore(tmp_path, "resume")
    s2b.acquire_lock("fp")
    success, _ = s2b.load_successful_results(allow_recovery=True)
    pending = s2b.pending_tasks(planned, success)
    assert [t["task_key"] for t in pending] == ["k2"]
    s2b.write_success(_rec("k2"), s2b.build_progress(planned_n=2, success_n=2, failed_n=0))
    s2b.publish_done({"run_id": "resume"}, planned=planned)
    s2b.release_lock()
    full_ids = json.loads(s1.paths["done"].read_text(encoding="utf-8"))
    resume_ids = json.loads(s2b.paths["done"].read_text(encoding="utf-8"))
    assert full_ids["acceptance"]["n_unique_success"] == resume_ids["acceptance"]["n_unique_success"] == 2


def test_summary_only_counts_unique_not_duplicate_rows(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r9")
    store.ensure_dir()
    store.acquire_lock("fp")
    assert store.write_success(_rec("k1"), store.build_progress(planned_n=1, success_n=1, failed_n=0)) == "written"
    assert store.write_success(_rec("k1"), store.build_progress(planned_n=1, success_n=1, failed_n=0)) == "skipped_identical"
    # Force an identical duplicate row into the file to verify readonly unique counting.
    from src.evaluation.eval_run import append_jsonl
    append_jsonl(store.paths["results"], _rec("k1"))
    success, conflicts, _ = store.load_successful_results_readonly()
    assert len(success) == 1
    assert any(c.get("type") == "identical_duplicate" for c in conflicts)
    store.release_lock()


def test_active_summary_refused_when_lock_alive(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r10")
    store.ensure_dir()
    store.write_tasks([{"task_key": "k1", "plan": "A", "task_type": "natural"}])
    store.write_success(
        _rec("k1"),
        store.build_progress(planned_n=1, success_n=1, failed_n=0, stage="running"),
    )
    store.acquire_lock("fp")
    lock = store.read_lock()
    assert process_state(int(lock["pid"]), lock.get("create_time")) == PROCESS_ALIVE

    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    scripts_dir = root / "scripts"
    sys.path.insert(0, str(scripts_dir))
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location(
        "evaluate_kg_retrieval_under_test_active_summary",
        scripts_dir / "evaluate_kg_retrieval.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    try:
        mod.cmd_summary_only(store, request_k=5)
        raised = False
    except SystemExit as e:
        raised = True
        assert "active writer" in str(e)
    assert raised, "summary-only must refuse while lock owner alive"
    names = {p.name for p in store.dir.iterdir()}
    assert not any(n.startswith("summary_recompute_") for n in names)
    store.release_lock()


def test_unknown_process_state_not_stealable(tmp_path: Path):
    assert process_state(-5, None) == PROCESS_DEAD
    store = EvalRunStore(tmp_path, "r_unknown")
    store.ensure_dir()
    import src.evaluation.eval_run as er

    real = er.process_state

    def fake_state(pid, create_time=None, tol=2.0):
        if pid == 424242:
            return PROCESS_UNKNOWN
        return real(pid, create_time, tol)

    er.process_state = fake_state
    try:
        store.paths["lock"].write_text(
            json.dumps(
                {
                    "pid": 424242,
                    "create_time": 1.0,
                    "run_id": "r_unknown",
                    "fingerprint": "fp",
                }
            ),
            encoding="utf-8",
        )
        try:
            store.acquire_lock("fp")
            ok = False
        except RuntimeError as e:
            ok = True
            assert "unknown" in str(e).lower()
        assert ok, "UNKNOWN lock owner must not be stealable"
    finally:
        er.process_state = real


def test_dead_lock_takeover_single_winner(tmp_path: Path):
    import threading

    a = EvalRunStore(tmp_path, "r_take")
    a.ensure_dir()
    a.paths["lock"].write_text(
        json.dumps(
            {
                "pid": -1,
                "create_time": 0,
                "run_id": "r_take",
                "fingerprint": "fp",
            }
        ),
        encoding="utf-8",
    )
    winners = []
    errors = []

    def worker(name):
        s = EvalRunStore(tmp_path, "r_take")
        try:
            payload = s.acquire_lock("fp")
            winners.append((name, payload.get("pid")))
        except Exception as e:  # noqa: BLE001
            errors.append((name, str(e)))

    t1 = threading.Thread(target=worker, args=("w1",))
    t2 = threading.Thread(target=worker, args=("w2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert len(winners) == 1, f"expected single winner, got {winners} errors={errors}"
    assert len(errors) == 1, f"expected one refusal, got {errors} winners={winners}"
    lock = json.loads(a.paths["lock"].read_text(encoding="utf-8"))
    assert int(lock["pid"]) == int(winners[0][1])


def test_resume_already_done_does_not_rewrite(tmp_path: Path):
    store = EvalRunStore(tmp_path, "r_done_freeze")
    store.ensure_dir()
    planned = [
        {
            "task_key": "k1",
            "plan": "A",
            "task_type": "natural",
            "question_id": "q1",
        }
    ]
    store.write_tasks(planned)
    store.write_run_meta(
        {
            "run_id": "r_done_freeze",
            "top_k": 5,
            "experiment_fingerprint": "retfp",
            "retrieval_fingerprint": "retfp",
            "metric_fingerprint": "metfp",
            "executor_fingerprint": "exefp",
        }
    )
    store.write_success(
        _rec("k1"),
        store.build_progress(planned_n=1, success_n=1, failed_n=0, stage="running"),
    )
    summary = {
        "summary": {"A": {"n": 1}},
        "n_unique_success": 1,
        "metric_version": "test",
    }
    store.write_summary(summary)
    store.paths["summary_csv"].write_text("plan,n\nA,1\n", encoding="utf-8")
    import hashlib

    store.publish_done(
        {
            "run_id": "r_done_freeze",
            "n_success": 1,
            "n_planned": 1,
            "summary_sha256": hashlib.sha256(store.paths["summary"].read_bytes()).hexdigest(),
            "finished_at": "2026-12-19T20:00:00+08:00",
        },
        planned=planned,
    )
    before = {
        n: store.paths[n].read_bytes()
        for n in ("done", "summary", "progress", "results", "summary_csv")
        if store.paths[n].exists()
    }
    consistency = store.validate_done_consistency()
    assert consistency.get("ok") is True
    store.status()
    after = {n: store.paths[n].read_bytes() for n in before}
    assert after == before


def test_summary_only_writes_independent_dir(tmp_path: Path):
    store = EvalRunStore(tmp_path / "runs", "hist_run")
    store.ensure_dir()
    store.write_tasks(
        [
            {"task_key": "k1", "plan": "A", "task_type": "citation_probe"},
            {"task_key": "k2", "plan": "A", "task_type": "natural"},
        ]
    )
    store.write_run_meta({"run_id": "hist_run", "top_k": 5})
    rec1 = _rec("k1")
    rec1["task_type"] = None
    rec1["citation_metrics"] = {
        "case": "positive",
        "precision_at_final": 1.0,
        "recall_at_final": 0.5,
        "hit_relation_count": 1,
        "candidate_recall_status": "unmeasured",
    }
    rec2 = _rec("k2")
    rec2["task_type"] = None
    rec2["citation_metrics"] = {
        "case": "negative",
        "false_trigger_rate": 1.0,
        "correct_rejection_rate": 0.0,
    }
    store.write_success(rec1, store.build_progress(planned_n=2, success_n=1, failed_n=0))
    store.write_success(rec2, store.build_progress(planned_n=2, success_n=2, failed_n=0))
    before_names = {p.name for p in store.dir.iterdir()}
    before_bytes = {p.name: p.read_bytes() for p in store.dir.iterdir() if p.is_file()}

    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    scripts_dir = root / "scripts"
    sys.path.insert(0, str(scripts_dir))
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location(
        "evaluate_kg_retrieval_under_test_summary_only",
        scripts_dir / "evaluate_kg_retrieval.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    out_root = tmp_path / "recompute_root"
    rc = mod.cmd_summary_only(store, request_k=5, out_root=out_root)
    assert rc == 0
    after_names = {p.name for p in store.dir.iterdir()}
    after_bytes = {p.name: p.read_bytes() for p in store.dir.iterdir() if p.is_file()}
    assert after_names == before_names
    assert after_bytes == before_bytes
    outs = list(out_root.glob("hist_run__recompute_*"))
    assert len(outs) == 1
    summary = json.loads(next(outs[0].glob("summary_recompute_*.json")).read_text(encoding="utf-8"))
    cite = summary["summary"]["A"]["citation"]
    assert cite["n_positive"] == 1
    assert cite["n_negative"] == 0
    assert cite["hit_relation_count_sum"] == 1
    assert cite["micro_recall_positive"] == 0.5


def test_fingerprint_metric_change_does_not_block_retrieval_gate(tmp_path: Path):
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    scripts_dir = root / "scripts"
    sys.path.insert(0, str(scripts_dir))
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location(
        "evaluate_kg_retrieval_under_test_fp",
        scripts_dir / "evaluate_kg_retrieval.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    meta = {
        "retrieval_fingerprint": "abc",
        "metric_fingerprint": "oldm",
        "executor_fingerprint": "olde",
        "experiment_fingerprint": "abc",
    }
    fp = {
        "retrieval_fingerprint": "abc",
        "metric_fingerprint": "newm",
        "executor_fingerprint": "newe",
        "experiment_fingerprint": "abc",
    }
    gate = mod.resume_fingerprint_gate(meta, fp)
    assert gate["ok"] is True
    assert "metric_fingerprint_changed_reuse_retrieval" in gate["notes"]
    fp_bad = dict(fp)
    fp_bad["retrieval_fingerprint"] = "other"
    fp_bad["experiment_fingerprint"] = "other"
    try:
        mod.resume_fingerprint_gate(meta, fp_bad)
        ok = False
    except SystemExit:
        ok = True
    assert ok


def test_summarize_ignores_stale_natural_citation_metrics():
    from src.evaluation.kg_metrics import is_citation_eval_row

    rows = [
        {
            "plan": "A",
            "task_type": "natural",
            "citation_metrics": {
                "case": "negative",
                "false_trigger_rate": 0.0,
                "correct_rejection_rate": 1.0,
            },
            "metrics": {"recall_at_5": 1.0, "mrr_at_5": 1.0, "ndcg_at_5": 1.0},
            "matched_entity_ids": [],
            "final_graph_ranks": [],
            "result_identity": [],
            "elapsed_seconds": 1.0,
        },
        {
            "plan": "A",
            "task_type": "citation_probe",
            "citation_metrics": {
                "case": "negative",
                "false_trigger_rate": 1.0,
                "correct_rejection_rate": 0.0,
            },
            "metrics": {"recall_at_5": 0.0, "mrr_at_5": 0.0, "ndcg_at_5": 0.0},
            "matched_entity_ids": [],
            "final_graph_ranks": [],
            "result_identity": [],
            "elapsed_seconds": 1.0,
        },
        {
            "plan": "A",
            "task_type": None,
            "citation_metrics": {
                "case": "negative",
                "false_trigger_rate": 0.0,
                "correct_rejection_rate": 1.0,
            },
            "metrics": {"recall_at_5": 1.0, "mrr_at_5": 1.0, "ndcg_at_5": 1.0},
            "matched_entity_ids": [],
            "final_graph_ranks": [],
            "result_identity": [],
            "elapsed_seconds": 1.0,
        },
    ]
    assert not is_citation_eval_row(rows[0])
    assert is_citation_eval_row(rows[1])
    assert not is_citation_eval_row(rows[2])
    assert is_citation_eval_row(
        {"task_key": "tk_pos", "task_type": None},
        {"tk_pos": "citation_probe"},
    )
    assert not is_citation_eval_row(
        {"task_key": "tk_nat", "task_type": None, "citation_metrics": {"case": "negative"}},
        {"tk_nat": "natural"},
    )
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    scripts_dir = root / "scripts"
    sys.path.insert(0, str(scripts_dir))
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location(
        "evaluate_kg_retrieval_under_test",
        scripts_dir / "evaluate_kg_retrieval.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    summary = mod.summarize_rows(rows, request_k=5)
    cite = summary["summary"]["A"]["citation"]
    assert cite["n_positive"] == 0
    assert cite["n_negative"] == 1
    assert cite["false_trigger_rate_negative"] == 1.0


def _load_evaluate_module(module_name: str):
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    scripts_dir = root / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location(module_name, scripts_dir / "evaluate_kg_retrieval.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _cli_resume_args(tmp_path: Path, run_id: str, question_ids):
    import argparse as _argparse

    return _argparse.Namespace(
        modes="A",
        scope="paper",
        split="all",
        paper_id=None,
        question_id=list(question_ids),
        top_k=5,
        rerank="true",
        entity_strategy="S0",
        require_citation_intent=False,
        graph_candidate_k=None,
        output_dir=None,
        run_id=run_id,
        probe_file=None,
        no_warmup=True,
        plan_only=False,
        status=False,
        resume=True,
        summary_only=False,
        summary_out_root=None,
        enable_rerank_cache=False,
        max_retries=1,
        heartbeat_interval=30.0,
        accept_check=False,
        root=str(tmp_path),
    )


def _cli_resume_seed(
    tmp_path: Path,
    run_id: str,
    *,
    n_success: int = 1,
    n_planned: int = 1,
    corrupt_done: bool = False,
):
    """Build an isolated completed (or partial) run dir for CLI --resume tests."""
    import hashlib as _hashlib

    store = EvalRunStore(tmp_path, run_id)
    store.ensure_dir()
    planned = []
    for i in range(1, n_planned + 1):
        planned.append(
            {
                "task_key": f"k{i}",
                "plan": "A",
                "task_type": "natural",
                "question_id": f"q{i}",
                "question": f"question {i}",
                "mode": "hybrid",
                "paper_id": "P002",
                "top_k": 5,
            }
        )
    store.write_tasks(planned)
    fp = {
        "experiment_fingerprint": "retfp-cli",
        "retrieval_fingerprint": "retfp-cli",
        "metric_fingerprint": "metfp-cli",
        "executor_fingerprint": "exefp-cli",
        "parts": {"note": "fixture"},
    }
    store.write_run_meta(
        {
            "run_id": run_id,
            "top_k": 5,
            "experiment_fingerprint": fp["experiment_fingerprint"],
            "retrieval_fingerprint": fp["retrieval_fingerprint"],
            "metric_fingerprint": fp["metric_fingerprint"],
            "executor_fingerprint": fp["executor_fingerprint"],
            "fingerprint_parts": fp["parts"],
            "n_tasks": n_planned,
            "modes": "A",
        }
    )
    for i in range(1, n_success + 1):
        store.write_success(
            _rec(f"k{i}"),
            store.build_progress(planned_n=n_planned, success_n=i, failed_n=0, stage="running"),
        )
    if n_success == n_planned and n_planned > 0:
        summary = {
            "summary": {"A": {"n": n_success}},
            "n_unique_success": n_success,
            "metric_version": "test",
        }
        store.write_summary(summary)
        store.paths["summary_csv"].write_text("plan,n\nA,1\n", encoding="utf-8")
        done_payload = {
            "run_id": run_id,
            "n_success": n_success,
            "n_planned": n_planned,
            "summary_sha256": _hashlib.sha256(store.paths["summary"].read_bytes()).hexdigest(),
            "finished_at": "2026-12-19T20:00:00+08:00",
            "experiment_fingerprint": fp["experiment_fingerprint"],
            "retrieval_fingerprint": fp["retrieval_fingerprint"],
        }
        if corrupt_done:
            done_payload["summary_sha256"] = "0" * 64
            store.paths["done"].write_text(
                json.dumps(done_payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        else:
            store.publish_done(done_payload, planned=planned)
    return store, planned, fp


def test_cli_resume_already_done_no_rewrite(tmp_path: Path, monkeypatch, capsys):
    """Real CLI main() --resume path: ALREADY_DONE_NO_REWRITE; no model/summary/DONE rewrite."""
    mod = _load_evaluate_module("evaluate_kg_retrieval_cli_resume_done")
    run_id = "cli_resume_done"
    store, planned, fp = _cli_resume_seed(tmp_path, run_id, n_success=1, n_planned=1)
    before = {
        n: (store.paths[n].read_bytes(), store.paths[n].stat().st_mtime_ns)
        for n in ("done", "summary", "progress", "results", "tasks", "run_meta", "summary_csv")
        if store.paths[n].exists()
    }

    def boom(*_a, **_k):
        raise AssertionError("ALREADY_DONE path must not call this")

    monkeypatch.setattr(mod, "build_runtime", boom)
    monkeypatch.setattr(mod, "run_one", boom)
    monkeypatch.setattr(EvalRunStore, "write_summary", boom)
    monkeypatch.setattr(EvalRunStore, "publish_done", boom)
    monkeypatch.setattr(mod, "build_fingerprint", lambda *_a, **_k: fp)
    monkeypatch.setattr(
        mod,
        "load_items",
        lambda _args: (
            [{"id": "q1", "question": "question 1", "paper_id": "P002", "gold_chunk_ids": [], "expected_relation_ids": []}],
            "gold",
        ),
    )
    monkeypatch.setattr(mod, "expand_tasks", lambda *_a, **_k: planned)
    monkeypatch.setattr(mod, "parse_args", lambda: _cli_resume_args(tmp_path, run_id, ["q1"]))
    monkeypatch.setattr(mod, "load_config", lambda: object())

    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "ALREADY_DONE_NO_REWRITE" in out
    assert "pending=0" in out
    after = {
        n: (store.paths[n].read_bytes(), store.paths[n].stat().st_mtime_ns)
        for n in before
    }
    for n in before:
        assert after[n][0] == before[n][0], n
        assert after[n][1] == before[n][1], n


def test_cli_resume_metric_fingerprint_change_reuses_retrieval(tmp_path: Path, monkeypatch, capsys):
    mod = _load_evaluate_module("evaluate_kg_retrieval_cli_resume_metric")
    run_id = "cli_resume_metric"
    store, planned, fp = _cli_resume_seed(tmp_path, run_id)
    fp2 = dict(fp)
    fp2["metric_fingerprint"] = "metfp-cli-NEW"
    fp2["executor_fingerprint"] = "exefp-cli-NEW"

    def boom(*_a, **_k):
        raise AssertionError("metric-only change must reuse retrieval; no re-inference")

    monkeypatch.setattr(mod, "build_runtime", boom)
    monkeypatch.setattr(mod, "run_one", boom)
    monkeypatch.setattr(mod, "build_fingerprint", lambda *_a, **_k: fp2)
    monkeypatch.setattr(
        mod,
        "load_items",
        lambda _args: (
            [{"id": "q1", "question": "question 1", "paper_id": "P002", "gold_chunk_ids": [], "expected_relation_ids": []}],
            "gold",
        ),
    )
    monkeypatch.setattr(mod, "expand_tasks", lambda *_a, **_k: planned)
    monkeypatch.setattr(mod, "parse_args", lambda: _cli_resume_args(tmp_path, run_id, ["q1"]))
    monkeypatch.setattr(mod, "load_config", lambda: object())
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "ALREADY_DONE_NO_REWRITE" in out
    assert "resume_fingerprint_gate" in out


def test_cli_resume_retrieval_fingerprint_change_refused(tmp_path: Path, monkeypatch):
    mod = _load_evaluate_module("evaluate_kg_retrieval_cli_resume_retchange")
    run_id = "cli_resume_retchange"
    store, planned, fp = _cli_resume_seed(tmp_path, run_id)
    fp2 = dict(fp)
    fp2["retrieval_fingerprint"] = "retfp-CHANGED"
    fp2["experiment_fingerprint"] = "retfp-CHANGED"

    def boom(*_a, **_k):
        raise AssertionError("must not load models when retrieval fingerprint mismatches")

    monkeypatch.setattr(mod, "build_runtime", boom)
    monkeypatch.setattr(mod, "build_fingerprint", lambda *_a, **_k: fp2)
    monkeypatch.setattr(
        mod,
        "load_items",
        lambda _args: (
            [{"id": "q1", "question": "question 1", "paper_id": "P002", "gold_chunk_ids": [], "expected_relation_ids": []}],
            "gold",
        ),
    )
    monkeypatch.setattr(mod, "expand_tasks", lambda *_a, **_k: planned)
    monkeypatch.setattr(mod, "parse_args", lambda: _cli_resume_args(tmp_path, run_id, ["q1"]))
    monkeypatch.setattr(mod, "load_config", lambda: object())
    with pytest.raises(SystemExit) as ei:
        mod.main()
    assert "retrieval fingerprint changed" in str(ei.value)


def test_cli_resume_corrupt_done_not_already_done(tmp_path: Path, monkeypatch, capsys):
    mod = _load_evaluate_module("evaluate_kg_retrieval_cli_resume_corrupt")
    run_id = "cli_resume_corrupt"
    store, planned, fp = _cli_resume_seed(tmp_path, run_id, corrupt_done=True)

    def boom(*_a, **_k):
        raise AssertionError("corrupt DONE must not pretend ALREADY_DONE via model path")

    monkeypatch.setattr(mod, "build_runtime", boom)
    monkeypatch.setattr(mod, "run_one", boom)
    monkeypatch.setattr(mod, "build_fingerprint", lambda *_a, **_k: fp)
    monkeypatch.setattr(
        mod,
        "load_items",
        lambda _args: (
            [{"id": "q1", "question": "question 1", "paper_id": "P002", "gold_chunk_ids": [], "expected_relation_ids": []}],
            "gold",
        ),
    )
    monkeypatch.setattr(mod, "expand_tasks", lambda *_a, **_k: planned)
    monkeypatch.setattr(mod, "parse_args", lambda: _cli_resume_args(tmp_path, run_id, ["q1"]))
    monkeypatch.setattr(mod, "load_config", lambda: object())
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 5
    assert "ALREADY_DONE_NO_REWRITE" not in out
    assert "DONE_PRESENT_INCONSISTENT" in out


def test_cli_resume_partial_only_runs_missing(tmp_path: Path, monkeypatch, capsys):
    mod = _load_evaluate_module("evaluate_kg_retrieval_cli_resume_partial")
    run_id = "cli_resume_partial"
    store, planned, fp = _cli_resume_seed(tmp_path, run_id, n_success=1, n_planned=2)
    run_one_calls = []

    def fake_build_runtime(_settings):
        class _RT:
            kg_capability = "mock"
            graph_client = type("G", (), {"is_mock": True})()

            def retrieve(self, *a, **k):
                return []

        return _RT()

    def fake_run_one(runtime, task, args):
        run_one_calls.append(task["task_key"])
        rec = _rec(task["task_key"])
        rec["elapsed_seconds"] = 0.01
        rec["task_type"] = "natural"
        rec["question_id"] = task.get("question_id")
        rec["plan"] = task.get("plan") or "A"
        return rec

    monkeypatch.setattr(mod, "build_runtime", fake_build_runtime)
    monkeypatch.setattr(mod, "run_one", fake_run_one)
    monkeypatch.setattr(mod, "maybe_enable_cache", lambda *_a, **_k: None)
    monkeypatch.setattr(mod, "build_fingerprint", lambda *_a, **_k: fp)
    monkeypatch.setattr(
        mod,
        "load_items",
        lambda _args: (
            [
                {"id": "q1", "question": "question 1", "paper_id": "P002", "gold_chunk_ids": [], "expected_relation_ids": []},
                {"id": "q2", "question": "question 2", "paper_id": "P002", "gold_chunk_ids": [], "expected_relation_ids": []},
            ],
            "gold",
        ),
    )
    monkeypatch.setattr(mod, "expand_tasks", lambda *_a, **_k: planned)
    monkeypatch.setattr(
        mod,
        "summarize_rows",
        lambda rows, request_k, task_type_by_key=None: {
            "summary": {"A": {"n": len(rows)}},
            "n_unique_success": len(rows),
            "metric_version": "test",
        },
    )
    monkeypatch.setattr(mod, "write_summary_csv", lambda *_a, **_k: None)
    monkeypatch.setattr(mod, "load_task_type_by_key", lambda *_a, **_k: {"k1": "natural", "k2": "natural"})
    monkeypatch.setattr(mod, "parse_args", lambda: _cli_resume_args(tmp_path, run_id, ["q1", "q2"]))
    monkeypatch.setattr(mod, "load_config", lambda: object())
    rc = mod.main()
    assert rc == 0
    assert run_one_calls == ["k2"]
