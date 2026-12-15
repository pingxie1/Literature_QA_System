"""S29 阶段3：可恢复批处理、请求预算、限流熔断与缓存隔离。"""

from __future__ import annotations

import json

import pytest

from src.config.settings import BatchConfig, load_config
from src.exceptions import LLMRateLimitError
from src.generation.llm_cache import LLMResponseCache
from src.generation.llm_client import BaseLLM
from src.pipeline.batch_runner import BatchTask, load_tasks, run_batch
from src.pipeline.qa_pipeline import build_runtime
from src.schemas.answer import AnswerResult, AnswerStatus
from src.schemas.runtime import RuntimeStatus


def _result(question: str, *, status: str = AnswerStatus.ANSWERED, llm_status: str = "ok", attempts: int = 1, cache_hit: bool = False):
    runtime = RuntimeStatus(
        requested_mode="hybrid",
        channels=["vector", "bm25"],
        llm_called=not cache_hit,
        llm_status=llm_status,
        llm_attempts=attempts,
        cache_hit=cache_hit,
        degraded=status == AnswerStatus.ERROR,
        failure_reason=None if status != AnswerStatus.ERROR else f"模拟失败: {llm_status}",
    )
    return AnswerResult(
        question=question,
        answer="可展示答案。" if status == AnswerStatus.ANSWERED else "生成失败，本次没有可用的模型回答。",
        status=status,
        mode="hybrid",
        evidence_ids=[],
        citations=[],
        runtime=runtime,
    )


class _FakeRuntime:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[str] = []

    def answer_question(self, question, mode="hybrid", top_k=5, paper_id=None):
        del mode, top_k, paper_id
        self.calls.append(question)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _tasks(count: int) -> list[BatchTask]:
    return [BatchTask(task_id=f"T{i}", question=f"问题{i}") for i in range(1, count + 1)]


def _cfg(**kwargs) -> BatchConfig:
    defaults = {"max_requests_per_run": 10, "max_consecutive_rate_limited": 1, "interval_seconds": 0.0, "max_concurrency": 1}
    defaults.update(kwargs)
    return BatchConfig(**defaults)


def test_resume_skips_succeeded_and_only_reruns_failed(tmp_path):
    tasks = _tasks(2)
    out = tmp_path / "results.json"
    first = _FakeRuntime(
        [
            _result(tasks[0].question),
            _result(tasks[1].question, status=AnswerStatus.ERROR, llm_status="rate_limited", attempts=4),
        ]
    )
    data = run_batch(tasks, first, out, config=_cfg())
    assert data["last_run"]["stop_reason"] == "rate_limited"
    assert data["results"]["T1"]["status"] == AnswerStatus.ANSWERED
    assert data["results"]["T2"]["failure_category"] == "server_rate_limited"
    assert data["results"]["T2"]["llm_attempts"] == 4

    before = json.loads(out.read_text(encoding="utf-8"))
    second = _FakeRuntime([_result(tasks[1].question)])
    data2 = run_batch(tasks, second, out, config=_cfg())
    assert second.calls == [tasks[1].question]  # T1 不重跑
    assert data2["last_run"]["skipped"] == ["T1"]
    assert data2["last_run"]["processed"] == ["T2"]
    assert len(data2["results"]) == 2
    assert data2["results"]["T1"]["finished_at"] == before["results"]["T1"]["finished_at"]
    assert data2["results"]["T2"]["status"] == AnswerStatus.ANSWERED
    assert len(data2["run_history"]) == 2
    json.loads(out.read_text(encoding="utf-8"))  # 仍是合法 JSON


def test_request_budget_stops_without_marking_pending(tmp_path):
    tasks = _tasks(3)
    out = tmp_path / "budget.json"
    fake = _FakeRuntime([_result(t.question) for t in tasks])
    data = run_batch(tasks, fake, out, config=_cfg(max_requests_per_run=2))
    assert fake.calls == [tasks[0].question, tasks[1].question]
    assert data["last_run"]["stop_reason"] == "request_budget_exhausted"
    assert data["last_run"]["attempts_used"] == 2
    assert "T3" not in data["results"]
    # 下次续跑只跑 T3
    fake2 = _FakeRuntime([_result(tasks[2].question)])
    data2 = run_batch(tasks, fake2, out, config=_cfg(max_requests_per_run=2))
    assert fake2.calls == [tasks[2].question]
    assert data2["last_run"]["skipped"] == ["T1", "T2"]
    assert data2["results"]["T3"]["status"] == AnswerStatus.ANSWERED


def test_failure_categories_distinguish_429_timeout_and_empty_body(tmp_path):
    tasks = _tasks(3)
    out = tmp_path / "cats.json"
    fake = _FakeRuntime(
        [
            _result(tasks[0].question, status=AnswerStatus.ERROR, llm_status="rate_limited", attempts=4),
            _result(tasks[1].question, status=AnswerStatus.ERROR, llm_status="timeout", attempts=2),
            _result(tasks[2].question, status=AnswerStatus.ERROR, llm_status="empty_response", attempts=1),
        ]
    )
    data = run_batch(tasks, fake, out, config=_cfg(max_requests_per_run=20, max_consecutive_rate_limited=2))
    assert data["results"]["T1"]["failure_category"] == "server_rate_limited"
    assert data["results"]["T2"]["failure_category"] == "server_timeout"
    assert data["results"]["T3"]["failure_category"] == "model_empty_response"
    # 429 只有连续达到阈值才停止；这里连续 1 次 < 2，所以继续跑完
    assert data["last_run"]["stop_reason"] == "completed"


def test_mid_run_exception_preserves_previous_success_and_scrubs_secret(tmp_path):
    tasks = _tasks(3)
    out = tmp_path / "crash.json"
    fake = _FakeRuntime(
        [
            _result(tasks[0].question),
            RuntimeError("upstream error sk-abcdef123456"),
            _result(tasks[2].question),
        ]
    )
    data = run_batch(tasks, fake, out, config=_cfg())
    assert data["results"]["T1"]["status"] == AnswerStatus.ANSWERED
    assert data["results"]["T2"]["failure_category"] == "runner_exception"
    assert "sk-abcdef123456" not in data["results"]["T2"]["failure_reason"]
    assert data["results"]["T3"]["status"] == AnswerStatus.ANSWERED
    assert json.loads(out.read_text(encoding="utf-8"))["results"]["T1"]["status"] == AnswerStatus.ANSWERED


def test_interval_is_applied_between_executed_tasks(tmp_path):
    tasks = _tasks(3)
    slept: list[float] = []
    fake = _FakeRuntime([_result(t.question) for t in tasks])
    run_batch(tasks, fake, tmp_path / "sleep.json", config=_cfg(interval_seconds=7.5), sleep=slept.append)
    assert slept == [7.5, 7.5]


def test_concurrency_above_one_is_rejected(tmp_path):
    cfg = _cfg()
    cfg.max_concurrency = 2
    with pytest.raises(ValueError, match="串行"):
        run_batch(_tasks(1), _FakeRuntime([_result("问题1")]), tmp_path / "x.json", config=cfg)


def test_existing_output_with_different_question_is_rejected(tmp_path):
    out = tmp_path / "mismatch.json"
    run_batch(_tasks(1), _FakeRuntime([_result("问题1")]), out, config=_cfg())
    changed = [BatchTask(task_id="T1", question="换了一道题")]
    with pytest.raises(ValueError, match="不一致"):
        run_batch(changed, _FakeRuntime([_result("换了一道题")]), out, config=_cfg())


def test_load_tasks_rejects_duplicate_ids(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(
        json.dumps({"tasks": [{"task_id": "Q1", "question": "a"}, {"task_id": "Q1", "question": "b"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="重复"):
        load_tasks(path)


def test_batch_llm_rate_limit_does_not_pollute_success_cache(tmp_path):
    """真实 Pipeline + 429：失败响应不进 LLM 缓存，续跑成功后才写入。"""

    class _FlakyLLM(BaseLLM):
        name = "flaky-test"

        def __init__(self):
            self.calls = 0

        def generate(self, messages, **kwargs):
            del kwargs
            self.calls += 1
            if self.calls == 1:
                raise LLMRateLimitError("429 服务端拥塞")
            import re

            user = next(item["content"] for item in reversed(messages) if item.get("role") == "user")
            ids = re.findall(r"^\[(.+?)\] paper=", user, flags=re.MULTILINE)
            return json.dumps(
                {
                    "answer": f"依据证据：{ids[0]} [{' '.join(ids[:1])}]。" if ids else "无法确定。",
                    "evidence_ids": ids[:1],
                    "status": "answered" if ids else "insufficient_evidence",
                },
                ensure_ascii=False,
            )

    settings = load_config()
    settings.embedding.provider = "hash"
    settings.retrieval.rerank.enabled = False
    settings.llm.max_retries = 0
    cache = LLMResponseCache(tmp_path / "llm_cache.json")
    llm = _FlakyLLM()
    runtime = build_runtime(settings=settings, llm=llm, cache=cache)
    cache_path = tmp_path / "llm_cache.json"

    tasks = [BatchTask(task_id="T1", question="DPR 在 Natural Questions 上如何评测？", paper_id="P002")]
    out = tmp_path / "batch.json"
    data = run_batch(tasks, runtime, out, config=_cfg())
    assert data["results"]["T1"]["failure_category"] == "server_rate_limited"
    assert len(cache) == 0
    assert not cache_path.exists() or json.loads(cache_path.read_text(encoding="utf-8"))["entries"] == {}

    data2 = run_batch(tasks, runtime, out, config=_cfg())
    assert data2["results"]["T1"]["status"] == AnswerStatus.ANSWERED
    assert data2["last_run"]["processed"] == ["T1"]
    assert len(cache) == 1
    entries = json.loads(cache_path.read_text(encoding="utf-8"))["entries"]
    assert len(entries) == 1
