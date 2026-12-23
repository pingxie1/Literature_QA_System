"""不访问外部服务，检查探针分组、路由和证据命中口径。"""
import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from src.retrieval.entity_strategy import relation_intent

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from kg_relation_probe import coverage, includes


def test_probe_questions():
    items = json.loads((ROOT / "eval/kg_relation_probe_v1.json").read_text(encoding="utf8"))["items"]
    assert len({item["id"] for item in items}) == len(items) == 36
    assert Counter(item["category"] for item in items) == {
        "method": 6, "metric": 6, "dataset": 6, "task": 5, "cross": 8, "role": 5}
    for item in items:
        assert relation_intent(item["question"])
        assert item["papers"] and item["required"]


def test_probe_keeps_papers_and_roles_separate():
    item = {"relation": "USES", "category": "role", "papers": ["P002"],
            "required": [["DPR"], ["采用"]]}
    row = SimpleNamespace(content="DPR", metadata={"relation_type": "PROPOSES"}, paper_id="P002")
    assert not coverage(item, [row])
    row.metadata["relation_type"] = "USES"
    assert coverage(item, [row]) == ["P002"]
    row.paper_id = "P001"
    assert not coverage(item, [row])
    assert not includes("system", "EM")
    assert includes("使用 NQ（开放域）", "NQ")
