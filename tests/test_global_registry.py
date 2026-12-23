import json
from copy import deepcopy

import pytest

from src.extraction.global_registry import (build_global_index, candidates, canonical,
                                             count_shared, validate_global_index)
from src.paths import GRAPH_DIR


def registry():
    draft = json.loads((GRAPH_DIR / "aliases/global_registry.json").read_text(encoding="utf8"))
    return {**draft, "approved": True}


@pytest.mark.parametrize("name,parent,variant", [
    ("Complex WebQuestions 1.1", "complexwebquestions", "1.1"),
    ("English Wikipedia Dump (2018-12-20)", "englishwikipedia", "dump 2018-12-20"),
    ("STARK-MAG", "stark", "MAG"), ("FEVER-3-way", "fever", "3-way"),
    ("Natural Questions Open", "naturalquestions", "Open"),
    ("WebQSP", "webquestions", "WebQSP"), ("TriviaQA-unfiltered", "triviaqa", "unfiltered"),
    ("Dataset$^{11}$", "dataset", ""),
])
def test_variant(name, parent, variant):
    key, _, value = canonical("Dataset", name, registry())
    assert (key, value) == (parent, variant)


def corpus():
    return [dict(paper_id=f"P00{i}", paper_title=f"Study {i}", entities=[
        dict(entity_id=f"P00{i}_PAPER", entity_type="Paper", canonical_name=f"Study {i}"),
        dict(entity_id=f"P00{i}_D001", entity_type="Dataset", canonical_name=name)
    ]) for i, name in enumerate(["Natural Questions", "Natural Questions Open"], 1)]


def test_approval_gate_and_corpus_link():
    docs = corpus()
    docs[1]["entities"].append(dict(entity_id="P002_CITED001", entity_type="Paper", external=True,
                                    canonical_name="Alternative title", cited_corpus_paper_id="P001"))
    assert len(list(candidates(docs))) == 1
    draft = dict(registry(), approved=False)
    assert count_shared(build_global_index(docs, draft))["Dataset"]["shared"] == 0
    index = build_global_index(docs, registry())
    validate_global_index(index, docs)
    assert count_shared(index)["Dataset"] == {"total": 1, "shared": 1}
    assert docs[1]["entities"][-1]["global_id"] == "G_PAPER_P001"
    assert docs[1]["entities"][1]["variant"] == "Open"
    assert docs[0]["entities"][1]["variant"] == "Open"


@pytest.mark.parametrize("kind,a,b", [
    ("Dataset", "ComplexWebQuestions", "WebQuestions"), ("Metric", "Recall@5", "Recall@50"),
    ("Metric", "Accuracy", "Citation Accuracy"), ("Method", "Adam", "AdamW"),
])
def test_similar_not_merged(kind, a, b):
    assert canonical(kind, a, registry())[0] != canonical(kind, b, registry())[0]


@pytest.mark.parametrize("case", ["name", "missing", "type", "duplicate"])
def test_r15(case):
    docs = corpus()
    index = deepcopy(build_global_index(docs, registry()))
    if case == "name":
        index[-1]["canonical_name"] = index[-2]["canonical_name"]
    elif case == "missing":
        index[0]["members"].append("unknown")
    elif case == "type":
        index[0]["entity_type"] = "Author"
    else:
        index[-1]["members"].extend(index[-2]["members"])
    with pytest.raises(ValueError, match="R15"):
        validate_global_index(index, docs)


def test_alias_and_upgrade():
    cfg = registry()
    for name in ["GPT-3.5-turbo-1106", "bge-reranker-large"]:
        assert not canonical("Method", name, cfg)[2]
    assert canonical("Method", "GPT-4 Turbo", cfg) == ("gpt4", "GPT-4", "Turbo")
    assert canonical("Method", "Llama 3.1", cfg) == ("llama3", "Llama 3", "3.1")
    assert canonical("Metric", "Minutes per Epoch", cfg)[1:] == ("Training Time per Epoch", "")


@pytest.mark.parametrize("pair", registry()["keep_separate"])
def test_r15_blocklist(pair):
    docs = corpus()
    for doc, key in zip(docs, pair):
        doc["entities"][1]["canonical_name"] = key
    cfg = registry()
    cfg["aliases"]["Dataset"] = {pair[1]: pair[0]}
    cfg["variants"]["Dataset"] = {}
    with pytest.raises(ValueError, match="禁止归并"):
        validate_global_index(build_global_index(docs, cfg), docs, cfg)
