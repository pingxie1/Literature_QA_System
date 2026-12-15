"""检索查询侧的中英术语扩展。

只改发给向量 / BM25 / 重排的查询串，不改用户原题，也不改送给 LLM 的 prompt。
词表是领域通用对照（RAG / 开放域问答文献里常见的中文问法 → 英文正文用词），
不是某一篇论文的答案硬编码。
"""

from __future__ import annotations

# (中文触发词, 追加的英文检索词)。触发词命中后，尚未出现在原问句里的英文词才会追加。
_TERM_PAIRS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("检索器", ("retriever", "DPR")),
    ("生成器", ("generator", "BART")),
    ("评价指标", ("Exact Match", "EM", "label accuracy")),
    ("评价", ("Exact Match", "label accuracy", "metric")),
    ("开放域", ("open-domain", "open domain")),
    ("事实核查", ("FEVER", "fact verification")),
    ("准确率", ("accuracy",)),
    ("重排序", ("reranker", "reranking")),
    ("抽取", ("extractive", "extract")),
    ("数据集", ("dataset",)),
)


def expand_query_for_retrieval(question: str) -> str:
    """若问句含中文触发词，在末尾追加对应英文词；无命中则原样返回。"""

    text = (question or "").strip()
    if not text:
        return question
    folded = text.casefold()
    extras: list[str] = []
    seen: set[str] = set()
    for trigger, terms in _TERM_PAIRS:
        if trigger not in text:
            continue
        for term in terms:
            key = term.casefold()
            if key in folded or key in seen:
                continue
            seen.add(key)
            extras.append(term)
    if not extras:
        return question
    return f"{text} {' '.join(extras)}"
