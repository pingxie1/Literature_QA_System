"""检索查询中英术语扩展。"""

from src.retrieval.query_expand import expand_query_for_retrieval


def test_expand_adds_retriever_generator_terms():
    q = "RAG 使用什么检索器和生成器？"
    out = expand_query_for_retrieval(q)
    assert out.startswith(q)
    assert "retriever" in out
    assert "DPR" in out
    assert "generator" in out
    assert "BART" in out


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
    assert "Exact Match" in out
    assert "label accuracy" in out
    # S25：为 FEVER 追加 3-way 会把 Q4 金标从 1/2 打回 0/2，回归时不应再出现。
    assert "3-way" not in out
