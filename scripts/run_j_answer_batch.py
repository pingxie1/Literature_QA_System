"""K1-J 实验性回答批处理入口（可恢复、逐题落盘、详细追溯）。

默认仅校验任务清单并打印调用统计，不加载模型、不联网。
--dry-run 使用不联网的确定性占位模型跑真实检索与提示词/引用校验链路。
--execute 真实调用配置的生成模型（可能产生费用，须获得授权后显式使用）。

任务 JSON 支持 {"tasks": [...]} 或数组，字段：
task_id, question, paper_id, strategy(A/B/S/S3), prompt_style(legacy/structured_graph),
top_k, graph_candidate_k, graph_hops, record_stages, group, note。
"""

from __future__ import annotations

import argparse
import json
import os
import time
from contextlib import contextmanager
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from prepare_k_evidence import digest, key, prepare, render
from src.config.settings import load_config
from src.generation.llm_cache import prompt_digest
from src.generation.llm_channel import LLMChannel
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.pipeline.batch_runner import _atomic_write
from src.generation.llm_client import BaseLLM, OpenAICompatibleLLM
from src.pipeline.qa_pipeline import (
    resolve_prompt_style,
    resolve_strategy_plan,
)

MAX_CALLS, MAX_TOKENS, TOTAL = 30, 8000, 240000


class DryRunLLM(BaseLLM):
    """不联网占位模型：用于验证检索/提示词/引用校验链路，不代表真实回答质量。"""

    name = "k1_j_dry_run_no_network"

    def generate(self, messages: list[dict], **kwargs) -> str:
        del messages, kwargs
        return json.dumps(
            {
                "answer": "根据当前检索证据，无法确定。",
                "evidence_ids": [],
                "status": "insufficient_evidence",
            },
            ensure_ascii=False,
        )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _resolve(path_text: str) -> Path:
    path = Path(path_text)
    return path if path.is_absolute() else ROOT / path


def load_j_tasks(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("tasks") if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise ValueError("任务文件必须是非空数组或 {tasks: [...]}")
    tasks: list[dict] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"第 {index} 条任务不是对象")
        task_id = str(item.get("task_id") or "").strip()
        question = str(item.get("question") or "").strip()
        if not task_id or not question:
            raise ValueError(f"第 {index} 条任务缺少 task_id/question")
        if task_id in seen:
            raise ValueError(f"task_id 重复: {task_id}")
        seen.add(task_id)
        strategy = str(item.get("strategy") or "").strip().upper()
        plan = resolve_strategy_plan(strategy)
        prompt_style = str(item.get("prompt_style") or "legacy").strip()
        style_key, prompt_version, structured = resolve_prompt_style(prompt_style)
        top_k = int(item.get("top_k") or 5)
        if top_k <= 0:
            raise ValueError(f"{task_id}: top_k 必须大于 0")
        task = {
            "task_id": task_id,
            "question": question,
            "paper_id": (str(item.get("paper_id")).strip() or None)
            if item.get("paper_id") is not None
            else None,
            "strategy": plan["strategy"],
            "prompt_style": style_key,
            "prompt_version": prompt_version,
            "structured_graph_evidence": structured,
            "mode": plan["mode"],
            "entity_strategy": plan["entity_strategy"],
            "require_citation_intent": plan["require_citation_intent"],
            "graph_min_slots": plan["graph_min_slots"],
            "top_k": top_k,
            "graph_candidate_k": (
                int(item["graph_candidate_k"])
                if item.get("graph_candidate_k") is not None
                else None
            ),
            "graph_hops": (
                int(item["graph_hops"]) if item.get("graph_hops") is not None else None
            ),
            "record_stages": bool(item.get("record_stages", False)),
            "question_id": item.get("source_question_id") or task_id,
            "group": item.get("group"),
            "note": item.get("note"),
        }
        tasks.append(task)
    return tasks



@contextmanager
def single_writer(path):
    """OS releases the lock even after an interrupted process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix + ".lock").open("a+b") as f:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def run(tasks, inputs, path, cfg, *, dry, limit=MAX_CALLS):
    if not 0 < len(tasks) <= MAX_CALLS or not 0 <= limit <= MAX_CALLS:
        raise ValueError("task or request limit")
    if not 0 < cfg.max_tokens <= MAX_TOKENS:
        raise ValueError("token limit")
    if inputs.get("schema") != "retrieval_only_v1":
        raise ValueError("expected retrieval-only inputs")
    client = DryRunLLM() if dry else OpenAICompatibleLLM(
        api_key=cfg.api_key, base_url=cfg.base_url, model_name=cfg.model_name,
        timeout_seconds=cfg.timeout_seconds)
    # Never spend a second request before all first attempts. No automatic retries.
    model = client.name if dry else cfg.model_name
    channel = LLMChannel(client, model_name=model, temperature=cfg.temperature,
                         max_tokens=cfg.max_tokens, max_retries=0,
                         truncation_max_tokens=cfg.max_tokens)
    params = dict(model=model, temperature=cfg.temperature, max_tokens=cfg.max_tokens,
                  timeout=cfg.timeout_seconds, endpoint_digest=digest(cfg.base_url))
    prepared = {}
    for t in tasks:
        row = inputs["rows"][key(t)]
        matches, messages = render(t, row)
        prepared[t["task_id"]] = (row, matches, messages)
    prompts = {tid: prompt_digest(p[2]) for tid, p in prepared.items()}
    plan = dict(schema="k1_answer_v2", mode="dry_run" if dry else "execute",
                tasks=tasks, params=params, limit=limit, prompts=prompts,
                inputs_digest=digest(inputs))
    data = dict(plan=plan, results={}, requests=[], created_at=_now(), halt=None)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf8"))
        if data.get("plan") != plan:
            raise ValueError("incompatible mode, model, tasks, parameters or evidence")
    if data["halt"]:
        return data
    ledger = data["requests"]
    results = data["results"]
    # A crash between reservation and final commit is inherently ambiguous.
    # Keep that request charged, never resend it, continue other missing tasks.
    for entry in ledger:
        if entry["state"] == "reserved":
            entry["state"] = "uncertain"
            tid = entry["task_id"]
            results[tid] = dict(task_id=tid, status="error", retryable=False,
                                calls=sum(r["task_id"] == tid for r in ledger),
                                failure_reason="uncertain_delivery")
    _atomic_write(path, data)
    for t in sorted(tasks, key=lambda x: x["task_id"] in results):
        tid = t["task_id"]
        if tid in results and not results[tid].get("retryable"):
            continue
        if not dry and len(ledger) >= limit:
            break
        row, matched, messages = prepared[tid]
        before = len(ledger)

        committed = False

        def reserve(payload):
            nonlocal committed
            amount = payload["max_tokens"]
            if (len(ledger) >= limit or not 0 < amount <= MAX_TOKENS or
                    sum(r["max_tokens"] for r in ledger) + amount > TOTAL or
                    amount != cfg.max_tokens or prompt_digest(payload["messages"]) != prompts[tid]):
                raise ValueError("request blocked")
            ledger.append(dict(task_id=tid, max_tokens=amount, state="reserved", time=_now()))
            _atomic_write(path, data)
            committed = True

        if not dry:
            client.before_request = reserve
        start = time.perf_counter()
        call = channel.complete(messages)
        gen = time.perf_counter() - start
        if not dry and (not committed or len(ledger) != before + 1):
            raise RuntimeError("no request reservation: stop")
        if not dry:
            ledger[-1].update(state=call.status.value, http=client.last_http_status,
                              api_code=client.last_error_code, usage=client.last_usage,
                              generation_s=gen)
        raw = call.text
        if raw and cfg.api_key:
            raw = raw.replace(cfg.api_key, "***")
        result = dict(task_id=tid, question_id=t["question_id"], strategy=t["strategy"],
                      prompt_style=t["prompt_style"], prompt_version=t["prompt_version"],
                      params=params, model=model, prompt_digest=prompts[tid],
                      result_ids=[m.result_id for m in matched],
                      relation_ids=[m.child.metadata.get("relation_id") for m in matched
                                    if m.channel == "graph"],
                      visible_messages=messages, raw_response=raw, status="error",
                      usage=getattr(client, "last_usage", {}), cache_hit=False,
                      calls=sum(r["task_id"] == tid for r in ledger),
                      retrieval_s=row["retrieval_s"], generation_s=gen,
                      retryable=call.retryable, failure_reason=None if call.ok else call.status.value,
                      answer=None, validation=None)
        if call.ok:
            try:
                draft = parse_answer(raw, question=t["question"], mode=t["mode"])
                checked = validate_citations(draft, matched)
                answer = checked.details["answer"]
                result.update(answer=answer, status=answer["status"],
                              validation=dict(ok=checked.ok, errors=checked.errors,
                                              warnings=checked.warnings))
            except Exception as exc:
                result["failure_reason"] = type(exc).__name__
        elif not dry:
            status = client.last_http_status
            if (status in {400, 401, 402, 403, 404, 405, 410, 422} or
                    client.last_error_code in {"1113", "1211", "1212"} or
                    (len(ledger) >= 2 and all(r["http"] == 429 for r in ledger[-2:])) or
                    (len(ledger) >= 3 and all(r["state"] != "ok" for r in ledger[-3:]))):
                data["halt"] = call.status.value
        result.update(total_s=row["retrieval_s"] + time.perf_counter()-start,
                      finished_at=_now())
        results[tid] = result
        _atomic_write(path, data)
        if data["halt"]:
            break
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--output")
    parser.add_argument("--inputs", help="paired retrieval-only snapshot")
    parser.add_argument("--max-new-calls", type=int, default=MAX_CALLS,
                        help="persistent HTTP ceiling including prior attempts")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    tasks = load_j_tasks(_resolve(args.tasks))
    summary = dict(tasks=len(tasks), unique_questions=len({(t["question"], t["paper_id"]) for t in tasks}),
                   combos=Counter(t["strategy"]+"+"+t["prompt_style"] for t in tasks),
                   versions=Counter(t["prompt_version"] for t in tasks))
    if not args.dry_run and not args.execute:
        print(json.dumps(summary))
        return 0
    cfg = load_config().llm
    if args.execute and (cfg.model_name != "glm-4.7-flashx" or not cfg.api_key or not cfg.base_url):
        parser.error("model unavailable or outside K1 authorization")
    path = _resolve(args.output or ("storage/batch/k_dry.json" if args.dry_run else "storage/batch/k_live.json"))
    with single_writer(path):
        if args.inputs:
            source = _resolve(args.inputs)
        else:
            source = path.with_suffix(".inputs.json")
            prepare(tasks, source)
        inputs = json.loads(source.read_text(encoding="utf8"))
        data = run(tasks, inputs, path, cfg, dry=args.dry_run, limit=args.max_new_calls)
        ok = sum(r["status"] != "error" for r in data["results"].values())
        print(json.dumps(dict(summary, ok=ok, requests=len(data["requests"]), halt=data["halt"])))
        return 0 if ok == len(tasks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
