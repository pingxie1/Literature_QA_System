"""检索指标。只对调用方给出的 ID 列表计算，不读取正式语料。"""

from __future__ import annotations


def recall_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float:
    """Recall@K。没有相关文档时返回 0。"""

    if k <= 0 or not relevant_ids:
        return 0.0
    relevant = set(relevant_ids)
    hit = len(relevant.intersection(retrieved_ids[:k]))
    return hit / len(relevant)


def precision_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float:
    """Precision@K。"""

    if k <= 0:
        return 0.0
    relevant = set(relevant_ids)
    top = retrieved_ids[:k]
    if not top:
        return 0.0
    return len(relevant.intersection(top)) / len(top)


def mrr(retrieved_ids: list[str], relevant_ids: list[str]) -> float:
    """第一个相关结果的倒数名次。没有命中时返回 0。"""

    relevant = set(relevant_ids)
    for index, item in enumerate(retrieved_ids, start=1):
        if item in relevant:
            return 1.0 / index
    return 0.0
