"""句子边界切分（G2 / FIX-14）。"""

from __future__ import annotations

import pytest

from src.chunking.splitter import split_sentences
from src.corpus.loader import load_corpus
from src.paths import PAPERS_META_DIR


def test_basic_english():
    text = "First sentence. Second sentence! Third one?"
    parts = split_sentences(text)
    assert len(parts) == 3
    assert "".join(parts) == text


def test_abbrev_guard():
    text = "Lee et al. 2019 proposed DPR. It works well."
    parts = split_sentences(text)
    assert len(parts) == 2
    assert parts[0].startswith("Lee et al. 2019")


def test_initial_guard():
    text = "K. Lee and J. Smith wrote it. Then others followed."
    assert len(split_sentences(text)) == 2


def test_decimal_and_version():
    text = "Accuracy rose to 78.4 percent. The model is v1.2 now."
    parts = split_sentences(text)
    assert len(parts) == 2
    assert "78.4" in parts[0]


def test_url_not_split():
    text = "See https://arxiv.org/abs/2004.04906 for details. Done."
    parts = split_sentences(text)
    assert len(parts) == 2
    assert "https://arxiv.org/abs/2004.04906" in parts[0]


def test_cjk_endings():
    text = "本文提出新方法。实验表明有效！是否可行？仍待观察；暂不下结论。"
    parts = split_sentences(text)
    assert len(parts) == 5
    assert "".join(parts) == text


def test_latex_preserved():
    text = "We compute $\\alpha. \\beta$ here. Then stop."
    parts = split_sentences(text)
    assert len(parts) == 2
    assert "$\\alpha. \\beta$" in parts[0]


def test_balanced_paren_not_split():
    text = "(Ferrucci (2012); Moldovan et al. (2003), inter alia) shows this. Next."
    parts = split_sentences(text)
    assert len(parts) == 2
    assert parts[0].startswith("(Ferrucci (2012)")


def test_quoted_sentence_keeps_quote():
    text = 'He said "it works." Then he left.'
    parts = split_sentences(text)
    assert len(parts) == 2
    assert parts[0].endswith('"') or parts[0].endswith(".")


def test_sentence_reconstruct_on_corpus():
    """逐篇校验切分可无损还原（这是 FIX-6 重建测试的前置条件）。"""

    papers = load_corpus(PAPERS_META_DIR)
    checked = 0
    for paper in papers[:5]:
        from src.chunking.parser import parse_document

        for block in parse_document(paper):
            if block["block_type"] != "paragraph":
                continue
            text = block["content"]
            assert "".join(split_sentences(text)) == text
            checked += 1
    assert checked > 100


def test_empty_input():
    assert split_sentences("") == []


def test_numbered_label_not_split():
    """``1.`` 这类编号不能切成独立片段；宁可少切。"""

    text = "1. Introduction 2. Method 3. Results"
    parts = split_sentences(text)
    assert parts == [text]


def test_float_at_sentence_end_splits():
    text = "Accuracy reached 78.4. Then it improved."
    assert len(split_sentences(text)) == 2
