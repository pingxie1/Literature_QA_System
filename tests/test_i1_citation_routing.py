"""K1-I1: 图最低配额、意图分类、结构化图证据与评测接线。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.evaluation.eval_run import task_key
from src.generation.prompt_builder import build_prompt, render_evidence_body
from src.retrieval.entity_strategy import (
    classify_citation_intent,
    detect_citation_intent,
)
from src.retrieval.graph_quota import apply_graph_min_slots, should_enable_graph_quota
from src.schemas.retrieval import RetrievalResult, SourceType


def _text(rid: str, paper: str = "P002") -> RetrievalResult:
    return RetrievalResult(
        result_id=rid,
        source_type=SourceType.VECTOR,
        content=f"text body {rid}",
        score=0.5,
        paper_id=paper,
        chunk_id=f"{paper}:c0001",
        evidence=f"text body {rid}",
        metadata={},
    )


def _graph(rid: str, relation_id: str, paper: str = "P002", **meta) -> RetrievalResult:
    base = {
        "relation_id": relation_id,
        "relation_type": "CITES",
        "source_id": f"{paper}_PAPER",
        "target_id": "P999_PAPER",
        "source_name": "Source Paper Name",
        "target_name": f"Target {relation_id}",
        "hops": 1,
        "review_key": f"rk:{relation_id}",
    }
    base.update(meta)
    return RetrievalResult(
        result_id=rid,
        source_type=SourceType.GRAPH,
        content=f"Source Paper Name -[CITES]-> Target {relation_id}. 证据：$[10]$",
        score=0.1,
        paper_id=paper,
        chunk_id=None,
        evidence="$[10]$",
        entity_ids=[f"{paper}_PAPER", "P999_PAPER"],
        metadata=base,
    )


def test_graph_min_slots_zero_keeps_order():
    ranked = [_text("t1"), _text("t2"), _graph("graph:R1", "R1"), _text("t3")]
    out, d = apply_graph_min_slots(ranked, top_k=3, graph_min_slots=0, enable=False)
    assert [x.result_id for x in out] == ["t1", "t2", "graph:R1"]
    assert d.enabled is False


def test_already_satisfied_unchanged():
    ranked = [
        _graph("graph:R1", "R1"),
        _graph("graph:R2", "R2"),
        _graph("graph:R3", "R3"),
        _text("t1"),
    ]
    out, d = apply_graph_min_slots(
        ranked, top_k=3, graph_min_slots=3, enable=True, enable_reason="quota_gates_passed"
    )
    assert [x.result_id for x in out] == ["graph:R1", "graph:R2", "graph:R3"]
    assert d.reason == "quota_gates_passed" or d.reason == "already_satisfied" or d.enabled


def test_backfill_replaces_lowest_texts():
    ranked = [
        _text("t1"),
        _text("t2"),
        _text("t3"),
        _text("t4"),
        _text("t5"),
        _graph("graph:R1", "R1"),
        _graph("graph:R2", "R2"),
        _graph("graph:R3", "R3"),
    ]
    out, d = apply_graph_min_slots(
        ranked, top_k=5, graph_min_slots=3, enable=True, enable_reason="quota_gates_passed"
    )
    assert len(out) == 5
    gids = [x.result_id for x in out if x.source_type == SourceType.GRAPH]
    assert gids == ["graph:R1", "graph:R2", "graph:R3"]
    assert "t1" in [x.result_id for x in out]
    assert "t2" in [x.result_id for x in out]
    assert set(d.replaced_text_ids) == {"t3", "t4", "t5"}
    assert set(d.added_graph_ids) == {"graph:R1", "graph:R2", "graph:R3"}


def test_insufficient_graph_candidates_no_duplicate():
    ranked = [_text("t1"), _text("t2"), _text("t3"), _graph("graph:R1", "R1")]
    out, d = apply_graph_min_slots(ranked, top_k=3, graph_min_slots=3, enable=True)
    assert len(out) == 3
    assert len([x for x in out if x.source_type == SourceType.GRAPH]) == 1
    assert d.available_unique_graph == 1
    assert d.target_graph_count == 1


def test_never_exceed_top_k():
    ranked = [_text(f"t{i}") for i in range(10)] + [_graph(f"graph:R{i}", f"R{i}") for i in range(10)]
    out, _ = apply_graph_min_slots(ranked, top_k=5, graph_min_slots=3, enable=True)
    assert len(out) == 5


def test_no_intent_gate():
    ok, reason = should_enable_graph_quota(
        graph_min_slots=3,
        citation_intent_outbound=False,
        explicit_paper_id="P002",
        unique_source_paper_resolved=True,
        kg_ready=True,
        has_legal_outbound_graph_candidates=True,
    )
    assert ok is False
    assert reason == "no_outbound_citation_intent"


def test_uncovered_no_forge():
    ranked = [_text("t1"), _text("t2"), _text("t3")]
    out, d = apply_graph_min_slots(ranked, top_k=3, graph_min_slots=3, enable=True)
    assert all(x.source_type != SourceType.GRAPH for x in out)
    assert d.target_graph_count == 0


def test_duplicate_relation_id_not_repeated():
    ranked = [
        _text("t1"),
        _text("t2"),
        _graph("graph:R1", "R1"),
        _graph("graph:R1b", "R1"),  # same relation_id
        _graph("graph:R2", "R2"),
        _graph("graph:R3", "R3"),
    ]
    out, d = apply_graph_min_slots(ranked, top_k=3, graph_min_slots=3, enable=True)
    rels = [x.metadata["relation_id"] for x in out if x.source_type == SourceType.GRAPH]
    assert len(rels) == len(set(rels))
    assert d.available_unique_graph == 3


def test_text_relative_order_preserved():
    ranked = [
        _text("t1"),
        _text("t2"),
        _text("t3"),
        _text("t4"),
        _graph("graph:R1", "R1"),
        _graph("graph:R2", "R2"),
    ]
    out, _ = apply_graph_min_slots(ranked, top_k=4, graph_min_slots=2, enable=True)
    texts = [x.result_id for x in out if x.source_type != SourceType.GRAPH]
    assert texts == sorted(texts, key=["t1", "t2", "t3", "t4"].index)


def test_negative_slots_treated_disabled():
    ranked = [_text("t1"), _graph("graph:R1", "R1")]
    out, d = apply_graph_min_slots(ranked, top_k=2, graph_min_slots=-3, enable=True)
    assert d.enabled is False
    assert [x.result_id for x in out] == ["t1", "graph:R1"]


def test_intent_cases():
    assert classify_citation_intent("这篇论文引用了哪些工作？") == "outbound"
    assert classify_citation_intent("本文引用了哪些论文？") == "outbound"
    assert classify_citation_intent("哪些论文引用了本文？") == "inbound"
    assert classify_citation_intent("这篇论文的训练目标是什么？") == "none"
    assert classify_citation_intent("请不要列出参考文献。") == "negated"
    assert classify_citation_intent("什么是 RAG？") == "none"
    assert classify_citation_intent("参考文献格式应如何设置？") == "format"
    # D baseline boolean may still be true for reverse/negation-ish phrases
    assert detect_citation_intent("这篇论文引用了哪些工作？") is True


def test_structured_prompt_keeps_titles_and_default_unchanged():
    g = _graph("graph:P002_R025", "P002_R025", source_name="Lewis et al.", target_name="DPR Paper")
    legacy = render_evidence_body(g, structured_graph_evidence=False)
    assert legacy == "$[10]$"
    structured = render_evidence_body(g, structured_graph_evidence=True)
    assert "Lewis et al." in structured
    assert "DPR Paper" in structured
    assert "CITES" in structured
    assert "$[10]$" in structured
    msgs = build_prompt("q", [g], structured_graph_evidence=True)
    body = msgs[1]["content"]
    assert "DPR Paper" in body
    assert "来源论文：Lewis et al." in body
    # default path unaffected for text
    t = _text("vector:P002:c0001")
    assert render_evidence_body(t, structured_graph_evidence=True) == t.evidence


def test_task_key_distinguishes_q3_and_keeps_d_compatible():
    base = {
        "question_id": "cite:P002:scope_nl",
        "question": "这篇论文引用了哪些工作？",
        "scope": "paper",
        "paper_id": "P002",
        "mode": "hybrid_kg",
        "entity_strategy": "S1",
        "citation_intent_strategy": "require",
        "require_citation_intent": True,
        "top_k": 5,
        "vector_candidate_k": 5,
        "bm25_candidate_k": 5,
        "graph_candidate_k": 30,
        "graph_hops": "config_graph_max_hops",
        "rerank": True,
        "repeat_index": 0,
        "task_type": "items_file",
    }
    d_key = task_key({**base, "graph_min_slots": 0})
    d_key_omit = task_key(base)
    q3_key = task_key({**base, "graph_min_slots": 3})
    assert d_key == d_key_omit
    assert d_key != q3_key


def test_same_name_different_relation_ids_not_merged():
    ranked = [
        _text("t1"),
        _graph("graph:R1", "R1", target_name="Same Title"),
        _graph("graph:R2", "R2", target_name="Same Title"),
        _graph("graph:R3", "R3", target_name="Same Title"),
        _text("t2"),
    ]
    out, _ = apply_graph_min_slots(ranked, top_k=3, graph_min_slots=3, enable=True)
    assert len(out) == 3
    assert {x.metadata["relation_id"] for x in out} == {"R1", "R2", "R3"}


def test_direction_metadata_preserved():
    g = _graph("graph:R1", "R1", source_id="P002_PAPER", target_id="P010_PAPER")
    ranked = [_text("t1"), _text("t2"), g]
    out, _ = apply_graph_min_slots(ranked, top_k=2, graph_min_slots=1, enable=True)
    kept = [x for x in out if x.source_type == SourceType.GRAPH][0]
    assert kept.metadata["source_id"] == "P002_PAPER"
    assert kept.metadata["target_id"] == "P010_PAPER"
    assert kept.metadata["relation_type"] == "CITES"


def _load_eval_module(name: str = "evaluate_kg_retrieval_i1_tests"):
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    scripts_dir = root / "scripts"
    for p in (str(scripts_dir), str(root)):
        if p not in sys.path:
            sys.path.insert(0, p)
    spec = importlib.util.spec_from_file_location(name, scripts_dir / "evaluate_kg_retrieval.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _paper_entities():
    from src.schemas.entity import Entity, EntityType

    return [
        Entity(
            entity_id="P002_PAPER",
            entity_type=EntityType.PAPER,
            canonical_name="Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
            aliases=[],
        )
    ]


def test_strict_strategy_resolve_blocks_non_outbound_and_global():
    from src.retrieval.entity_matcher import EntityMatcher
    from src.retrieval.entity_strategy import resolve_entities

    matcher = EntityMatcher(_paper_entities())
    ok = resolve_entities(
        "这篇论文引用了哪些工作？", matcher=matcher, strategy="S", paper_id="P002"
    )
    assert [e.entity_id for e in ok.entities] == ["P002_PAPER"]
    assert ok.reason == "strict_outbound_paper_scope_source_entity"
    assert ok.citation_intent_class == "outbound"

    cases = {
        "哪些论文引用了本文？": "strict_blocked_inbound",
        "请不要列出参考文献。": "strict_blocked_negated",
        "参考文献格式应如何设置？": "strict_blocked_format",
        "本文的训练目标是什么？": "strict_blocked_none",
        "这两篇论文引用了哪些工作？": "strict_blocked_ambiguous_query",
        "P002 和 P008 引用了哪些工作？": "strict_blocked_ambiguous_query",
    }
    for q, reason in cases.items():
        res = resolve_entities(q, matcher=matcher, strategy="S3", paper_id="P002")
        assert res.entities == [], q
        assert res.reason == reason, (q, res.reason)

    global_res = resolve_entities(
        "这篇论文引用了哪些工作？", matcher=matcher, strategy="S", paper_id=None
    )
    assert global_res.entities == []
    assert global_res.reason == "strict_blocked_no_paper_scope"
    assert global_res.paper_scope_used is None

    uncovered = resolve_entities(
        "这篇论文引用了哪些工作？", matcher=matcher, strategy="S", paper_id="P001"
    )
    assert uncovered.entities == []
    assert uncovered.reason == "strict_paper_scope_unmapped_or_ambiguous"


def test_strict_pipeline_blocks_graph_before_query_and_keeps_text(tmp_path, monkeypatch):
    from src.config.settings import load_config
    from src.generation.llm_cache import LLMResponseCache
    from src.generation.llm_client import MockLLM
    from src.knowledge_graph.status import KGCapability
    from src.pipeline import qa_pipeline as qp
    from src.pipeline.qa_pipeline import QAPipeline
    from src.retrieval.entity_matcher import EntityMatcher
    from src.schemas.retrieval import RetrievalResult, SourceType

    settings = load_config()
    settings.retrieval.rerank.enabled = False
    settings.retrieval.definition_channel.enabled = False
    text = RetrievalResult(
        result_id="vector:P002:c0001",
        source_type=SourceType.VECTOR,
        content="text body",
        score=0.9,
        paper_id="P002",
        chunk_id="P002:c0001",
        evidence="text body",
        metadata={},
    )
    calls = {"graph": 0}

    def fake_graph(*_a, **_k):
        calls["graph"] += 1
        return []

    monkeypatch.setattr(qp, "vector_search", lambda *_a, **_k: [text])
    monkeypatch.setattr(qp, "bm25_search", lambda *_a, **_k: [text])
    monkeypatch.setattr(qp, "graph_search", fake_graph)
    monkeypatch.setattr(qp, "kg_capability", lambda _client: KGCapability.READY)
    pipe = QAPipeline(
        settings=settings,
        vector_searcher=object(),
        bm25_searcher=object(),
        entity_matcher=EntityMatcher(_paper_entities()),
        graph_client=object(),
        llm=MockLLM(),
        cache=LLMResponseCache(tmp_path / "llm.json", enabled=False),
    )

    # inbound: strict route must not reach graph_search
    res = pipe.retrieve(
        "哪些论文引用了本文？",
        "hybrid_kg",
        top_k=5,
        paper_id="P002",
        entity_strategy="S3",
        require_citation_intent=True,
        graph_min_slots=3,
        record_stages=True,
    )
    assert calls["graph"] == 0
    assert [r.chunk_id for r in res] == ["P002:c0001"]
    assert pipe.last_entity_resolve.reason == "strict_blocked_inbound"
    assert pipe.last_quota_decision.enabled is False
    assert pipe.last_candidate_depth["graph_query_attempted"] is False
    assert pipe.last_retrieval_stages["graph_candidate_ids"] == []
    assert pipe.last_retrieval_stages["full_ranked_snapshot"]

    # global scope must not hide paper_id: no graph query even for outbound text
    pipe.retrieve(
        "这篇论文引用了哪些工作？",
        "hybrid_kg",
        top_k=5,
        paper_id=None,
        entity_strategy="S",
        require_citation_intent=True,
    )
    assert calls["graph"] == 0
    assert pipe.last_entity_resolve.reason == "strict_blocked_no_paper_scope"
    assert pipe.last_entity_resolve.paper_scope_used is None

    # covered outbound with explicit paper scope does reach graph channel
    pipe.retrieve(
        "这篇论文引用了哪些工作？",
        "hybrid_kg",
        top_k=5,
        paper_id="P002",
        entity_strategy="S",
        require_citation_intent=True,
    )
    assert calls["graph"] == 1
    assert pipe.last_entity_resolve.reason == "strict_outbound_paper_scope_source_entity"

    # KG unavailable keeps text fallback without graph query
    monkeypatch.setattr(qp, "kg_capability", lambda _client: KGCapability.UNAVAILABLE)
    pipe.retrieve(
        "这篇论文引用了哪些工作？",
        "hybrid_kg",
        top_k=5,
        paper_id="P002",
        entity_strategy="S3",
        require_citation_intent=True,
        graph_min_slots=3,
    )
    assert calls["graph"] == 1
    assert pipe.last_graph_degradation and "图谱不可用" in pipe.last_graph_degradation
    assert pipe.last_quota_decision.enabled is False


def test_structured_graph_prompt_single_id_and_no_review_key():
    g = _graph(
        "graph:P002_R025",
        "P002_R025",
        source_name="RAG Paper",
        target_name="SearchQA Paper",
    )
    msgs = build_prompt("这篇论文引用了哪些工作？", [g], structured_graph_evidence=True)
    body = msgs[1]["content"]
    assert body.count("[graph:P002_R025]") == 1
    assert body.count("graph:P002_R025") == 1
    assert "review_key" not in body
    assert "relation:P002_R025" not in body
    assert "来源论文：RAG Paper" in body
    assert "目标论文：SearchQA Paper" in body
    assert "关系：CITES（来源论文引用目标论文）" in body
    assert "原始证据：$[10]$" in body
    assert "UNKNOWN_SOURCE" not in body and "UNKNOWN_TARGET" not in body
    rendered = render_evidence_body(g, structured_graph_evidence=True)
    assert "[graph:" not in rendered


def test_quota_snapshot_recompute_matches_apply():
    from src.retrieval.graph_quota import (
        recompute_quota_from_snapshot,
        restore_ranked_from_snapshot,
        snapshot_ranked,
    )

    ranked = [
        _text("t1"),
        _text("t2"),
        _graph("graph:R1", "R1"),
        _text("t3"),
        _text("t4"),
        _text("t5"),
        _graph("graph:R2", "R2"),
        _graph("graph:R3", "R3"),
        _graph("graph:R4", "R4"),
    ]
    snap = snapshot_ranked(ranked)
    restored = restore_ranked_from_snapshot(snap)
    for slots in (0, 1, 2, 3, 5):
        real, decision = apply_graph_min_slots(
            ranked, top_k=5, graph_min_slots=slots, enable=(slots > 0), enable_reason="quota_gates_passed"
        )
        off = recompute_quota_from_snapshot(
            snap, top_k=5, graph_min_slots=slots, enable=(slots > 0), enable_reason="quota_gates_passed"
        )
        assert off["after_ids"] == [x.result_id for x in real]
        assert off["replaced_text_ids"] == list(decision.replaced_text_ids)
        assert [x.result_id for x in restored] == [x.result_id for x in ranked]


def test_task_generation_separates_source_type_and_candidate_depth():
    from types import SimpleNamespace

    mod = _load_eval_module("evaluate_kg_retrieval_i1_tasks")
    items = [
        {
            "id": "q_nat",
            "paper_id": "P002",
            "question": "指标定义是什么？",
            "gold_chunk_ids": ["P002:c0045"],
        },
        {
            "id": "cite:P002:scope_nl",
            "paper_id": "P002",
            "type": "paper_scope_nl_citation",
            "question": "这篇论文引用了哪些工作？",
            "expected_relation_ids": ["P002_R025"],
        },
        {
            "id": "cite:neg:no_intent_body",
            "paper_id": "P002",
            "type": "no_citation_intent",
            "question": "模型的训练目标是什么？",
            "expected_relation_ids": [],
        },
    ]
    args = SimpleNamespace(
        modes="A,S,S3",
        scope="paper",
        split="all",
        paper_id=None,
        question_id=None,
        top_k=5,
        rerank="true",
        entity_strategy="S0",
        require_citation_intent=False,
        graph_candidate_k=30,
        graph_min_slots=0,
        graph_hops=None,
        task_spec=None,
        record_stages=True,
        items_file="x.json",
        probe_file=None,
    )
    settings = SimpleNamespace(
        retrieval=SimpleNamespace(rerank=SimpleNamespace(enabled=True, candidate_k=30))
    )
    plans = mod.resolve_plans(args)
    tasks = mod.expand_tasks(args, items, plans, "items_file", settings)
    assert len(tasks) == 9
    nat = [t for t in tasks if t["question_id"] == "q_nat"]
    assert all(t["task_type"] == "natural" and t["task_case"] == "natural" for t in nat)
    assert all(t["data_source"] == "items_file" for t in tasks)
    pos = [t for t in tasks if t["question_id"] == "cite:P002:scope_nl"]
    neg = [t for t in tasks if t["question_id"] == "cite:neg:no_intent_body"]
    assert all(t["task_type"] == "citation_probe" for t in pos + neg)
    assert all(t["task_case"] == "citation_positive" for t in pos)
    assert all(t["task_case"] == "citation_negative" for t in neg)
    assert all(t["vector_candidate_k"] == 30 and t["bm25_candidate_k"] == 30 for t in tasks)
    s3 = [t for t in tasks if t["plan"] == "S3"]
    assert all(t["entity_strategy"] == "S3" and t["graph_min_slots"] == 3 for t in s3)
    assert all(t["require_citation_intent"] is True for t in s3)
    s_plan = [t for t in tasks if t["plan"] == "S"]
    assert all(t["graph_min_slots"] == 0 and t["entity_strategy"] == "S" for t in s_plan)

    args_no_rerank = SimpleNamespace(**{**vars(args), "rerank": "false"})
    tasks_nr = mod.expand_tasks(args_no_rerank, items, plans, "items_file", settings)
    assert all(t["vector_candidate_k"] == 5 for t in tasks_nr)

    args_cfg = SimpleNamespace(**{**vars(args), "rerank": "config"})
    tasks_cfg = mod.expand_tasks(args_cfg, items, plans, "items_file", settings)
    assert all(t["vector_candidate_k"] == 30 for t in tasks_cfg)


def test_mixed_summary_separates_natural_and_citation_denominators():
    mod = _load_eval_module("evaluate_kg_retrieval_i1_summary")
    rows = [
        {
            "plan": "S",
            "task_type": "natural",
            "task_case": "natural",
            "data_source": "items_file",
            "question_id": "q_nat",
            "gold_chunk_ids": ["P002:c0045"],
            "metrics": {"recall_at_5": 1.0, "mrr_at_5": 1.0, "ndcg_at_5": 1.0},
            "final_graph_ranks": [],
            "matched_entity_ids": [],
            "result_identity": [],
            "elapsed_seconds": 2.0,
        },
        {
            "plan": "S",
            "task_type": "citation_probe",
            "task_case": "citation_positive",
            "data_source": "items_file",
            "question_id": "cite:p1",
            "expected_relation_ids": ["R1", "R2", "R3"],
            "citation_metrics": {
                "case": "positive",
                "precision_at_final": 0.5,
                "recall_at_final": 1.0 / 3.0,
                "hit_relation_count": 1,
                "got_relation_ids": ["R1", "R9"],
                "candidate_recall_status": "unmeasured",
            },
            "quota": {"replaced_text_ids": ["t1", "t2"]},
            "metrics": {},
            "final_graph_ranks": [{"relation_id": "R1"}, {"relation_id": "R9"}],
            "matched_entity_ids": ["P002_PAPER"],
            "result_identity": [],
            "elapsed_seconds": 4.0,
        },
        {
            "plan": "S",
            "task_type": "citation_probe",
            "task_case": "citation_positive",
            "data_source": "items_file",
            "question_id": "cite:p2",
            "expected_relation_ids": ["R4", "R5"],
            "citation_metrics": {
                "case": "positive",
                "precision_at_final": 0.0,
                "recall_at_final": 0.0,
                "hit_relation_count": 0,
                "got_relation_ids": [],
                "candidate_recall_status": "unmeasured",
            },
            "quota": {"replaced_text_ids": ["t3"]},
            "metrics": {},
            "final_graph_ranks": [],
            "matched_entity_ids": ["P002_PAPER"],
            "result_identity": [],
            "elapsed_seconds": 6.0,
        },
        {
            "plan": "S",
            "task_type": "citation_probe",
            "task_case": "citation_negative",
            "data_source": "items_file",
            "question_id": "cite:n1",
            "expected_relation_ids": [],
            "citation_metrics": {
                "case": "negative",
                "false_trigger_rate": 0.0,
                "correct_rejection_rate": 1.0,
                "got_relation_ids": [],
                "recall_at_final": None,
                "precision_at_final": None,
            },
            "quota": {"replaced_text_ids": []},
            "metrics": {},
            "final_graph_ranks": [],
            "matched_entity_ids": [],
            "result_identity": [],
            "elapsed_seconds": 1.0,
        },
    ]
    out = mod.summarize_rows(rows, request_k=5)
    s = out["summary"]["S"]
    assert s["task_mix"]["natural"] == 1
    assert s["task_mix"]["citation_positive"] == 2
    assert s["task_mix"]["citation_negative"] == 1
    assert s["task_mix"]["data_sources"] == {"items_file": 4}
    assert s["natural"]["n"] == 1 and s["natural"]["mean_recall_at_k_primary"] == 1.0
    c = s["citation"]
    assert c["n_positive"] == 2 and c["n_negative"] == 1
    assert c["expected_relation_count_sum"] == 5  # includes zero-recall positive row
    assert abs(c["macro_recall_positive"] - ((1 / 3) + 0.0) / 2) < 1e-9
    assert abs(c["micro_recall_positive"] - 1 / 5) < 1e-9
    assert c["hit_relation_count_sum"] == 1
    assert c["question_hit_count_positive"] == 1
    assert abs(c["question_hit_rate_positive"] - 0.5) < 1e-9
    assert abs(c["micro_precision_positive"] - 1 / 2) < 1e-9
    assert c["replaced_text_slots_sum"] == 3
    assert abs(c["mean_replaced_text_slots_citation"] - 1.0) < 1e-9
    assert c["false_trigger_rate_negative"] == 0.0
    assert abs(c["mean_elapsed_seconds_citation"] - 11.0 / 3) < 1e-9


def test_fingerprint_includes_graph_quota_and_effective_task_spec(tmp_path):
    from types import SimpleNamespace

    mod = _load_eval_module("evaluate_kg_retrieval_i1_fp")
    assert "src/retrieval/graph_quota.py" in mod.retrieval_code_hashes()
    items = [
        {
            "id": "cite:P002:scope_nl",
            "paper_id": "P002",
            "type": "paper_scope_nl_citation",
            "question": "这篇论文引用了哪些工作？",
            "expected_relation_ids": ["P002_R025"],
        }
    ]
    args = SimpleNamespace(
        modes="D,S,S3",
        scope="paper",
        split="all",
        paper_id=None,
        question_id=None,
        top_k=5,
        rerank="true",
        entity_strategy="S0",
        require_citation_intent=False,
        graph_candidate_k=30,
        graph_min_slots=0,
        graph_hops=None,
        task_spec=None,
        record_stages=True,
        items_file="x.json",
        probe_file=None,
        enable_rerank_cache=False,
    )
    settings = SimpleNamespace(
        retrieval=SimpleNamespace(
            top_k=5,
            rerank=SimpleNamespace(enabled=True, candidate_k=30, model_path="m"),
        )
    )
    plans = mod.resolve_plans(args)
    tasks = mod.apply_task_spec(args, items, plans, "items_file", settings)
    fp = mod.build_fingerprint(args, items, "items_file", settings, tasks=tasks, plans=plans)
    rp = fp["retrieval_parts"]
    assert rp["strict_intent_effective"] is True
    assert rp["graph_min_slots_effective"] == [0, 3]
    assert rp["task_spec_effective_n"] == 3
    assert rp["task_spec_effective_digest"]
    assert rp["candidate_depth_effective"]["text_candidate_k_values"] == [30]
    assert rp["quota_params"]["effective_slots"] == [0, 3]
    # effective task changes must change retrieval fingerprint even without file path changes
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(
        json.dumps([{"question_id": "cite:P002:scope_nl", "plan": "D"}]), encoding="utf-8"
    )
    args_spec = SimpleNamespace(**{**vars(args), "task_spec": str(spec_file)})
    tasks_spec = mod.apply_task_spec(args_spec, items, plans, "items_file", settings)
    fp_a = mod.build_fingerprint(args_spec, items, "items_file", settings, tasks=tasks_spec, plans=plans)
    spec_file.write_text(
        json.dumps([{"question_id": "cite:P002:scope_nl", "plan": "S3"}]), encoding="utf-8"
    )
    tasks_spec_b = mod.apply_task_spec(args_spec, items, plans, "items_file", settings)
    fp_b = mod.build_fingerprint(args_spec, items, "items_file", settings, tasks=tasks_spec_b, plans=plans)
    assert fp_a["retrieval_fingerprint"] != fp_b["retrieval_fingerprint"]


def test_resume_q3_s3_completed_no_reinference(tmp_path, monkeypatch, capsys):
    import argparse as _argparse
    import hashlib

    from src.evaluation.eval_run import EvalRunStore

    mod = _load_eval_module("evaluate_kg_retrieval_i1_resume")
    run_id = "q3_s3_done"
    store = EvalRunStore(tmp_path, run_id)
    store.ensure_dir()
    planned = [
        {
            "task_key": "tk_q3",
            "plan": "Q3",
            "task_type": "citation_probe",
            "task_case": "citation_positive",
            "data_source": "items_file",
            "question_id": "cite:p1",
            "question": "这篇论文引用了哪些工作？",
            "mode": "hybrid_kg",
            "paper_id": "P002",
            "top_k": 5,
            "graph_min_slots": 3,
        },
        {
            "task_key": "tk_s3",
            "plan": "S3",
            "task_type": "citation_probe",
            "task_case": "citation_positive",
            "data_source": "items_file",
            "question_id": "cite:p1",
            "question": "这篇论文引用了哪些工作？",
            "mode": "hybrid_kg",
            "paper_id": "P002",
            "top_k": 5,
            "graph_min_slots": 3,
        },
    ]
    store.write_tasks(planned)
    fp = {
        "experiment_fingerprint": "retfp-q3s3",
        "retrieval_fingerprint": "retfp-q3s3",
        "metric_fingerprint": "metfp-q3s3",
        "executor_fingerprint": "exefp-q3s3",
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
            "n_tasks": 2,
        }
    )
    for i, task in enumerate(planned):
        rec = {
            "task_key": task["task_key"],
            "plan": task["plan"],
            "task_type": "citation_probe",
            "task_case": "citation_positive",
            "data_source": "items_file",
            "question_id": task["question_id"],
            "final_result_ids": ["graph:P002_R025"],
            "final_chunk_ids": [None],
            "final_graph_ranks": [{"relation_id": "P002_R025"}],
            "result_identity": [],
            "metrics": {},
            "matched_entity_ids": ["P002_PAPER"],
            "elapsed_seconds": 1.0,
        }
        store.write_success(
            rec, store.build_progress(planned_n=2, success_n=i + 1, failed_n=0, stage="running")
        )
    summary = {
        "summary": {"Q3": {"n": 1}, "S3": {"n": 1}},
        "n_unique_success": 2,
        "metric_version": "test",
    }
    store.write_summary(summary)
    store.paths["summary_csv"].write_text("plan,n\nQ3,1\nS3,1\n", encoding="utf-8")
    store.publish_done(
        {
            "run_id": run_id,
            "n_success": 2,
            "n_planned": 2,
            "summary_sha256": hashlib.sha256(store.paths["summary"].read_bytes()).hexdigest(),
            "finished_at": "2026-12-20T01:00:00+08:00",
            "experiment_fingerprint": fp["experiment_fingerprint"],
            "retrieval_fingerprint": fp["retrieval_fingerprint"],
        },
        planned=planned,
    )
    before = {
        n: store.paths[n].read_bytes()
        for n in ("done", "summary", "progress", "results", "tasks", "run_meta", "summary_csv")
        if store.paths[n].exists()
    }

    def boom(*_a, **_k):
        raise AssertionError("Q3/S3 completed resume must not call model or run_one")

    monkeypatch.setattr(mod, "build_runtime", boom)
    monkeypatch.setattr(mod, "run_one", boom)
    monkeypatch.setattr(mod, "build_fingerprint", lambda *_a, **_k: fp)
    monkeypatch.setattr(
        mod,
        "load_items",
        lambda _args: (
            [
                {
                    "id": "cite:p1",
                    "question": "这篇论文引用了哪些工作？",
                    "paper_id": "P002",
                    "expected_relation_ids": ["P002_R025"],
                    "type": "paper_scope_nl_citation",
                }
            ],
            "items_file",
        ),
    )
    monkeypatch.setattr(mod, "expand_tasks", lambda *_a, **_k: planned)
    monkeypatch.setattr(mod, "load_config", lambda: object())
    monkeypatch.setattr(
        mod,
        "parse_args",
        lambda: _argparse.Namespace(
            modes="Q3,S3",
            scope="paper",
            split="all",
            paper_id=None,
            question_id=["cite:p1"],
            top_k=5,
            rerank="true",
            entity_strategy="S0",
            require_citation_intent=False,
            graph_candidate_k=30,
            graph_min_slots=0,
            graph_hops=None,
            task_spec=None,
            items_file="x.json",
            probe_file=None,
            output_dir=None,
            run_id=run_id,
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
            record_stages=True,
            root=str(tmp_path),
        ),
    )
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "ALREADY_DONE_NO_REWRITE" in out
    assert "pending=0" in out
    for n, data in before.items():
        assert store.paths[n].read_bytes() == data, n
