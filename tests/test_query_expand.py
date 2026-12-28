"""检索查询中英术语扩展。"""

from src.retrieval.query_expand import expand_query_for_retrieval


def test_expand_adds_retriever_generator_terms():
    q = "RAG 使用什么检索器和生成器？"
    out = expand_query_for_retrieval(q)
    assert out.startswith(q)
    assert "retriever" in out
    assert "DPR" not in out
    assert "generator" in out
    assert "BART" not in out


def test_expand_noop_without_triggers():
    q = "What retriever and generator does RAG use?"
    assert expand_query_for_retrieval(q) == q


def test_expand_skips_terms_already_present():
    q = "检索器 DPR 是什么？"
    out = expand_query_for_retrieval(q)
    assert out.count("DPR") == 1
    assert "retriever" in out


def test_expand_metrics_for_evaluation_question():
    q = "开放域问答和 FEVER 分别使用什么评价指标？"
    out = expand_query_for_retrieval(q)
    assert "evaluation metric" in out and "metrics" in out
    assert out.count("FEVER") == 1


def test_no_paper_specific_terms():
    for q in ("Self-RAG 使用什么生成器？", "G-Retriever 的评价指标是什么？", "事实核查的检索器"):
        out = expand_query_for_retrieval(q)
        assert all(t not in out for t in ("DPR", "BART", "Exact Match", "EM", "label accuracy", "FEVER"))
