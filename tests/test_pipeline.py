"""正式语料问答链、引用校验和指标函数。"""

import json

from src.config.settings import get_llm_config, get_neo4j_config, load_config
from src.evaluation.answer_evaluator import score_answer
from src.evaluation.retrieval_metrics import mrr, precision_at_k, recall_at_k
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import validate_citations
from src.generation.llm_client import BaseLLM, OpenAICompatibleLLM
from src.pipeline.qa_pipeline import QAPipeline, build_runtime
from src.schemas.answer import AnswerStatus
from src.schemas.retrieval import RetrievalResult


def _hash_settings():
    settings = load_config()
    settings.neo4j.uri = "mock://reviewed-corpus"
    settings.neo4j.user = None
    settings.neo4j.password = None
    settings.embedding.provider = "hash"
    settings.retrieval.rerank.enabled = False
    return settings


class EvidenceEchoLLM(BaseLLM):
    """确定性替身：只复述提示词里的证据，不调用在线模型。"""

    name = "test-echo"

    def generate(self, messages, **kwargs):
        del kwargs
        user = next((item["content"] for item in reversed(messages) if item.get("role") == "user"), "")
        count_match = __import__("re").search(r"EVIDENCE_COUNT:\s*(\d+)", user)
        count = int(count_match.group(1)) if count_match else 0
        ids = __import__("re").findall(r"^\[(.+?)\] paper=", user, flags=__import__("re").MULTILINE)
        if count == 0 or not ids:
            return json.dumps(
                {"answer": "根据当前检索证据，无法确定。", "evidence_ids": [], "status": "insufficient_evidence"},
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "answer": "根据检索证据：" + " ".join(ids[:3]),
                "evidence_ids": ids[:3],
                "status": "answered",
            },
            ensure_ascii=False,
        )


def test_config_redacts_secrets(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret")
    monkeypatch.setenv("NEO4J_PASSWORD", "neo-secret")
    monkeypatch.setenv("NEO4J_USER", "neo-user")
    settings = load_config()
    dumped = json.dumps(settings.redacted(), ensure_ascii=False)
    assert "sk-test-secret" not in dumped
    assert "neo-secret" not in dumped
    llm = get_llm_config()
    assert llm["api_key_configured"] is True
    assert "api_key" not in llm
    neo4j = get_neo4j_config()
    assert neo4j["password_configured"] is True
    assert "password" not in neo4j


def test_formal_runtime_answers_from_reviewed_corpus():
    pipeline = build_runtime(settings=_hash_settings(), llm=EvidenceEchoLLM())
    answer = pipeline.answer_question("DPR 在 Natural Questions 上如何评测？", mode="hybrid", top_k=5)
    assert answer.status in {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT}
    evidence_ids = {item["result_id"] for item in answer.retrieval_results}
    assert set(answer.evidence_ids) <= evidence_ids
    assert all(citation["paper_id"].startswith("P0") for citation in answer.citations)
    assert "Mock" not in json.dumps(answer.citations, ensure_ascii=False)


def test_online_llm_is_not_called_without_credentials():
    try:
        OpenAICompatibleLLM(api_key=None, base_url=None, model_name=None).generate([])
    except Exception as exc:  # noqa: BLE001
        assert "未配置" in str(exc) or "Mock" in str(exc)
    else:
        raise AssertionError("未配置时不应调用在线模型")


def test_invented_citation_is_dropped():
    class FakeLLM(BaseLLM):
        def generate(self, messages, **kwargs):
            del messages, kwargs
            return json.dumps(
                {
                    "answer": "根据文献 P999 第 99 页，结论已经确定。",
                    "evidence_ids": ["not-retrieved"],
                    "status": "answered",
                },
                ensure_ascii=False,
            )

    runtime = build_runtime(settings=_hash_settings())
    pipeline = QAPipeline(
        settings=runtime.settings,
        vector_searcher=runtime.vector_searcher,
        bm25_searcher=runtime.bm25_searcher,
        entity_matcher=runtime.entity_matcher,
        graph_client=runtime.graph_client,
        llm=FakeLLM(),
        notice=runtime.notice,
    )
    answer = pipeline.answer_question("DPR 用了什么数据集？", mode="vector", top_k=3)
    assert answer.status == AnswerStatus.INSUFFICIENT
    assert answer.citations == []
    assert "P999" not in answer.answer


def test_partial_fake_ids_keep_only_grounded_pages():
    evidence = [
        RetrievalResult(
            result_id="vector:P001:c1",
            source_type="vector",
            content="DPR 在 Natural Questions 上评测。",
            score=0.5,
            paper_id="P001",
            chunk_id="P001:c1",
            evidence="DPR 在 Natural Questions 上评测。",
            metadata={"page": 3, "section": "实验"},
        )
    ]
    draft = parse_answer(
        json.dumps(
            {
                "answer": "见 [vector:P001:c1]。",
                "evidence_ids": ["vector:P001:c1", "forged"],
                "status": "answered",
            }
        ),
        question="问",
        mode="vector",
    )
    checked = validate_citations(draft, evidence)
    grounded = checked.details["answer"]
    assert grounded["status"] == "answered"
    assert grounded["citations"][0]["page"] == 3
    assert grounded["evidence_ids"] == ["vector:P001:c1"]
    assert any("forged" in warning for warning in checked.warnings)


def test_metrics_are_pure_functions():
    assert recall_at_k(["a", "b", "c"], ["b", "c"], 2) == 0.5
    assert precision_at_k(["a", "b", "c"], ["b", "c"], 2) == 0.5
    assert mrr(["a", "b"], ["b"]) == 0.5


def test_answer_score_on_reviewed_result():
    answer = build_runtime(settings=_hash_settings(), llm=EvidenceEchoLLM()).answer_question(
        "DPR 在 Natural Questions 上如何评测？", mode="hybrid", top_k=4
    )
    gold_ids = answer.evidence_ids
    scored = score_answer(
        answer,
        {"relevant_evidence_ids": gold_ids, "required_evidence_ids": gold_ids[:1], "expect_insufficient": False},
    )
    assert scored["status_ok"] is True
    assert scored["citation_precision"] == 1
