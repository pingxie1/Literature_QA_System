"""指标演示：用代码内构造的确定性样例计算，不产出正式实验结论。"""

from __future__ import annotations

import sys

from _bootstrap import ROOT  # noqa: F401
from src.evaluation.retrieval_metrics import mrr, precision_at_k, recall_at_k

# 确定性演示样例（不落盘，不来自任何论文）
SAMPLE = {
    "note": "演示样例：检索 P001/P002/P003，相关 P002/P003。不是正式实验数据。",
    "retrieved_ids": ["P001", "P002", "P003"],
    "relevant_ids": ["P002", "P003"],
}


def main() -> int:
    retrieved = SAMPLE["retrieved_ids"]
    relevant = SAMPLE["relevant_ids"]
    print(SAMPLE["note"])
    print("Recall@2", round(recall_at_k(retrieved, relevant, 2), 4))
    print("Precision@2", round(precision_at_k(retrieved, relevant, 2), 4))
    print("MRR", round(mrr(retrieved, relevant), 4))
    print("以上数字来自确定性演示样例，不是 Vector / BM25 / KG 的对比实验。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
