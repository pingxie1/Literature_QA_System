"""M4 真实问答验收。显式执行才调用项目配置的在线模型，禁用答案缓存。"""
import argparse
import json
import time

from _bootstrap import ROOT
from src.config.settings import load_config
from src.generation.llm_cache import LLMResponseCache
from src.pipeline.qa_pipeline import build_runtime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True, help="调用在线模型")
    settings = load_config()
    parser.add_argument("--resume", action="store_true", help="仅重试失败或未完成的问答")
    args = parser.parse_args()
    settings.retrieval.definition_channel.enabled = True
    settings.neo4j.dataset_id = "curated_v3"
    settings.neo4j.curated_dir = "data/graph/curated/v3"
    tasks = [
        ("RAG 使用什么检索器和生成器？", {"P002:c0028", "P002:c0032"}),
        ("DPR 是什么架构？", {"P002:c0028"}),
        ("什么是 BART-large？", {"P002:c0032"}),
    ]
    path = ROOT / "storage/logs/definition_answers.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    pipe = build_runtime(settings, cache=LLMResponseCache(enabled=False))
    prior = json.loads(path.read_bytes()) if args.resume and path.exists() else []
    completed = {r["question"]: r for r in prior if r["passed"]}
    results = []
    called = False
    try:
        for question, expected in tasks:
            if question in completed:
                results.append(completed[question])
                continue
            if called:
                time.sleep(settings.batch.interval_seconds)
            called = True
            answer = pipe.answer_question(question, "hybrid_kg", 5, "P002", record_stages=True)
            trace = pipe.last_answer_trace
            validation = trace.get("validation", {})
            passed = (trace.get("llm_called") and answer.status == "answered"
                      and validation.get("ok") and not validation.get("errors") and not validation.get("warnings")
                      and {c["chunk_id"] for c in answer.citations} == expected
                      and all(c["pdf_pages"] == [3] for c in answer.citations))
            record = dict(question=question, answer=answer.answer, citations=answer.citations,
                          status=answer.status, runtime=answer.runtime.model_dump(mode="json"),
                          validation=validation, decision=trace["definition_decision"], passed=bool(passed))
            results.append(record)
            path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8")
            print(question, answer.status, answer.evidence_ids, validation, bool(passed), flush=True)
            if answer.status == "error":
                break
    finally:
        pipe.close()
    return 0 if len(results) == len(tasks) and all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())