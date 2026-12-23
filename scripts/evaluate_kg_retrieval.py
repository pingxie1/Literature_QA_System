#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""K1-H / H5 offline evaluation entry.

Supports natural questions, ablation-style mode plans, and citation probes.
H5 CLI: --plan-only --status --resume --summary-only
Metric version is independent of retrieval fingerprint.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401

sys.path.insert(0, str(ROOT))

from src.config.settings import load_config
from src.evaluation.eval_run import (
    EvalRunStore,
    estimate_eta_seconds,
    experiment_fingerprint,
    rolling_percentile,
    sha256_file,
    sha256_text,
    stable_json,
    task_key,
)
from src.evaluation.kg_metrics import (
    is_citation_eval_row,
    load_task_type_by_key,
    resolve_row_task_type,
    METRIC_VERSION,
    metrics_for_request,
    mrr_at_k,
    ndcg_at_k_legacy_recalled_ideal,
    recall_at_k,
)
from src.evaluation.result_identity import (
    classify_ranking,
    graph_ranks_from_classified,
)
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.entity_strategy import detect_citation_intent, resolve_entities
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.rerank_cache import CachingReranker, RerankScoreCache

ALIAS = {
    "A": ("hybrid", "S0", False),
    "B": ("hybrid_kg", "S0", False),
    "C": ("hybrid_kg", "S1", False),
    "D": ("hybrid_kg", "S1", True),
    "E": ("hybrid_kg", "S1", False),
    "Q3": ("hybrid_kg", "S1", True),  # + graph_min_slots=3 via plan_graph_min_slots
    "S": ("hybrid_kg", "S", True),  # I1.1 strict outbound routing, quota 0
    "S3": ("hybrid_kg", "S3", True),  # I1.1 strict outbound routing + quota 3
}
PLAN_GRAPH_MIN_SLOTS = {
    "A": 0,
    "B": 0,
    "C": 0,
    "D": 0,
    "E": 0,
    "Q3": 3,
    "S": 0,
    "S3": 3,
}

CITATION_ITEM_TYPES = frozenset(
    {
        "title_citation_intent",
        "paper_scope_nl_citation",
        "no_citation_intent",
        "uncovered_paper",
        "missing_entity",
        "abbrev_ambiguity",
        "same_name_different_ids",
        "target_existence",
        "inbound_citation_question",
        "negated_citation_question",
        "format_citation_question",
        "ambiguous_citation_question",
    }
)


def classify_item_task(item: dict, source: str = "gold") -> tuple[str, str]:
    """Separate data source from task type/case.

    Returns (task_type, task_case):
    - citation rows: task_type='citation_probe', task_case='citation_positive'|'citation_negative'
    - natural rows: task_type='natural', task_case='natural'
    """

    item = item or {}
    typ = str(item.get("type") or "").strip()
    item_id = str(item.get("id") or item.get("item_id") or "")
    has_expected_key = "expected_relation_ids" in item and item.get("expected_relation_ids") is not None
    is_citation = (
        source == "citation_probe"
        or has_expected_key
        or typ in CITATION_ITEM_TYPES
        or typ.startswith("cite")
        or item_id.startswith("cite:")
    )
    if is_citation:
        rels = item.get("expected_relation_ids")
        case = "citation_positive" if rels else "citation_negative"
        return "citation_probe", case
    return "natural", "natural"


def _effective_fetch_k(args, settings=None) -> tuple[int, bool, int | None]:
    """与 QAPipeline.retrieve 一致的文本候选深度。"""

    if settings is None:
        try:
            settings = load_config()
        except Exception:
            settings = None
    rerank_flag = None if args.rerank == "config" else (args.rerank == "true")
    rerank_cfg = getattr(getattr(settings, "retrieval", None), "rerank", None)
    cand = int(getattr(rerank_cfg, "candidate_k", 0) or 0)
    enabled = bool(getattr(rerank_cfg, "enabled", False)) if rerank_flag is None else bool(rerank_flag)
    top_k = int(args.top_k)
    fetch_k = max(top_k, cand) if enabled else top_k
    return fetch_k, enabled, (cand if enabled else None)


def primary_recall_at_k(results: list[Any], gold: list[str], k: int) -> float:
    v = recall_at_k(results, gold, k)
    return 0.0 if v is None else float(v)


def aux_text_budget_recall_at_k(results: list[Any], gold: list[str], k: int) -> float:
    from src.evaluation.kg_metrics import text_budget_recall_at_k

    v = text_budget_recall_at_k(results, gold, k)
    return 0.0 if v is None else float(v)


def mrr_primary(results: list[Any], gold: list[str]) -> float:
    v = mrr_at_k(results, gold, k=max(1, len(results) or 1))
    return 0.0 if v is None else float(v)


def ndcg_at_k(results: list[Any], gold: list[str], k: int = 10) -> float:
    from src.evaluation.kg_metrics import ndcg_at_k as _ndcg

    v = _ndcg(results, gold, k)
    return 0.0 if v is None else float(v)


def graph_ranks(results: list[Any]) -> list[dict]:
    return graph_ranks_from_classified(classify_ranking(results))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--relation-probe", action="store_true")
    p.add_argument("--with-answers", action="store_true", help="仅经授权使用外部问答")
    p.add_argument("--modes", default="A,B,C,D")
    p.add_argument("--scope", choices=["paper", "global"], default="paper")
    p.add_argument("--split", choices=["all", "dev", "heldout", "P002"], default="all")
    p.add_argument("--paper-id", default=None)
    p.add_argument("--question-id", action="append", default=None)
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--rerank", choices=["true", "false", "config"], default="true")
    p.add_argument("--entity-strategy", default="S0")
    p.add_argument("--require-citation-intent", action="store_true")
    p.add_argument("--graph-candidate-k", type=int, default=None)
    p.add_argument("--graph-min-slots", type=int, default=0,
                    help="最低图关系配额；默认 0 保持 A/B/C/D 行为。Q3 别名强制为 3。")
    p.add_argument("--graph-hops", type=int, default=None,
                    help="覆盖本次调用传入 graph_search 的 max_hops；默认使用 config.graph_max_hops。")
    p.add_argument("--task-spec", default=None,
                    help="JSON 任务清单 [{question_id, plan}, ...]；用于非笛卡尔积矩阵。")
    p.add_argument("--items-file", default=None,
                    help="合并题集 JSON（含 items）；可同时覆盖 gold+probe 子集。")
    p.add_argument("--output-dir", default=None)
    p.add_argument("--run-id", default=None)
    p.add_argument("--probe-file", default=None)
    p.add_argument("--no-warmup", action="store_true")
    p.add_argument("--plan-only", action="store_true")
    p.add_argument("--status", action="store_true")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--summary-only", action="store_true")
    p.add_argument(
        "--summary-out-root",
        default=None,
        help="directory root for independent summary-only recompute outputs",
    )
    p.add_argument("--enable-rerank-cache", action="store_true")
    p.add_argument("--max-retries", type=int, default=1)
    p.add_argument("--heartbeat-interval", type=float, default=30.0)
    p.add_argument("--accept-check", action="store_true",
                   help="read-only acceptance/consistency check")
    p.add_argument("--record-stages", action="store_true",
                   help="record per-stage ids and full pre-truncation candidate snapshot")
    p.add_argument("--root", default=None)
    return p.parse_args()


def resolve_plans(args: argparse.Namespace) -> list[tuple[str, str, str, bool, int]]:
    plans = []
    allowed_modes = {"hybrid", "hybrid_kg", "vector", "bm25"}
    tokens = [m.strip() for m in args.modes.split(",") if m.strip()]
    if "C" in tokens and "E" in tokens:
        raise SystemExit(
            "modes C and E are identical configs; refuse presenting duplicate ablation groups"
        )
    default_gms = int(getattr(args, "graph_min_slots", 0) or 0)
    for tok in tokens:
        if tok in ALIAS:
            mode, strat, req = ALIAS[tok]
            if tok == "E":
                print(
                    "WARNING: mode alias E currently equals C (hybrid_kg,S1,False); "
                    "not an independent ablation",
                    flush=True,
                )
            if tok == "D":
                req = True
            gms = PLAN_GRAPH_MIN_SLOTS.get(tok, default_gms)
            if tok == "Q3":
                gms = 3
                req = True
            if tok == "S":
                req = True
            if tok == "S3":
                gms = 3
                req = True
            plans.append((tok, mode, strat, req, int(gms)))
        else:
            if tok not in allowed_modes:
                raise SystemExit(
                    f"illegal retrieval mode {tok!r}; refuse silent fallback to hybrid_kg"
                )
            plans.append((tok, tok, args.entity_strategy, args.require_citation_intent, default_gms))
    if not plans:
        raise SystemExit("empty modes; refuse")
    return plans


def load_items(args: argparse.Namespace) -> tuple[list[dict], str]:
    if getattr(args, "items_file", None):
        payload = json.loads(Path(args.items_file).read_text(encoding="utf-8"))
        items = payload["items"] if isinstance(payload, dict) else payload
        items = list(items)
        source = "items_file"
    elif args.probe_file:
        payload = json.loads(Path(args.probe_file).read_text(encoding="utf-8"))
        items = payload["items"] if isinstance(payload, dict) else payload
        items = list(items)
        source = "citation_probe"
    else:
        gold = json.loads((ROOT / "eval" / "gold.json").read_text(encoding="utf-8"))
        items = list(gold["items"])
        source = "gold"
        if args.split == "dev":
            items = [x for x in items if x.get("split") == "dev"]
        elif args.split == "heldout":
            items = [x for x in items if x.get("split") == "heldout"]
        elif args.split == "P002":
            items = [x for x in items if x.get("paper_id") == "P002"]
    if args.paper_id:
        items = [x for x in items if x.get("paper_id") == args.paper_id]
    if args.question_id:
        want = set(args.question_id)
        matched = [x for x in items if (x.get("id") in want or x.get("item_id") in want)]
        found = {(x.get("id") or x.get("item_id")) for x in matched}
        missing = sorted(want - found)
        if missing:
            raise SystemExit(
                f"unknown question id(s): {missing}; refuse silent full-set expansion"
            )
        items = matched
    if not items:
        raise SystemExit("empty task item set after filters; refuse silent full-set expansion")
    return items, source


def _hash_paths(paths: list) -> dict[str, str]:
    out = {}
    for p in paths:
        if p.exists():
            out[str(p.relative_to(ROOT)).replace("\\", "/")] = sha256_file(p)
    return out


def retrieval_code_hashes() -> dict[str, str]:
    return _hash_paths(
        [
            ROOT / "src" / "pipeline" / "qa_pipeline.py",
            ROOT / "src" / "retrieval" / "graph_search.py",
            ROOT / "src" / "retrieval" / "reranker.py",
            ROOT / "src" / "retrieval" / "entity_strategy.py",
            ROOT / "src" / "retrieval" / "rerank_cache.py",
            ROOT / "src" / "retrieval" / "graph_quota.py",
        ]
    )


def metric_code_hashes() -> dict[str, str]:
    return _hash_paths(
        [
            ROOT / "src" / "evaluation" / "kg_metrics.py",
            ROOT / "src" / "evaluation" / "result_identity.py",
        ]
    )


def executor_code_hashes() -> dict[str, str]:
    return _hash_paths(
        [
            ROOT / "src" / "evaluation" / "eval_run.py",
            ROOT / "scripts" / "evaluate_kg_retrieval.py",
        ]
    )


def code_hashes() -> dict[str, str]:
    """Backward-compatible union of retrieval/metric/executor code hashes."""

    out = {}
    out.update(retrieval_code_hashes())
    out.update(metric_code_hashes())
    out.update(executor_code_hashes())
    return out


def _effective_tasks_digest(tasks) -> str | None:
    if not tasks:
        return None
    keys = (
        "task_key",
        "plan",
        "question_id",
        "mode",
        "entity_strategy",
        "citation_intent_strategy",
        "require_citation_intent",
        "graph_min_slots",
        "top_k",
        "vector_candidate_k",
        "bm25_candidate_k",
        "graph_candidate_k",
        "graph_hops",
        "rerank",
        "task_type",
        "task_case",
        "data_source",
        "scope",
        "paper_id",
        "source_paper_id",
    )
    rows = [{k: t.get(k) for k in keys} for t in tasks]
    rows.sort(key=lambda r: str(r.get("task_key")))
    return sha256_text(stable_json(rows))


def build_fingerprint(args, items, source, settings, *, tasks=None, plans=None):
    q_digest = sha256_text(stable_json([
        {
            'id': it.get('id') or it.get('item_id'),
            'q': it.get('question') or it.get('query'),
            'gold': it.get('gold_chunk_ids'),
            'expected_relation_ids': it.get('expected_relation_ids'),
            'paper_id': it.get('paper_id'),
        }
        for it in items
    ]))
    expected_relation_digest = sha256_text(stable_json([
        {'id': it.get('id') or it.get('item_id'), 'rels': it.get('expected_relation_ids')}
        for it in items
    ]))
    if tasks is None:
        try:
            plans_local = plans if plans is not None else resolve_plans(args)
            tasks = apply_task_spec(args, items, plans_local, source, settings)
            plans = plans_local
        except SystemExit:
            tasks = None
    if plans is None:
        try:
            plans = resolve_plans(args)
        except SystemExit:
            plans = []
    task_rows = list(tasks or [])
    effective_slots = sorted({int(t.get("graph_min_slots") or 0) for t in task_rows})
    text_k_values = sorted({t.get("vector_candidate_k") for t in task_rows if t.get("vector_candidate_k") is not None})
    graph_k_values = sorted({t.get("graph_candidate_k") for t in task_rows if t.get("graph_candidate_k") is not None})
    strict_effective = any(str(t.get("entity_strategy") or "").upper() in {"S", "S3"} for t in task_rows)
    task_spec_path = getattr(args, 'task_spec', None)
    task_spec_sha = None
    if task_spec_path and Path(task_spec_path).is_file():
        task_spec_sha = sha256_file(Path(task_spec_path))
    curated = {
        'entities': sha256_file(ROOT / 'data' / 'graph' / 'curated' / 'v1' / 'entities.json'),
        'relations': sha256_file(ROOT / 'data' / 'graph' / 'curated' / 'v1' / 'relations.json'),
        'manifest': sha256_file(ROOT / 'data' / 'graph' / 'curated' / 'v1' / 'manifest.json'),
    }
    retrieval_parts = {
        'source': source,
        'question_digest': q_digest,
        'expected_relation_digest': expected_relation_digest,
        'n_items': len(items),
        'paper_id_filter': args.paper_id,
        'question_id_filter': args.question_id,
        'modes': args.modes,
        'resolved_plans': [
            [str(p[0]), str(p[1]), str(p[2]), bool(p[3]), int(p[4])] for p in (plans or [])
        ],
        'scope': args.scope,
        'split': args.split,
        'top_k': args.top_k,
        'rerank': args.rerank,
        'graph_candidate_k': args.graph_candidate_k,
        'graph_min_slots_default': int(getattr(args, 'graph_min_slots', 0) or 0),
        'graph_hops_arg': getattr(args, 'graph_hops', None),
        'task_spec': task_spec_path,
        'task_spec_sha256': task_spec_sha,
        'task_spec_effective_digest': _effective_tasks_digest(task_rows),
        'task_spec_effective_n': len(task_rows),
        'entity_strategy_default': args.entity_strategy,
        'require_citation_intent_default': bool(args.require_citation_intent),
        'strict_intent_effective': bool(strict_effective),
        'graph_min_slots_effective': effective_slots,
        'quota_params': {
            'graph_min_slots_default': int(getattr(args, 'graph_min_slots', 0) or 0),
            'plan_graph_min_slots': dict(PLAN_GRAPH_MIN_SLOTS),
            'effective_slots': effective_slots,
            'strict_strategy_has_quota': bool(strict_effective and any(x > 0 for x in effective_slots)),
        },
        'candidate_depth_effective': {
            'top_k': int(args.top_k),
            'rerank': args.rerank,
            'text_candidate_k_values': text_k_values,
            'graph_candidate_k_values': graph_k_values,
            'graph_candidate_k_arg': args.graph_candidate_k,
        },
        'record_stages': bool(getattr(args, 'record_stages', False)),
        'enable_rerank_cache': bool(args.enable_rerank_cache),
        'retrieval_code_hashes': retrieval_code_hashes(),
        'curated': curated,
        'config_yaml': sha256_file(ROOT / 'config.yaml'),
        'retrieval_cfg': {
            'top_k': getattr(getattr(settings, 'retrieval', None), 'top_k', None),
            'rerank_enabled': getattr(getattr(getattr(settings, 'retrieval', None), 'rerank', None), 'enabled', None),
            'rerank_candidate_k': getattr(getattr(getattr(settings, 'retrieval', None), 'rerank', None), 'candidate_k', None),
            'rerank_model_path': getattr(getattr(getattr(settings, 'retrieval', None), 'rerank', None), 'model_path', None),
        },
    }
    metric_parts = {
        'metric_version': METRIC_VERSION,
        'metric_code_hashes': metric_code_hashes(),
    }
    executor_parts = {
        'executor_version': 'K1-I-FINAL',
        'executor_code_hashes': executor_code_hashes(),
    }
    fp_parts = {
        **retrieval_parts,
        **metric_parts,
        **executor_parts,
        'fingerprint_policy': 'retrieval_only_for_resume_gate_v2',
    }
    return {
        'parts': fp_parts,
        'retrieval_parts': retrieval_parts,
        'metric_parts': metric_parts,
        'executor_parts': executor_parts,
        'retrieval_fingerprint': experiment_fingerprint(retrieval_parts),
        'metric_fingerprint': experiment_fingerprint(metric_parts),
        'executor_fingerprint': experiment_fingerprint(executor_parts),
        'experiment_fingerprint': experiment_fingerprint(retrieval_parts),
        'metric_version': METRIC_VERSION,
    }



def apply_task_spec(args, items, plans, source, settings=None):
    """若提供 task_spec，则按 (question_id, plan) 精确展开，禁止退回全量笛卡尔积。"""
    spec_path = getattr(args, "task_spec", None)
    if not spec_path:
        return expand_tasks(args, items, plans, source, settings)
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    if not isinstance(spec, list) or not spec:
        raise SystemExit("task_spec must be a non-empty list")
    by_id = {(it.get("id") or it.get("item_id")): it for it in items}
    plan_by_name = {p[0]: p for p in plans}
    # If modes didn't include all plans referenced, build from ALIAS.
    tasks = []
    rerank_flag = None if args.rerank == "config" else (args.rerank == "true")
    fetch_k, _rerank_enabled, rerank_candidate_k = _effective_fetch_k(args, settings)
    graph_hops_arg = getattr(args, "graph_hops", None)
    for row in spec:
        qid = row.get("question_id") or row.get("id")
        plan_name = row.get("plan") or row.get("mode_alias")
        if qid not in by_id:
            raise SystemExit(f"task_spec unknown question_id: {qid}; refuse silent full-set expansion")
        if plan_name in plan_by_name:
            _pn, mode, strategy, require_intent, gms = plan_by_name[plan_name]
        elif plan_name in ALIAS:
            mode, strategy, require_intent = ALIAS[plan_name]
            gms = PLAN_GRAPH_MIN_SLOTS.get(plan_name, int(getattr(args, "graph_min_slots", 0) or 0))
            if plan_name in {"Q3", "S3"}:
                gms = 3
                require_intent = True
            if plan_name == "S":
                require_intent = True
        else:
            raise SystemExit(f"task_spec unknown plan: {plan_name}")
        item = by_id[qid]
        q = item.get("question") or item.get("query") or ""
        pid = item.get("paper_id")
        scope_pid = pid if args.scope == "paper" else None
        task_type, task_case = classify_item_task(item, source)
        parts = {
            "question_id": qid,
            "question": q,
            "scope": args.scope,
            "paper_id": scope_pid,
            "source_paper_id": pid,
            "mode": mode,
            "entity_strategy": strategy,
            "citation_intent_strategy": "require" if require_intent else "off",
            "require_citation_intent": require_intent,
            "top_k": args.top_k,
            "vector_candidate_k": fetch_k,
            "bm25_candidate_k": fetch_k,
            "rerank_candidate_k": rerank_candidate_k,
            "graph_candidate_k": args.graph_candidate_k,
            "graph_hops": graph_hops_arg if graph_hops_arg is not None else "config_graph_max_hops",
            "graph_min_slots": int(gms or 0),
            "rerank": rerank_flag if rerank_flag is not None else "config",
            "repeat_index": 0,
            "task_type": task_type,
            "task_case": task_case,
            "data_source": source,
        }
        tk = task_key(parts)
        tasks.append({
            "task_key": tk,
            "plan": plan_name,
            "item": {k: item.get(k) for k in ("id", "item_id", "question", "query", "paper_id", "split", "gold_chunk_ids", "expected_relation_ids", "type", "plan")},
            **parts,
        })
    keys = [t["task_key"] for t in tasks]
    if len(keys) != len(set(keys)):
        raise SystemExit("duplicate task_key in task_spec expansion; refuse")
    return tasks

def expand_tasks(args, items, plans, source, settings=None):
    tasks = []
    rerank_flag = None if args.rerank == 'config' else (args.rerank == 'true')
    fetch_k, _rerank_enabled, rerank_candidate_k = _effective_fetch_k(args, settings)
    graph_hops_arg = getattr(args, 'graph_hops', None)
    for plan_name, mode, strategy, require_intent, graph_min_slots in plans:
        for item in items:
            q = item.get('question') or item.get('query') or ''
            pid = item.get('paper_id')
            scope_pid = pid if args.scope == 'paper' else None
            task_type, task_case = classify_item_task(item, source)
            parts = {
                'question_id': item.get('id') or item.get('item_id'),
                'question': q,
                'scope': args.scope,
                'paper_id': scope_pid,
                'source_paper_id': pid,
                'mode': mode,
                'entity_strategy': strategy,
                'citation_intent_strategy': 'require' if require_intent else 'off',
                'require_citation_intent': require_intent,
                'top_k': args.top_k,
                'vector_candidate_k': fetch_k,  # 与 pipeline fetch_k 一致的有效文本候选深度
                'bm25_candidate_k': fetch_k,
                'rerank_candidate_k': rerank_candidate_k,
                'graph_candidate_k': args.graph_candidate_k,
                'graph_hops': graph_hops_arg if graph_hops_arg is not None else 'config_graph_max_hops',
                'graph_min_slots': int(graph_min_slots or 0),
                'rerank': rerank_flag if rerank_flag is not None else 'config',
                'repeat_index': 0,
                'task_type': task_type,
                'task_case': task_case,
                'data_source': source,
            }
            tk = task_key(parts)
            tasks.append({
                'task_key': tk,
                'plan': plan_name,
                'item': {k: item.get(k) for k in ('id', 'item_id', 'question', 'query', 'paper_id', 'split', 'gold_chunk_ids', 'expected_relation_ids', 'type', 'plan')},
                **parts,
            })
    keys = [t['task_key'] for t in tasks]
    if len(keys) != len(set(keys)):
        raise SystemExit('duplicate task_key in planned tasks; refuse')
    return tasks


def summarize_rows(rows, request_k, task_type_by_key=None):
    by_plan = defaultdict(list)
    for r in rows:
        by_plan[str(r.get('plan'))].append(r)
    summary = {}
    for plan, rs in by_plan.items():
        def mean_key(path):
            vals = []
            for r in rs:
                cur = r
                for p in path:
                    if not isinstance(cur, dict) or p not in cur:
                        cur = None
                        break
                    cur = cur[p]
                if isinstance(cur, (int, float)):
                    vals.append(float(cur))
            return sum(vals) / len(vals) if vals else None

        elapsed = [float(r.get('elapsed_seconds') or 0.0) for r in rs]
        summary[plan] = {
            'n': len(rs),
            'metric_version': METRIC_VERSION,
            'request_k': request_k,
            'mean_recall_at_k_primary': mean_key(['metrics', f'recall_at_{request_k}']),
            'mean_mrr_at_k_primary': mean_key(['metrics', f'mrr_at_{request_k}']),
            'mean_ndcg_at_k_primary': mean_key(['metrics', f'ndcg_at_{request_k}']),
            'mean_recall_at_5_primary': mean_key(['metrics', 'recall_at_5']) if request_k >= 5 else None,
            'mean_recall_at_10_primary': mean_key(['metrics', 'recall_at_10']) if request_k >= 10 else None,
            'mean_mrr_primary': mean_key(['metrics', f'mrr_at_{request_k}']),
            'mean_ndcg_at_10_primary': mean_key(['metrics', 'ndcg_at_10']) if request_k >= 10 else None,
            'mean_ndcg_legacy_recalled_ideal': mean_key(['metrics', 'ndcg_legacy_recalled_ideal']),
            'entity_hit_rate': sum(1 for r in rs if r.get('matched_entity_ids')) / len(rs),
            'final_graph_nonzero_rate': sum(1 for r in rs if r.get('final_graph_ranks')) / len(rs),
            'unknown_identity_rate': sum(1 for r in rs if any(x.get('kind') == 'UNKNOWN' for x in (r.get('result_identity') or []))) / len(rs),
            'mean_elapsed': sum(elapsed) / len(elapsed) if elapsed else None,
            'p50_elapsed': rolling_percentile(elapsed, 0.50),
            'p95_elapsed': rolling_percentile(elapsed, 0.95),
        }

        def row_case(r):
            tt = resolve_row_task_type(r, task_type_by_key)
            cm = r.get('citation_metrics') or {}
            if tt == 'citation_probe':
                if cm.get('case') == 'positive':
                    return 'citation_positive'
                if cm.get('case') == 'negative':
                    return 'citation_negative'
                return 'citation_positive' if (r.get('expected_relation_ids') or []) else 'citation_negative'
            if tt in ('citation_positive', 'citation_negative'):
                return tt
            if tt == 'natural':
                return 'natural'
            return tt or 'unknown'

        def mean_key_over(sub_rows, path):
            vals = []
            for r in sub_rows:
                cur = r
                for p in path:
                    if not isinstance(cur, dict) or p not in cur:
                        cur = None
                        break
                    cur = cur[p]
                if isinstance(cur, (int, float)):
                    vals.append(float(cur))
            return sum(vals) / len(vals) if vals else None

        nat_rows = [r for r in rs if row_case(r) == 'natural']
        sources = defaultdict(int)
        for r in rs:
            sources[str(r.get('data_source') or r.get('task_type') or 'unknown')] += 1
        pos = [
            r for r in rs
            if is_citation_eval_row(r, task_type_by_key)
            and row_case(r) == 'citation_positive'
        ]
        neg = [
            r for r in rs
            if is_citation_eval_row(r, task_type_by_key)
            and row_case(r) == 'citation_negative'
        ]
        summary[plan]['task_mix'] = {
            'natural': len(nat_rows),
            'citation_positive': len(pos),
            'citation_negative': len(neg),
            'other': len(rs) - len(nat_rows) - len(pos) - len(neg),
            'data_sources': dict(sorted(sources.items())),
        }
        nat_elapsed = [float(r.get('elapsed_seconds') or 0.0) for r in nat_rows]
        summary[plan]['natural'] = {
            'n': len(nat_rows),
            'n_with_gold': sum(1 for r in nat_rows if (r.get('gold_chunk_ids') or [])),
            'mean_recall_at_k_primary': mean_key_over(nat_rows, ['metrics', f'recall_at_{request_k}']),
            'mean_mrr_at_k_primary': mean_key_over(nat_rows, ['metrics', f'mrr_at_{request_k}']),
            'mean_ndcg_at_k_primary': mean_key_over(nat_rows, ['metrics', f'ndcg_at_{request_k}']),
            'mean_recall_at_5_primary': mean_key_over(nat_rows, ['metrics', 'recall_at_5']) if request_k >= 5 else None,
            'mean_elapsed_seconds': sum(nat_elapsed) / len(nat_elapsed) if nat_elapsed else None,
            'mean_final_graph_count': (
                sum(len(r.get('final_graph_ranks') or []) for r in nat_rows) / len(nat_rows)
                if nat_rows else None
            ),
        }
        if pos or neg:
            hit_sum = 0
            expected_sum = 0
            expected_known = 0
            candidate_unmeasured = 0
            pos_for_recall = []
            for r in pos:
                cm = r.get('citation_metrics') or {}
                hit = cm.get('hit_relation_count')
                recall = cm.get('recall_at_final')
                precision = cm.get('precision_at_final')
                if cm.get('candidate_recall_status') in {None, 'unmeasured', 'unmeasured_request_depth'}:
                    candidate_unmeasured += 1
                # Negatives never contribute positive recall. Positives with no
                # measurable recall/precision do not get empty-set recall credit.
                if recall is None and precision is None:
                    continue
                pos_for_recall.append(r)
                if isinstance(hit, (int, float)):
                    hit_sum += int(hit)
                    er = r.get('expected_relation_ids')
                    if isinstance(er, list):
                        expected_sum += len(set(er))
                        expected_known += 1
                    elif isinstance(recall, (int, float)) and float(recall) > 0:
                        expected_sum += int(round(float(hit) / float(recall)))
                        expected_known += 1
            got_ids_sum = sum(
                len((r.get('citation_metrics') or {}).get('got_relation_ids') or [])
                for r in pos_for_recall
            )
            replaced_all = [
                len(((r.get('quota') or {}).get('replaced_text_ids') or []))
                for r in (pos + neg)
            ]
            replaced_pos = [
                len(((r.get('quota') or {}).get('replaced_text_ids') or []))
                for r in pos
            ]
            elapsed_cit = [float(r.get('elapsed_seconds') or 0.0) for r in (pos + neg)]
            elapsed_pos = [float(r.get('elapsed_seconds') or 0.0) for r in pos]
            question_hits = sum(
                1
                for r in pos
                if ((r.get('citation_metrics') or {}).get('hit_relation_count') or 0) > 0
            )
            summary[plan]['citation'] = {
                'n_positive': len(pos),
                'n_negative': len(neg),
                'n_positive_with_expected': len(pos_for_recall),
                'macro_recall_positive': (
                    sum(float((r.get('citation_metrics') or {}).get('recall_at_final') or 0.0) for r in pos_for_recall) / len(pos_for_recall)
                    if pos_for_recall else None
                ),
                'macro_precision_positive': (
                    sum(float((r.get('citation_metrics') or {}).get('precision_at_final') or 0.0) for r in pos_for_recall) / len(pos_for_recall)
                    if pos_for_recall else None
                ),
                'micro_recall_positive': (
                    (hit_sum / expected_sum) if expected_sum > 0 else None
                ),
                'micro_precision_positive': (
                    (hit_sum / got_ids_sum) if got_ids_sum > 0 else (0.0 if pos_for_recall else None)
                ),
                'overall_precision_positive': (
                    (hit_sum / got_ids_sum) if got_ids_sum > 0 else None
                ),
                'question_hit_rate_positive': (
                    question_hits / len(pos) if pos else None
                ),
                'question_hit_count_positive': question_hits,
                'hit_relation_count_sum': hit_sum,
                'expected_relation_count_sum': expected_sum if expected_known else None,
                'n_positive_expected_known': expected_known,
                'candidate_stage_unmeasured_positive': candidate_unmeasured,
                'mean_replaced_text_slots_citation': (
                    sum(replaced_all) / len(replaced_all) if replaced_all else None
                ),
                'mean_replaced_text_slots_positive': (
                    sum(replaced_pos) / len(replaced_pos) if replaced_pos else None
                ),
                'replaced_text_slots_sum': sum(replaced_all),
                'mean_elapsed_seconds_citation': (
                    sum(elapsed_cit) / len(elapsed_cit) if elapsed_cit else None
                ),
                'mean_elapsed_seconds_positive': (
                    sum(elapsed_pos) / len(elapsed_pos) if elapsed_pos else None
                ),
                'false_trigger_rate_negative': (
                    sum(float((r.get('citation_metrics') or {}).get('false_trigger_rate') or 0.0) for r in neg) / len(neg)
                    if neg else None
                ),
                'correct_rejection_rate_negative': (
                    sum(float((r.get('citation_metrics') or {}).get('correct_rejection_rate') or 0.0) for r in neg) / len(neg)
                    if neg else None
                ),
            }
        if request_k < 10:
            summary[plan]['recall_at_10_status'] = 'unmeasured_request_depth'
            summary[plan]['ndcg_at_10_status'] = 'unmeasured_request_depth'
    return {'summary': summary, 'metric_version': METRIC_VERSION, 'n_rows': len(rows)}


def write_summary_csv(path, rows, request_k):
    with path.open('w', encoding='utf-8', newline='') as f:
        fields = ['plan', 'question_id', 'paper_id', 'split', f'recall_at_{request_k}', f'mrr_at_{request_k}', f'ndcg_at_{request_k}', 'final_graph_count', 'entity_hit', 'elapsed_seconds', 'resolve_reason']
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            met = r.get('metrics') or {}
            w.writerow({
                'plan': r.get('plan'),
                'question_id': r.get('question_id'),
                'paper_id': r.get('paper_id'),
                'split': r.get('split'),
                f'recall_at_{request_k}': met.get(f'recall_at_{request_k}'),
                f'mrr_at_{request_k}': met.get(f'mrr_at_{request_k}'),
                f'ndcg_at_{request_k}': met.get(f'ndcg_at_{request_k}'),
                'final_graph_count': len(r.get('final_graph_ranks') or []),
                'entity_hit': int(bool(r.get('matched_entity_ids'))),
                'elapsed_seconds': r.get('elapsed_seconds'),
                'resolve_reason': r.get('resolve_reason'),
            })


def maybe_enable_cache(runtime, enabled):
    if not enabled:
        return None
    rr = getattr(runtime, 'reranker', None)
    if rr is None:
        return None
    cache = RerankScoreCache(
        enabled=True,
        model_id=str(getattr(rr, 'model_path', None) or 'bge-reranker'),
        max_length=int(getattr(rr, 'max_length', 512) or 512),
        precision='fp32',
        backend='flagembedding',
        normalize=True,
    )
    runtime.reranker = CachingReranker(rr, cache)
    runtime._h5_rerank_cache = cache
    return cache


def run_one(runtime, task, args):
    item = task['item']
    q = task['question']
    gold_chunks = list(item.get('gold_chunk_ids') or [])
    expected_rels = list(item.get('expected_relation_ids') or [])
    mode = task['mode']
    strategy = task['entity_strategy']
    require_intent = bool(task['require_citation_intent'])
    scope_pid = task.get('paper_id')
    rerank_flag = None if task.get('rerank') == 'config' else bool(task.get('rerank'))
    runtime.last_graph_degradation = None
    t0 = time.perf_counter()
    if mode not in {'hybrid', 'hybrid_kg', 'vector', 'bm25'}:
        raise ValueError(f'illegal retrieval mode for task: {mode!r}')
    results = runtime.retrieve(
        q,
        mode,
        top_k=int(task['top_k']),
        paper_id=scope_pid,
        rerank=rerank_flag,
        entity_strategy=strategy,
        require_citation_intent=require_intent,
        graph_candidate_k=task.get('graph_candidate_k'),
        graph_min_slots=int(task.get('graph_min_slots') or 0),
        graph_hops=(None if task.get('graph_hops') in (None, 'config_graph_max_hops') else int(task.get('graph_hops'))),
        record_stages=bool(getattr(args, 'record_stages', False)),
    )
    elapsed = time.perf_counter() - t0
    expanded = expand_query_for_retrieval(q)
    if not isinstance(expanded, str):
        expanded = str(expanded)
    runtime_resolved = getattr(runtime, 'last_entity_resolve', None)
    entity_resolve_source = 'runtime' if runtime_resolved is not None else 'diagnostic_posthoc'
    if runtime_resolved is not None:
        resolved = runtime_resolved
    else:
        resolved = resolve_entities(
            expanded,
            matcher=runtime.entity_matcher,
            strategy=strategy,
            paper_id=scope_pid,
            require_citation_intent=require_intent,
        )
    classified = classify_ranking(results)
    g_ranks = graph_ranks_from_classified(classified)
    request_k = int(task['top_k'])
    report_ks = [5, 10] if request_k >= 10 else ([5] if request_k >= 5 else [request_k])
    met = metrics_for_request(results, gold_chunks, request_k=request_k, report_ks=report_ks)
    met['ndcg_legacy_recalled_ideal'] = ndcg_at_k_legacy_recalled_ideal(results, gold_chunks, request_k)
    met['recall_at_5_primary'] = met.get('recall_at_5')
    met['recall_at_10_primary'] = met.get('recall_at_10')
    met['mrr_primary'] = met.get(f'mrr_at_{request_k}')
    met['ndcg_at_10_primary'] = met.get('ndcg_at_10')
    task_type = task.get('task_type')
    task_case = task.get('task_case')
    data_source = task.get('data_source')
    if (
        not task_type
        or task_type == 'items_file'
        or task_case is None
        or task_type not in {'natural', 'citation_probe'}
    ):
        inferred_tt, inferred_tc = classify_item_task(item, data_source or 'gold')
        if not task_type or task_type == 'items_file' or task_type not in {'natural', 'citation_probe'}:
            task_type = inferred_tt
        if task_type == 'citation_probe':
            task_case = 'citation_positive' if expected_rels else 'citation_negative'
        elif task_type == 'natural':
            task_case = 'natural'
        else:
            task_case = inferred_tc
    if not data_source:
        data_source = 'unknown'
    rec = {
        'task_key': task['task_key'],
        'plan': task['plan'],
        'mode': mode,
        'strategy': strategy,
        'require_citation_intent': require_intent,
        'task_type': task_type,
        'task_case': task_case,
        'data_source': data_source,
        'question_id': task.get('question_id'),
        'paper_id': item.get('paper_id'),
        'split': item.get('split'),
        'scope': task.get('scope'),
        'question': q,
        'expanded_query': expanded,
        'matched_entity_ids': [e.entity_id for e in resolved.entities],
        'entity_resolve_source': entity_resolve_source,
        'resolve_reason': resolved.reason,
        'source_paper_id': task.get('source_paper_id') or item.get('paper_id'),
        'scope_paper_id': scope_pid,
        'citation_intent': detect_citation_intent(q),
        'kg_capability': getattr(runtime.kg_capability, 'value', str(runtime.kg_capability)),
        'graph_degradation': runtime.last_graph_degradation,
        'timings': dict(getattr(runtime, 'last_retrieve_timings', {}) or {}),
        'elapsed_seconds': elapsed,
        'final_graph_ranks': g_ranks,
        'final_chunk_ids': [getattr(r, 'chunk_id', None) for r in results],
        'final_result_ids': [getattr(r, 'result_id', None) for r in results],
        'result_identity': classified,
        'gold_chunk_ids': gold_chunks,
        'expected_relation_ids': expected_rels,
        'metrics': met,
        'metric_version': METRIC_VERSION,
    }
    got = {g['relation_id'] for g in g_ranks if g.get('relation_id')}
    exp = set(expected_rels)
    if task_type == 'citation_probe':
        if expected_rels:
            rec['citation_metrics'] = {
                'case': 'positive',
                'precision_at_final': (len(got & exp) / len(got)) if got else 0.0,
                'recall_at_final': (len(got & exp) / len(exp)) if exp else 0.0,
                'hit_relation_count': len(got & exp),
                'got_relation_ids': sorted(got),
                'candidate_recall_status': 'unmeasured',
            }
        else:
            false_trigger = bool(got)
            rec['citation_metrics'] = {
                'case': 'negative',
                'false_trigger': false_trigger,
                'correct_rejection': (not false_trigger),
                'false_trigger_rate': 1.0 if false_trigger else 0.0,
                'correct_rejection_rate': 0.0 if false_trigger else 1.0,
                'got_relation_ids': sorted(got),
                'recall_at_final': None,
                'precision_at_final': None,
            }
    rerank_scores = []
    text_candidate_ids = []
    for r in results:
        child = getattr(r, 'child', r)
        meta = getattr(child, 'metadata', None) or {}
        if not isinstance(meta, dict):
            meta = {}
        cid = getattr(child, 'chunk_id', None)
        if cid:
            text_candidate_ids.append(getattr(child, 'result_id', None))
            score = meta.get('rerank_score')
            rerank_scores.append(score if isinstance(score, (int, float)) else None)
    rec['rerank_diagnostics'] = {
        'text_candidate_result_ids': text_candidate_ids,
        'rerank_scores': rerank_scores,
        'n_text_candidates_in_final': len(text_candidate_ids),
        'n_finite_rerank_scores': sum(1 for s in rerank_scores if isinstance(s, (int, float))),
    }
    cache = getattr(runtime, '_h5_rerank_cache', None)
    if cache is not None:
        rec['rerank_cache_stats'] = cache.stats.as_dict()
    # I1 diagnostics
    qd = getattr(runtime, "last_quota_decision", None)
    if qd is not None:
        rec["quota"] = {
            "enabled": qd.enabled,
            "reason": qd.reason,
            "graph_min_slots": qd.graph_min_slots,
            "target_graph_count": qd.target_graph_count,
            "before_ids": list(qd.before_ids),
            "after_ids": list(qd.after_ids),
            "replaced_text_ids": list(qd.replaced_text_ids),
            "added_graph_ids": list(qd.added_graph_ids),
            "kept_graph_ids": list(qd.kept_graph_ids),
            "available_unique_graph": qd.available_unique_graph,
            "elapsed_seconds": qd.elapsed_seconds,
        }
    else:
        rec["quota"] = None
    rec["graph_hops_config"] = getattr(runtime, "last_graph_hops_config", None)
    rec["graph_hops_effective"] = getattr(runtime, "last_graph_hops_effective", None)
    er = getattr(runtime, "last_entity_resolve", None)
    if er is not None:
        rec["entity_resolve"] = {
            "strategy": er.strategy,
            "reason": er.reason,
            "citation_intent": er.citation_intent,
            "citation_intent_class": getattr(er, "citation_intent_class", None),
            "paper_scope_used": er.paper_scope_used,
            "entity_ids": [e.entity_id for e in (er.entities or [])],
        }
    rec["graph_min_slots"] = int(task.get("graph_min_slots") or 0)
    candidate_depth = dict(getattr(runtime, "last_candidate_depth", None) or {})
    candidate_depth.update(
        {
            "task_text_candidate_k": task.get("vector_candidate_k"),
            "task_bm25_candidate_k": task.get("bm25_candidate_k"),
            "task_rerank_candidate_k": task.get("rerank_candidate_k"),
            "task_graph_candidate_k": task.get("graph_candidate_k"),
            "task_top_k": int(task["top_k"]),
            "final_returned_count": len(results),
            "final_text_count": sum(1 for r in results if getattr(r, "chunk_id", None)),
            "final_graph_count": sum(1 for r in results if getattr(r, "chunk_id", None) is None),
        }
    )
    rec["candidate_depth"] = candidate_depth
    rec["retrieval_stages"] = getattr(runtime, "last_retrieval_stages", None)
    return rec


def recompute_metrics_from_rows(rows, request_k):
    """Recompute metrics from stored ranks/gold; do not average old metric fields blindly."""
    from src.evaluation.kg_metrics import metrics_for_request

    class _R:
        def __init__(self, chunk_id, result_id=None):
            self.chunk_id = chunk_id
            self.result_id = result_id

    out = []
    for r in rows:
        gold = list(r.get("gold_chunk_ids") or [])
        chunk_ids = r.get("final_chunk_ids") or []
        result_ids = r.get("final_result_ids") or []
        fake = []
        n = max(len(chunk_ids), len(result_ids))
        for i in range(n):
            cid = chunk_ids[i] if i < len(chunk_ids) else None
            rid = result_ids[i] if i < len(result_ids) else None
            fake.append(_R(cid, rid))
        report_ks = [5, 10] if request_k >= 10 else ([5] if request_k >= 5 else [request_k])
        met = metrics_for_request(fake, gold, request_k=request_k, report_ks=report_ks)
        rr = dict(r)
        rr["metrics_recomputed"] = met
        rr["metrics"] = met
        rr["metric_version"] = METRIC_VERSION
        out.append(rr)
    return out


def cmd_status(store):
    print(json.dumps(store.status(), ensure_ascii=False, indent=2))
    return 0


def cmd_accept_check(store):
    report = store.acceptance_readonly()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 3


def _load_tasks_by_key(tasks_path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    p = Path(tasks_path)
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except Exception:
            continue
        tk = obj.get("task_key")
        if tk:
            out[str(tk)] = obj
    return out


def _citation_metrics_from_row(row: dict, expected_rels) -> dict:
    got = {
        g.get("relation_id")
        for g in (row.get("final_graph_ranks") or [])
        if isinstance(g, dict) and g.get("relation_id")
    }
    exp = set(expected_rels or [])
    if exp:
        hits = got & exp
        return {
            "case": "positive",
            "precision_at_final": (len(hits) / len(got)) if got else 0.0,
            "recall_at_final": len(hits) / len(exp),
            "hit_relation_count": len(hits),
            "got_relation_ids": sorted(got),
            "candidate_recall_status": "unmeasured",
        }
    false_trigger = bool(got)
    return {
        "case": "negative",
        "false_trigger": false_trigger,
        "correct_rejection": (not false_trigger),
        "false_trigger_rate": 1.0 if false_trigger else 0.0,
        "correct_rejection_rate": 0.0 if false_trigger else 1.0,
        "got_relation_ids": sorted(got),
        "recall_at_final": None,
        "precision_at_final": None,
    }


def reconcile_rows_task_metadata(rows, tasks_path):
    """Separate data source from task_type/task_case, including historical rows.

    Legacy items_file runs stored source in task_type and had no citation_metrics
    for mixed citation items; recover them from tasks.jsonl item metadata and stored ranks.
    """

    tasks_by_key = _load_tasks_by_key(tasks_path)
    out = []
    for r in rows:
        rr = dict(r)
        task = tasks_by_key.get(str(rr.get("task_key"))) or {}
        item = task.get("item") or {}
        row_source = rr.get("data_source")
        task_type = rr.get("task_type")
        task_case = rr.get("task_case")
        data_source = (
            task.get("data_source")
            or row_source
            or task.get("task_type")
            or task_type
            or "unknown"
        )
        t_task_type = task.get("task_type")
        t_task_case = task.get("task_case")
        if t_task_type in {"natural", "citation_probe"}:
            task_type = t_task_type
            if t_task_case:
                task_case = t_task_case
        if task_type not in {"natural", "citation_probe"} or task_case is None:
            inferred_item = dict(item)
            if not inferred_item:
                inferred_item = {
                    "id": rr.get("question_id"),
                    "expected_relation_ids": rr.get("expected_relation_ids"),
                    "gold_chunk_ids": rr.get("gold_chunk_ids"),
                }
            tt, tc = classify_item_task(inferred_item, str(data_source or "gold"))
            if task_type not in {"natural", "citation_probe"}:
                task_type = tt
            if task_case is None:
                task_case = tc
        if task_type == "citation_probe":
            cm = rr.get("citation_metrics")
            if isinstance(cm, dict) and cm.get("case") in {"positive", "negative"}:
                task_case = "citation_positive" if cm.get("case") == "positive" else "citation_negative"
            elif task_case not in {"citation_positive", "citation_negative"}:
                rels = rr.get("expected_relation_ids")
                if not isinstance(rels, list):
                    rels = item.get("expected_relation_ids") or []
                task_case = "citation_positive" if rels else "citation_negative"
            if not rr.get("citation_metrics"):
                rels = rr.get("expected_relation_ids")
                if not isinstance(rels, list) or (not rels and isinstance(item.get("expected_relation_ids"), list)):
                    rels = item.get("expected_relation_ids") or rels or []
                rr["citation_metrics"] = _citation_metrics_from_row(rr, rels)
        elif task_type == "natural":
            task_case = "natural"
        rr["task_type"] = task_type
        rr["task_case"] = task_case
        rr["data_source"] = data_source
        out.append(rr)
    return out


def cmd_summary_only(store, request_k, out_root=None):
    """Recompute metrics into a NEW directory. Never write into historical run dirs."""

    lock = store.read_lock()
    if lock:
        from src.evaluation.eval_run import PROCESS_ALIVE, process_state

        st = process_state(int(lock.get("pid") or -1), lock.get("create_time"))
        if st == PROCESS_ALIVE:
            raise SystemExit("summary-only refused: active writer holds lock")
    success, conflicts, partial = store.load_successful_results_readonly()
    blocking = store.blocking_conflicts(conflicts)
    identical_n = sum(1 for c in conflicts if c.get("type") == "identical_duplicate")
    if blocking:
        print("BLOCKING_CONFLICTS", json.dumps(blocking, ensure_ascii=False, indent=2))
        return 2
    task_type_by_key = load_task_type_by_key(store.paths["tasks"])
    rows = recompute_metrics_from_rows(list(success.values()), request_k=request_k)
    rows = reconcile_rows_task_metadata(rows, store.paths["tasks"])
    summary = summarize_rows(rows, request_k=request_k, task_type_by_key=task_type_by_key)
    summary["duplicate_rows_identical"] = identical_n
    summary["n_unique_success"] = len(success)
    summary["pending_partial_tail"] = bool(partial)
    summary["conflicts_nonblocking"] = [
        c
        for c in conflicts
        if c.get("type")
        in {"identical_duplicate", "identical_duplicate_summary", "pending_partial_tail"}
    ]
    summary["recomputed_from_ranks"] = True
    summary["task_metadata_reconciled"] = True
    summary["source_run_id"] = store.run_id
    summary["source_dir"] = str(store.dir)
    summary["task_type_fallback_from_tasks"] = bool(task_type_by_key)

    root = Path(out_root) if out_root else store.root
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = root / f"{store.run_id}__recompute_{METRIC_VERSION}_{stamp}"
    if out_dir.exists():
        raise SystemExit(f"recompute out dir exists: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=False)
    out_path = out_dir / f"summary_recompute_{METRIC_VERSION}.json"
    csv_path = out_dir / f"summary_recompute_{METRIC_VERSION}.csv"
    meta_path = out_dir / "recompute_meta.json"
    from src.evaluation.eval_run import atomic_write_json

    atomic_write_json(out_path, summary)
    write_summary_csv(csv_path, rows, request_k)
    atomic_write_json(
        meta_path,
        {
            "source_run_id": store.run_id,
            "source_dir": str(store.dir),
            "out_dir": str(out_dir),
            "metric_version": METRIC_VERSION,
            "request_k": request_k,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "note": "independent recompute; source run directory not modified",
        },
    )
    # Prove source dir unchanged by refusing any write into it in this path.
    print(
        json.dumps(
            {"wrote": str(out_path), "out_dir": str(out_dir), "summary": summary},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def resume_fingerprint_gate(meta: dict, fp: dict) -> dict:
    """Allow resume when retrieval fingerprint matches.

    Pure metric/executor code changes must not force re-inference.
    Retrieval-affecting changes must refuse silent merge.
    """

    stored_retrieval = meta.get("retrieval_fingerprint")
    current_retrieval = fp.get("retrieval_fingerprint") or fp.get("experiment_fingerprint")
    notes = []
    if stored_retrieval:
        if stored_retrieval != current_retrieval:
            raise SystemExit(
                "retrieval fingerprint changed; refuse silent merge of completed retrieval results"
            )
        if meta.get("metric_fingerprint") and meta.get("metric_fingerprint") != fp.get("metric_fingerprint"):
            notes.append("metric_fingerprint_changed_reuse_retrieval")
        if meta.get("executor_fingerprint") and meta.get("executor_fingerprint") != fp.get("executor_fingerprint"):
            notes.append("executor_fingerprint_changed_reuse_retrieval")
        return {"ok": True, "notes": notes, "gate": "retrieval_fingerprint"}

    # Legacy metas: experiment_fingerprint may have included metric/executor hashes.
    stored_exp = meta.get("experiment_fingerprint")
    parts = meta.get("fingerprint_parts") or {}
    if parts:
        # Rebuild retrieval-only view from stored parts when possible.
        retrieval_keys = [
            "source",
            "question_digest",
            "expected_relation_digest",
            "n_items",
            "paper_id_filter",
            "question_id_filter",
            "modes",
            "scope",
            "split",
            "top_k",
            "rerank",
            "graph_candidate_k",
            "entity_strategy_default",
            "require_citation_intent_default",
            "enable_rerank_cache",
            "curated",
            "config_yaml",
            "retrieval_cfg",
        ]
        stored_retrieval_parts = {k: parts[k] for k in retrieval_keys if k in parts}
        # Prefer explicit retrieval_code_hashes; else filter legacy code_hashes.
        if "retrieval_code_hashes" in parts:
            stored_retrieval_parts["retrieval_code_hashes"] = parts["retrieval_code_hashes"]
        elif "code_hashes" in parts:
            legacy = parts.get("code_hashes") or {}
            retrieval_paths = {
                "src/pipeline/qa_pipeline.py",
                "src/retrieval/graph_search.py",
                "src/retrieval/reranker.py",
                "src/retrieval/entity_strategy.py",
                "src/retrieval/rerank_cache.py",
            }
            stored_retrieval_parts["retrieval_code_hashes"] = {
                k: v for k, v in legacy.items() if k in retrieval_paths
            }
        current_retrieval_parts = fp.get("retrieval_parts") or {}
        # Compare stable JSON of retrieval parts
        if experiment_fingerprint(stored_retrieval_parts) != experiment_fingerprint(
            {k: current_retrieval_parts.get(k) for k in stored_retrieval_parts.keys()}
        ):
            # Also try exact current retrieval fingerprint equality on rebuilt hash
            rebuilt = experiment_fingerprint(stored_retrieval_parts)
            if rebuilt != current_retrieval:
                raise SystemExit(
                    "retrieval-relevant fingerprint changed; refuse silent merge"
                )
        notes.append("legacy_meta_retrieval_equiv_checked")
        if stored_exp != fp.get("experiment_fingerprint"):
            notes.append("legacy_experiment_fingerprint_differed_metric_or_executor")
        return {"ok": True, "notes": notes, "gate": "legacy_retrieval_equiv"}

    if stored_exp != fp.get("experiment_fingerprint"):
        raise SystemExit("experiment fingerprint changed; refuse silent merge")
    return {"ok": True, "notes": notes, "gate": "legacy_exact"}



def main() -> int:
    args = parse_args()
    if getattr(args, 'relation_probe', False):
        from kg_relation_probe import run
        return run(args)
    root = Path(args.root) if args.root else (ROOT / 'storage' / 'logs' / 'k1_h_offline')
    # optional explicit output-dir maps to parent/run_id
    if args.output_dir and not args.run_id:
        out = Path(args.output_dir)
        run_id = out.name
        root = out.parent
    else:
        run_id = args.run_id or ('H_eval_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
    store = EvalRunStore(root, run_id)

    if args.status:
        return cmd_status(store)

    if getattr(args, "accept_check", False):
        return cmd_accept_check(store)

    if args.summary_only:
        meta = store.read_run_meta() or {}
        request_k = int(meta.get('top_k') or args.top_k)
        out_root = getattr(args, 'summary_out_root', None)
        return cmd_summary_only(store, request_k, out_root=out_root)

    settings = load_config()
    items, source = load_items(args)
    plans = resolve_plans(args)
    tasks = apply_task_spec(args, items, plans, source, settings)
    fp = build_fingerprint(args, items, source, settings, tasks=tasks, plans=plans)

    if args.plan_only:
        plan = {
            'run_id': run_id,
            'n_tasks': len(tasks),
            'n_items': len(items),
            'n_plans': len(plans),
            'plans': plans,
            'source': source,
            'top_k': args.top_k,
            'enable_rerank_cache': bool(args.enable_rerank_cache),
            'experiment_fingerprint': fp['experiment_fingerprint'],
            'metric_version': METRIC_VERSION,
            'estimated_rerank_calls_upper_bound': len(tasks),
            'note': 'plan-only does not load large models',
        }
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0

    if args.resume:
        if not store.dir.exists():
            raise SystemExit(f'resume requested but run dir missing: {store.dir}')
        meta = store.read_run_meta()
        if not meta:
            raise SystemExit('resume missing run_meta.json')
        gate = resume_fingerprint_gate(meta, fp)
        print('resume_fingerprint_gate', json.dumps(gate, ensure_ascii=False), flush=True)
        planned = store.load_tasks()
    else:
        if store.dir.exists():
            raise SystemExit(f'output dir exists, refuse overwrite (use --resume): {store.dir}')
        store.ensure_dir(exist_ok=False)
        meta = {
            'run_id': run_id,
            'source': source,
            'n_items': len(items),
            'n_tasks': len(tasks),
            'plans': plans,
            'scope': args.scope,
            'split': args.split,
            'top_k': args.top_k,
            'rerank': args.rerank,
            'graph_candidate_k': args.graph_candidate_k,
            'enable_rerank_cache': bool(args.enable_rerank_cache),
            'metric_version': METRIC_VERSION,
            'experiment_fingerprint': fp['experiment_fingerprint'],
            'retrieval_fingerprint': fp.get('retrieval_fingerprint'),
            'metric_fingerprint': fp.get('metric_fingerprint'),
            'executor_fingerprint': fp.get('executor_fingerprint'),
            'fingerprint_parts': fp['parts'],
            'created_at': datetime.now().astimezone().isoformat(timespec='seconds'),
            'hashes': {
                'gold': sha256_file(ROOT / 'eval' / 'gold.json'),
                'config': sha256_file(ROOT / 'config.yaml'),
                **fp['parts']['curated'],
            },
        }
        store.write_run_meta(meta)
        store.write_tasks(tasks)
        planned = tasks

    lock = store.acquire_lock(fp['experiment_fingerprint'])
    store.acquire_global_fingerprint_lock(fp['experiment_fingerprint'])
    hb = store.start_heartbeat(
        interval_seconds=float(getattr(args, 'heartbeat_interval', 30.0) or 30.0),
        stage='starting',
        run_id=run_id,
        current_task=None,
    )
    print(f"lock_acquired pid={lock['pid']} run_id={run_id}", flush=True)

    try:
        store.recover_partial_tail_if_needed()
        success, conflicts = store.load_successful_results(allow_recovery=True)
        blocking = store.blocking_conflicts(conflicts)
        if blocking:
            print('FATAL_CONFLICTS', json.dumps(blocking, ensure_ascii=False, indent=2), flush=True)
            return 3
        identical_n = sum(1 for c in conflicts if c.get('type') == 'identical_duplicate')
        pending = store.pending_tasks(planned, success)
        print(
            f"resume_unique_success={len(success)} pending={len(pending)} "
            f"identical_duplicate_rows={identical_n} blocking={len(blocking)}",
            flush=True,
        )

        # If all tasks already successful, skip model load.
        if not pending:
            task_type_by_key = load_task_type_by_key(store.paths['tasks'])
            # Already DONE and consistent: do not rewrite DONE/summary/progress/results.
            if store.paths['done'].exists():
                try:
                    consistency = store.validate_done_consistency()
                except Exception as e:  # noqa: BLE001
                    consistency = {'ok': False, 'issues': [str(e)]}
                if consistency.get('ok'):
                    print(
                        'ALREADY_DONE_NO_REWRITE',
                        run_id,
                        'pending=0',
                        'done_ok=1',
                        flush=True,
                    )
                    if store.paths['summary'].exists():
                        try:
                            existing_summary = json.loads(
                                store.paths['summary'].read_text(encoding='utf-8')
                            )
                            print(
                                json.dumps(
                                    existing_summary.get('summary'),
                                    ensure_ascii=False,
                                    indent=2,
                                ),
                                flush=True,
                            )
                        except Exception as e:  # noqa: BLE001
                            print(f'summary_read_warn {e}', flush=True)
                    return 0
                print(
                    'DONE_PRESENT_INCONSISTENT',
                    json.dumps(consistency, ensure_ascii=False),
                    flush=True,
                )
                return 5

            # DONE missing: first-time finish from existing successes only.
            rows = reconcile_rows_task_metadata(list(success.values()), store.paths['tasks'])
            summary = summarize_rows(
                rows, request_k=args.top_k, task_type_by_key=task_type_by_key
            )
            summary['duplicate_rows_identical'] = identical_n
            summary['n_unique_success'] = len(success)
            store.write_summary(summary)
            write_summary_csv(store.paths['summary_csv'], rows, args.top_k)
            progress = store.build_progress(
                planned_n=len(planned),
                success_n=len(success),
                failed_n=0,
                stage='summarizing',
            )
            atomic_write_json = __import__(
                'src.evaluation.eval_run', fromlist=['atomic_write_json']
            ).atomic_write_json
            atomic_write_json(store.paths['progress'], progress)
            try:
                gate = store.publish_done(
                    {
                        'run_id': run_id,
                        'n_success': len(success),
                        'n_planned': len(planned),
                        'metric_version': METRIC_VERSION,
                        'experiment_fingerprint': fp['experiment_fingerprint'],
                        'retrieval_fingerprint': fp.get('retrieval_fingerprint'),
                        'metric_fingerprint': fp.get('metric_fingerprint'),
                        'executor_fingerprint': fp.get('executor_fingerprint'),
                        'summary_sha256': sha256_file(store.paths['summary']),
                        'finished_at': datetime.now().astimezone().isoformat(timespec='seconds'),
                        'note': 'completed from existing unique success records; no re-inference',
                    },
                    planned=planned,
                )
                print('DONE', run_id, 'gate', gate.get('ok'), flush=True)
                print(json.dumps(summary.get('summary'), ensure_ascii=False, indent=2), flush=True)
                return 0
            except RuntimeError as e:
                print('DONE_REFUSED', e, flush=True)
                return 5

        print('build_runtime...', flush=True)
        hb.update_fields(stage='starting', current_task='load_models')
        store.heartbeat(stage='starting', current_task='load_models')
        t_load = time.perf_counter()
        runtime = build_runtime(settings)
        load_s = time.perf_counter() - t_load
        cache = maybe_enable_cache(runtime, bool(args.enable_rerank_cache))
        print(f'ready load={load_s:.1f}s kg={runtime.kg_capability} mock={runtime.graph_client.is_mock} cache={bool(cache)}', flush=True)
        if not args.no_warmup:
            try:
                runtime.retrieve('warmup', 'hybrid', top_k=min(3, args.top_k), paper_id=None, rerank=False)
            except Exception as e:
                print(f'warmup_warn {e}', flush=True)

        recent = defaultdict(list)
        failed = 0
        started = time.perf_counter()
        for idx, task in enumerate(pending, start=1):
            # Re-check disk before inferencing to avoid duplicate work after persist+log failure.
            success, conflicts = store.load_successful_results(allow_recovery=True)
            if store.blocking_conflicts(conflicts):
                print('FATAL_CONFLICTS_MIDRUN', flush=True)
                return 3
            if task['task_key'] in success:
                print(f"skip_already_success {task.get('question_id')}", flush=True)
                continue
            hb.update_fields(
                stage='running',
                current_task=task.get('question_id'),
                completed=len(success),
                total=len(planned),
                remaining=max(0, len(planned) - len(success)),
            )
            store.heartbeat(
                stage='running',
                current_task=task.get('question_id'),
                completed=len(success),
                total=len(planned),
                remaining=max(0, len(planned) - len(success)),
            )
            attempt = 0
            while True:
                attempt += 1
                try:
                    rec = run_one(runtime, task, args)
                    cls = str(task.get('task_type') or 'natural')
                    recent[cls].append(float(rec['elapsed_seconds']))
                    # tentative unique count after this success
                    tentative_n = len(success) + 1
                    progress = store.build_progress(
                        planned_n=len(planned),
                        success_n=tentative_n,
                        failed_n=failed,
                        stage='running',
                        last_success_at=datetime.now().astimezone().isoformat(timespec='seconds'),
                        last_task=task.get('question_id'),
                        last_elapsed=rec['elapsed_seconds'],
                        p50=rolling_percentile(recent[cls], 0.5),
                        p95=rolling_percentile(recent[cls], 0.95),
                        cache=(cache.stats.as_dict() if cache else None),
                        eta_seconds=estimate_eta_seconds(recent, {cls: max(0, len(pending) - idx)}),
                        elapsed_total=time.perf_counter() - started,
                    )
                    status = store.write_success(rec, progress)
                    if status == 'conflict':
                        print(f"CONFLICT_ON_WRITE {task.get('question_id')}", flush=True)
                        return 3
                    if status == 'skipped_identical':
                        print(f"skip_identical_append {task.get('question_id')}", flush=True)
                    success[task['task_key']] = rec
                    # Logging failures must NOT mark the task failed or trigger re-inference.
                    try:
                        rk = int(args.top_k)
                        rkey = f'recall_at_{rk}'
                        rval = (rec.get('metrics') or {}).get(rkey)
                        print(
                            f"{task['plan']} {task.get('question_id')} R={rval} "
                            f"g={len(rec.get('final_graph_ranks') or [])} t={rec['elapsed_seconds']:.2f}s "
                            f"write={status}",
                            flush=True,
                        )
                    except Exception as _print_exc:
                        print(f"print_warn {_print_exc}", flush=True)
                    break
                except Exception as e:
                    err = {
                        'task_key': task['task_key'],
                        'question_id': task.get('question_id'),
                        'attempt': attempt,
                        'error_type': type(e).__name__,
                        'error': str(e),
                        'at': datetime.now().astimezone().isoformat(timespec='seconds'),
                    }
                    deterministic = type(e).__name__ in {'ValueError', 'TypeError', 'KeyError', 'FileNotFoundError'}
                    if attempt > args.max_retries or deterministic:
                        # Only count failure if this task still has no success record.
                        success, _ = store.load_successful_results()
                        if task['task_key'] in success:
                            print(f"ignore_error_after_success {task.get('question_id')} {err['error_type']}", flush=True)
                            break
                        failed += 1
                        progress = store.build_progress(
                            planned_n=len(planned),
                            success_n=len(success),
                            failed_n=failed,
                            stage='running',
                            last_error=err,
                        )
                        store.write_error(err, progress)
                        print(f"ERROR {task.get('question_id')} {err['error_type']}: {e}", flush=True)
                        break
                    time.sleep(0.5)

        # Reload unique successes from disk for summary (ignore identical duplicate rows).
        success, conflicts = store.load_successful_results(allow_recovery=True)
        identical_n = sum(1 for c in conflicts if c.get('type') == 'identical_duplicate')
        rows = reconcile_rows_task_metadata(list(success.values()), store.paths['tasks'])
        task_type_by_key = load_task_type_by_key(store.paths['tasks'])
        summary = summarize_rows(rows, request_k=args.top_k, task_type_by_key=task_type_by_key)
        summary['runtime'] = {
            'load_seconds': load_s,
            'kg_capability': getattr(runtime.kg_capability, 'value', str(runtime.kg_capability)),
            'is_mock': bool(runtime.graph_client.is_mock),
            'cache': (cache.stats.as_dict() if cache else None),
        }
        summary['duplicate_rows_identical'] = identical_n
        summary['n_unique_success'] = len(success)
        store.write_summary(summary)
        write_summary_csv(store.paths['summary_csv'], rows, args.top_k)
        progress = store.build_progress(
            planned_n=len(planned),
            success_n=len(success),
            failed_n=len(store.unresolved_errors(success)),
            stage='summarizing',
        )
        from src.evaluation.eval_run import atomic_write_json as _atomic_write_json
        _atomic_write_json(store.paths['progress'], progress)
        try:
            gate = store.publish_done(
                {
                    'run_id': run_id,
                    'n_success': len(success),
                    'n_planned': len(planned),
                    'metric_version': METRIC_VERSION,
                    'experiment_fingerprint': fp['experiment_fingerprint'],
                    'summary_sha256': sha256_file(store.paths['summary']),
                    'finished_at': datetime.now().astimezone().isoformat(timespec='seconds'),
                },
                planned=planned,
            )
            print('DONE', run_id, flush=True)
            print(json.dumps(summary.get('summary'), ensure_ascii=False, indent=2), flush=True)
            return 0
        except RuntimeError as e:
            print('DONE_REFUSED', e, flush=True)
            print(json.dumps(summary.get('summary'), ensure_ascii=False, indent=2), flush=True)
            return 5
    finally:
        store.release_lock()


if __name__ == '__main__':
    raise SystemExit(main())
