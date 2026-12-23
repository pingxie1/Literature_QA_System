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


@pytest.mark.parametrize("title,year", [
    ("RoBERTa: A robustly optimized BERT pretraining approach", "2019"),
    ("Llama 2: Open foundation and fine-tuned chat models", "2023"),
    ("GPT-4 technical report", "2024"),
    ("WebGPT: Browser-assisted question-answering with human feedback", "2021"),
    ("KnowGPT: Knowledge graph based prompting for large language models", "2024"),
    ("You only need one model for open-domain question answering", "2021a."),
])
def test_reference_year_preserves_evidence_and_unadorned_id(title, year):
    docs = corpus()
    raw = f"{title}, {year}"
    for doc, name in zip(docs, [raw, title]):
        doc["entities"].append(dict(entity_id=doc["paper_id"] + "_CITED001", entity_type="Paper",
                                    canonical_name=name, external=True, evidence=[{"evidence_text": name}]))
    before = deepcopy(docs)
    index = build_global_index(docs, registry())
    validate_global_index(index, docs, registry())
    group, = [g for g in index if g["global_id"].startswith("G_PAPER_EXT_")]
    assert group["canonical_name"] == title
    assert group["aliases"] == [raw]
    assert group["papers"] == ["P001", "P002"]
    expected = build_global_index(before[1:], registry())
    assert any(g["global_id"] == group["global_id"] for g in expected)
    assert docs[0]["entities"][-1]["canonical_name"] == raw
    assert docs[0]["entities"][-1]["evidence"] == before[0]["entities"][-1]["evidence"]
    assert build_global_index(docs, registry()) == index


def test_paper_alias_only_for_reviewed_r3_title():
    cfg = registry()
    wrong = "R3: Reinforced reader-ranker for open-domain question answering"
    right = wrong.replace("reader-ranker", "ranker-reader")
    assert canonical("Paper", wrong + ", 2018", cfg) == canonical("Paper", right, cfg)
    assert canonical("Paper", wrong, dict(cfg, approved=False))[1] == wrong
    assert canonical("Paper", "Another reader-ranker", cfg)[1] == "Another reader-ranker"


def test_explicit_corpus_id_then_exact_then_clean_title():
    docs = corpus()
    for i, name in enumerate(["Study 1, 2020", "Study 2, 2021"], 1):
        docs[1]["entities"].append(dict(entity_id=f"P002_CITED00{i}", entity_type="Paper",
                                        external=True, canonical_name=name))
    docs[1]["entities"][-1]["cited_corpus_paper_id"] = "P001"
    build_global_index(docs, registry())
    assert all(e["global_id"] == "G_PAPER_P001" and e["cited_corpus_paper_id"] == "P001"
               for e in docs[1]["entities"][-2:])
    docs = corpus()
    docs[1]["paper_title"] = docs[1]["entities"][0]["canonical_name"] = "Study 1, 2020"
    docs[0]["entities"].append(dict(entity_id="P001_CITED001", entity_type="Paper",
                                    external=True, canonical_name="Study 1, 2020"))
    build_global_index(docs, registry())
    assert docs[0]["entities"][-1]["global_id"] == "G_PAPER_P002"


@pytest.mark.parametrize("kind,name", [
    ("Paper", "SemEval 2020"), ("Paper", "Workshop (2022)"), ("Paper", "Forecast, 2024 edition"),
    ("Paper", "GPT-4"), ("Paper", "MS MARCO: A human generated machine reading comprehension dataset, 2018"),
    ("Method", "System, 2020"), ("Dataset", "Snapshot, 2019"),
])
def test_year_cleanup_boundaries(kind, name):
    assert canonical(kind, name, registry())[1] == name
