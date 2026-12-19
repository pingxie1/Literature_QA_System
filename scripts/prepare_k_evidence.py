"""Freeze the actual model inputs for paired prompts. Retrieval only, no generation."""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from _bootstrap import ROOT
from src.config.settings import load_config
from src.generation.llm_cache import LLMResponseCache
from src.generation.prompt_builder import build_prompt
from src.pipeline.batch_runner import _atomic_write
from src.pipeline.qa_pipeline import build_runtime
from src.schemas.retrieval import Matched


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def key(task):
    return digest({k: task[k] for k in (
        "question", "paper_id", "mode", "strategy", "top_k", "graph_candidate_k",
        "graph_hops", "graph_min_slots", "entity_strategy", "require_citation_intent", "record_stages"
    )})


def render(task, row):
    matched = [Matched.model_validate(x) for x in row["matched"]]
    ids = [x.result_id for x in matched]
    if not ids or len(set(ids)) != len(ids) or any(
        task["paper_id"] and x.paper_id != task["paper_id"] for x in matched
    ):
        raise ValueError("empty, duplicate or out-of-scope evidence")
    messages = build_prompt(task["question"], matched,
                            structured_graph_evidence=task["structured_graph_evidence"])
    return matched, messages


def prepare(tasks, path):
    cfg = load_config()
    unique = {key(t): t for t in tasks}
    signature = digest([list(unique), cfg.retrieval.model_dump(mode="json"),
                        cfg.embedding.model_dump(mode="json"), cfg.neo4j.dataset_id])
    data = {"schema": "retrieval_only_v1", "signature": signature,
            "total": len(unique), "rows": {}}
    if path.exists():
        data = json.loads(path.read_text(encoding="utf8"))
        if signature != data["signature"]:
            raise ValueError("incompatible evidence file")
    if set(unique) == set(data["rows"]):
        return
    started = time.perf_counter()
    runtime = build_runtime(settings=cfg, cache=LLMResponseCache(enabled=False))
    try:
        data.update(pid=os.getpid(), load_s=time.perf_counter()-started,
                    kg=runtime.kg_capability.value)
        _atomic_write(path, data)
        for uid, t in unique.items():
            if uid in data["rows"]:
                continue
            start = time.perf_counter()
            hits = runtime.retrieve(**{k: t[k] for k in (
                "question", "mode", "top_k", "paper_id", "entity_strategy",
                "require_citation_intent", "graph_candidate_k", "graph_min_slots",
                "graph_hops", "record_stages")})
            row = dict(question=t["question"], paper_id=t["paper_id"], strategy=t["strategy"],
                       matched=[x.model_dump(mode="json") for x in hits],
                       timings=runtime.last_retrieve_timings, retrieval_s=time.perf_counter()-start,
                       degradation=runtime.last_graph_degradation,
                       route=getattr(runtime.last_entity_resolve, "reason", None))
            render(t, row)
            data["rows"][uid] = row
            _atomic_write(path, data)
    finally:
        runtime.close()


if __name__ == "__main__":
    from run_j_answer_batch import load_j_tasks
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    prepare(load_j_tasks(args.tasks), args.output)
