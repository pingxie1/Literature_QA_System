"""发布前补表。replay 和 routing 离线运行，smoke 和 recheck 调用真实模型。"""
import argparse
import csv
import json
import os
import time

from _bootstrap import ROOT
from evaluate_kg_heldout import _build_shared_backbone, _make_group_pipeline
from prepare_k_evidence import digest, key
from src.chunking.store import active_version
from src.config.settings import load_config
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.llm_cache import LLMResponseCache
from src.generation.llm_client import MockLLM
from src.pipeline.batch_runner import _atomic_write
from src.pipeline.qa_pipeline import build_runtime, resolve_strategy_plan
from src.schemas.retrieval import Matched

LOGS = ROOT / "storage/logs"
K = LOGS / "k1_k_final/K_FINAL_20261220_030200"
J = LOGS / "k1_j_retrieval/J_FINAL_20261220_014800/plan/j_final_items.json"


def replay():
    frozen = json.loads((K / "live/answers.json").read_bytes())
    inputs = json.loads((K / "inputs.json").read_bytes())
    if digest(inputs) != frozen["plan"]["inputs_digest"]:
        raise ValueError("K 输入指纹不符")
    rows = []
    for task in frozen["plan"]["tasks"]:
        original = frozen["results"][task["task_id"]]
        if not original["raw_response"]:
            continue
        evidence = [Matched.model_validate(x) for x in inputs["rows"][key(task)]["matched"]]
        if original["result_ids"] != [m.result_id for m in evidence]:
            raise ValueError("冻结证据顺序不符")
        draft = parse_answer(original["raw_response"], question=task["question"], mode=task["mode"])
        checked = validate_citations(draft, evidence)
        answer = checked.details["answer"]
        before = original["answer"]
        rows.append(dict(task_id=task["task_id"], draft=draft.status, before=before["status"],
                         after=answer["status"], old_answer=before["answer"], new_answer=answer["answer"],
                         old_ids="|".join(before["evidence_ids"]), new_ids="|".join(answer["evidence_ids"]),
                         old_warnings="|".join(original["validation"]["warnings"]),
                         new_warnings="|".join(checked.warnings)))
    if len(rows) != 24:
        raise ValueError("冻结响应数不符")
    with (LOGS / "replay_diff.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("重放", len(rows), "状态变化", sum(r["before"] != r["after"] for r in rows))


def routing():
    items = json.loads(J.read_bytes())["items"]
    negatives = [r for r in items if r.get("expected_relation_ids") == []]
    control = next(r for r in items if r["id"] == "cite:P006:scope_nl")
    if len(negatives) != 8:
        raise ValueError("严格路由题单不符")
    cfg = load_config()
    shared = _build_shared_backbone(cfg, active_version())
    pipe, mode = _make_group_pipeline("v1", cfg, shared, MockLLM())
    records = []
    try:
        for item in [control, *negatives]:
            for strategy in ("S", "S3"):
                plan = resolve_strategy_plan(strategy)
                hits = pipe.retrieve(item["question"], mode, 5, item["paper_id"],
                                     entity_strategy=strategy, require_citation_intent=True,
                                     graph_min_slots=plan["graph_min_slots"], graph_candidate_k=30)
                if pipe.kg_capability.value != "KG_READY" or pipe.last_graph_degradation:
                    raise RuntimeError("图谱降级，结果无效")
                records.append(dict(id=item["id"], strategy=strategy, positive=item is control,
                                    kg=pipe.kg_capability.value, reason=pipe.last_entity_resolve.reason,
                                    attempted=pipe.last_graph_query_attempted,
                                    graph_ids=[m.result_id for m in hits if m.channel == "graph"],
                                    replaced=pipe.last_quota_decision.replaced_text_ids))
            _atomic_write(LOGS / "strict_v1_routing.json", records)
            print(item["id"], flush=True)
    finally:
        pipe.close()


def smoke(recheck=False):
    cfg = load_config()
    if cfg.llm.model_name != "glm-5.3-flash" or cfg.llm.reasoning_effort != "low" or cfg.llm.thinking:
        raise ValueError("本组实测要求 glm-5.3-flash、low 且不覆盖 thinking")
    if not recheck:
        os.environ["OMP_NUM_THREADS"] = "4"
    cfg.llm.timeout_seconds = 60
    cfg.llm.max_retries = 0
    questions = ["RAG 使用什么检索器？", "DPR 在 Natural Questions 上如何评测？",
                 "哪些论文使用了 FEVER 数据集？", "P001 的 DPR 在 Natural Questions 上用了哪些指标？",
                 "哪些论文和 P002 使用了相同的数据集？", "P012 中 Hit@1 指标的定义是什么？",
                 "RAG 使用了 FEVER 吗？"]
    if not cfg.llm.api_key:
        raise RuntimeError("在线复测需要配置 LLM_API_KEY")
    order = (2, 2, 3, 3) if recheck else (1, 1, 2, 2, 3, 3, 4, 5, 6, 7)
    output = LOGS / ("qa_glm53_low_recheck.json" if recheck else "qa_glm53_low_smoke.json")
    report = dict(model=cfg.llm.model_name, reasoning_effort=cfg.llm.reasoning_effort,
                  timeout=60, top_k=5, threads=os.getenv("OMP_NUM_THREADS", "default"),
                  questions=questions, rows=[])
    start = time.perf_counter()
    pipe = build_runtime(cfg, cache=LLMResponseCache(enabled=False))
    report["load_s"] = round(time.perf_counter() - start, 3)
    try:
        if pipe.graph_client.is_mock or pipe.kg_capability.value != "KG_READY":
            raise RuntimeError("本组实测要求真实图谱就绪")
        pipe.llm_channel.truncation_max_tokens = pipe.llm_channel.max_tokens
        for i in order:
            pid = {1: "P002", 4: "P001", 6: "P012"}.get(i)
            ans = pipe.answer_question(questions[i-1], mode="hybrid_kg", paper_id=pid, bypass_cache=True)
            trace = pipe.last_answer_trace
            report["rows"].append(dict(
                qid=i, paper_id=pid, status=ans.status, answer=ans.answer, ids=ans.evidence_ids,
                results=trace.get("result_ids"), runtime=ans.runtime.model_dump(),
                validation=trace.get("validation"), timings=trace["retrieve_timings"],
                usage=pipe.llm.last_usage, elapsed=trace["elapsed_seconds"],
                http=pipe.llm.last_http_status, code=pipe.llm.last_error_code))
            _atomic_write(output, report)
            if ans.runtime.llm_status in ("auth_failed", "response_invalid", "rate_limited"):
                break
    finally:
        pipe.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=["replay", "routing", "smoke", "recheck"])
    args = parser.parse_args()
    LOGS.mkdir(exist_ok=True, parents=True)
    if args.check in {"smoke", "recheck"}:
        smoke(recheck=args.check == "recheck")
    else:
        {"replay": replay, "routing": routing}[args.check]()
