"""阶段 F：默认配置、超时覆盖与离线检索基准工具测试（不访问网络/不调用真实 LLM）。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from src.config.settings import LLMConfig, RerankConfig, load_config
from src.exceptions import ConfigError
from src.retrieval.reranker import BaseReranker, BgeReranker

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
EXPECTED_IDS = [
    "s24:Q1",
    "s24:Q2",
    "s24:Q3",
    "s24:Q4",
    "s24:Q5",
    "s29_heldout:H1",
    "s29_heldout:H2",
    "s29_heldout:H3",
    "s29_heldout:H4",
    "s29_heldout:H5",
    "s29_eval19:P002:datasets",
    "s29_eval19:P002:metrics",
]


def _load_script(name: str):
    scripts_dir = str(SCRIPTS)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(
        f"phase_f_{name}_under_test", path
    )
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_default_llm_timeout_and_rerank_batch_size_are_updated():
    settings = load_config()
    assert settings.llm.timeout_seconds == 120.0
    assert LLMConfig().timeout_seconds == 120.0
    assert settings.retrieval.rerank.batch_size == 8
    assert RerankConfig().batch_size == 8
    assert BgeReranker("unused").batch_size == 8


def test_other_config_defaults_are_unchanged():
    settings = load_config()
    assert settings.llm.max_tokens == 8000
    assert settings.llm.truncation_retry_max_tokens == 12000
    assert settings.llm.max_retries == 3
    assert settings.llm.retry_base_delay == 10.0
    assert settings.llm.retry_max_delay == 60.0
    assert settings.retrieval.rerank.candidate_k == 30
    assert settings.retrieval.rerank.max_length == 512
    assert settings.retrieval.rerank.enabled is True
    assert settings.retrieval.default_mode == "hybrid_kg"
    assert settings.retrieval.parent_context.enabled is True
    assert settings.embedding.batch_size == 16
    assert settings.batch.interval_seconds == 60.0
    assert settings.batch.max_concurrency == 1


@pytest.mark.parametrize("value", ["0", "-1", "-0.5"])
def test_config_validation_rejects_non_positive_timeout(tmp_path, value):
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"llm:\n  timeout_seconds: {value}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="timeout_seconds"):
        load_config(config_path=config_path, env_path=tmp_path / "missing.env")


def test_single_run_timeout_override_still_works_and_default_is_120(
    tmp_path, monkeypatch
):
    script = _load_script("eval_answer_diagnostic")
    captured: list[float] = []

    class _FakeLLM:
        name = "fake"

        def __init__(self, **kwargs):
            captured.append(float(kwargs["timeout_seconds"]))

        def generate(self, messages, **kwargs):
            del messages, kwargs
            return "{}"

    class _FakeRuntime:
        settings = None
        last_retrieve_timings: dict[str, float] = {}

        def answer_question(self, question, **kwargs):
            del question, kwargs
            raise AssertionError("fake run_batch 不应调用 runtime")

    def _fake_build_runtime(settings, llm):
        del settings, llm
        return _FakeRuntime()

    def _fake_run_batch(tasks, runtime, output_path, config=None):
        del tasks, runtime, output_path, config
        return {
            "last_run": {
                "processed": [],
                "skipped": [],
                "attempts_used": 0,
                "stop_reason": "completed",
                "budget": 60,
                "interval_seconds": 0.0,
                "max_consecutive_rate_limited": 3,
            },
            "run_history": [],
            "results": {},
        }

    monkeypatch.setattr(script, "OpenAICompatibleLLM", _FakeLLM)
    monkeypatch.setattr(script, "build_runtime", _fake_build_runtime)
    monkeypatch.setattr(script, "run_batch", _fake_run_batch)

    def _run(prefix: str, extra: list[str]) -> int:
        workdir = tmp_path / prefix
        workdir.mkdir(parents=True, exist_ok=True)
        argv = [
            "eval_answer_diagnostic.py",
            "--tasks",
            str(workdir / "tasks.json"),
            "--output",
            str(workdir / "diag.json"),
            "--cache-path",
            str(workdir / "cache.json"),
            "--summary-path",
            str(workdir / "summary.json"),
            "--attempts-log",
            str(workdir / "attempts.json"),
            "--retrieval-log",
            str(workdir / "retrieval.json"),
            *extra,
        ]
        monkeypatch.setattr(sys, "argv", argv)
        return script.main()

    _run("default", [])
    _run("override", ["--timeout-seconds", "45"])
    assert captured == [120.0, 45.0]


def test_benchmark_selects_exact_fixed_12_questions():
    module = _load_script("benchmark_local_retrieval")
    selected = module.select_fixed_questions(ROOT / "eval" / "gold.json")
    assert [item["id"] for item in selected] == EXPECTED_IDS
    assert len(selected) == 12
    assert all(item["paper_id"] == "P002" and item["split"] == "dev" for item in selected)
    assert next(item for item in selected if item["id"] == "s29_heldout:H3")[
        "gold_chunk_ids"
    ] == ["P002:c0063"]


def test_benchmark_summary_aggregates_timings_and_gold_hits():
    module = _load_script("benchmark_local_retrieval")
    rows = [
        {
            "timings": {"rerank": 10.0, "total": 11.0},
            "gold_hit_at_5": {"hit_count": 2, "total": 2},
        },
        {
            "timings": {"rerank": 20.0, "total": 21.0},
            "gold_hit_at_5": {"hit_count": 0, "total": 1},
        },
        {
            "timings": {"rerank": 30.0, "total": 31.0},
            "gold_hit_at_5": {"hit_count": 1, "total": 1},
        },
    ]
    summary = module.summarize_questions(rows, ("rerank", "total"))
    assert summary["total_questions"] == 3
    assert summary["mean_timings"] == {"rerank": 20.0, "total": 21.0}
    assert summary["mean_total_s"] == 21.0
    assert summary["gold_hit_at_5"] == {
        "hits": 3,
        "total": 4,
        "questions_any_hit": 2,
        "questions_all_hit": 2,
    }


def test_observed_reranker_records_input_stats_without_changing_scores():
    module = _load_script("benchmark_local_retrieval")

    class _Inner(BaseReranker):
        def score(self, query, texts):
            del query, texts
            return [0.25, 0.75]

    observed = module._ObservedReranker(_Inner())
    assert observed.score("问", ["短", "x" * 600]) == [0.25, 0.75]
    assert observed.last_call == {
        "text_count": 2,
        "max_chars": 600,
        "min_chars": 1,
        "mean_chars": 300.5,
        "over_512_chars": 1,
    }


def test_config_files_do_not_expose_secrets_or_modify_models(monkeypatch, tmp_path):
    for name in ("LLM_MODEL_NAME", "LLM_BASE_URL", "LLM_THINKING"):
        monkeypatch.delenv(name, raising=False)
    settings = load_config(env_path=tmp_path / "missing.env")
    dumped = json.dumps(settings.redacted(), ensure_ascii=False)
    assert "sk-" not in dumped
    assert "Authorization" not in dumped
    assert settings.llm.model_name == "glm-5.3-flash"
    assert settings.llm.base_url == "https://open.bigmodel.cn/api/paas/v4"
    assert settings.llm.temperature == 0.0
    assert settings.llm.thinking is None


def test_reasoning_effort_default_and_override(monkeypatch, tmp_path):
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    assert load_config(env_path=tmp_path / "absent").llm.reasoning_effort == "low"
    assert LLMConfig().reasoning_effort is None
    monkeypatch.setenv("LLM_REASONING_EFFORT", "high")
    assert load_config(env_path=tmp_path / "absent").llm.reasoning_effort == "high"
    monkeypatch.setenv("LLM_REASONING_EFFORT", "invalid")
    with pytest.raises(ConfigError, match="reasoning_effort"):
        load_config(env_path=tmp_path / "absent")
    with pytest.raises(ConfigError, match="reasoning_effort"):
        LLMConfig(reasoning_effort="invalid")


def test_thinking_env_overrides_yaml(monkeypatch, tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("llm: {thinking: enabled}", encoding="utf-8")
    monkeypatch.delenv("LLM_THINKING", raising=False)
    assert load_config(config, tmp_path / "absent").llm.thinking == "enabled"
    monkeypatch.setenv("LLM_THINKING", "disabled")
    assert load_config(config, tmp_path / "absent").llm.thinking == "disabled"
    monkeypatch.setenv("LLM_THINKING", "invalid")
    with pytest.raises(ConfigError, match="thinking"):
        load_config(config, tmp_path / "absent")
    with pytest.raises(ConfigError, match="thinking"):
        LLMConfig(thinking="invalid")
