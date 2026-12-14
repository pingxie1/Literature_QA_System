"""评价接口只使用确定性函数，不依赖落盘的示例结果文件。"""

from src.evaluation.retrieval_metrics import mrr, precision_at_k, recall_at_k


def test_retrieval_metrics_are_pure_functions():
    retrieved = ["P001", "P002", "P003"]
    relevant = ["P002", "P003"]
    assert recall_at_k(retrieved, relevant, 2) == 0.5
    assert precision_at_k(retrieved, relevant, 2) == 0.5
    assert mrr(retrieved, relevant) == 0.5


def test_metrics_handle_empty_inputs():
    assert recall_at_k([], ["P001"], 5) == 0.0
    assert precision_at_k(["P001"], [], 5) == 0.0
    assert mrr(["P001"], []) == 0.0
