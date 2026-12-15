"""S26: 检查 rerank 截断是否吃掉 c0055 末尾 label accuracy。"""

from __future__ import annotations

import json
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.fusion.deduplicator import deduplicate_results
from src.fusion.rank_fusion import rrf_fusion
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.retrieval.bm25_search import bm25_search
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.reranker import render_rerank_text
from src.retrieval.vector_search import vector_search

OUT = ROOT / "data" / "evaluation" / "s26_q4_truncation_check.json"


def main() -> None:
    gold = json.loads((ROOT / "data/evaluation/s24_gold.json").read_text(encoding="utf-8"))
    q4 = next(p for p in gold["probes"] if p["probe_id"] == "Q4")
    question = q4["question"]
    expanded = expand_query_for_retrieval(question)
    paper_id = gold["paper_id"]

    settings = load_config()
    settings.retrieval.rerank.enabled = True
    runtime = build_runtime(settings, llm=MockLLM())
    assert runtime.reranker is not None
    runtime.reranker.load_model()
    model = runtime.reranker._model
    tok = getattr(model, "tokenizer", None) or getattr(model, "tokenizer_", None)
    # FlagReranker may store tokenizer differently
    for attr in ("tokenizer", "tokenizer_", "model"):
        obj = getattr(model, attr, None)
        print("attr", attr, type(obj))
    # dig
    inner = getattr(model, "model", model)
    tokenizer = getattr(model, "tokenizer", None)
    if tokenizer is None:
        tokenizer = getattr(inner, "tokenizer", None)
    print("tokenizer", type(tokenizer))

    # Build pool and find c0055 / c0045
    vector_hits = vector_search(expanded, 200, searcher=runtime.vector_searcher, paper_id=paper_id)
    bm25_hits = bm25_search(expanded, 200, searcher=runtime.bm25_searcher, paper_id=paper_id)
    fused = rrf_fusion([vector_hits[:30], bm25_hits[:30]], k=runtime.settings.retrieval.rrf_k)
    fused = [x for x in fused if x.paper_id == paper_id]
    pool = deduplicate_results(fused)

    targets = {}
    for item in pool:
        sid = (item.chunk_id or "").split(":")[-1]
        if sid in {"c0045", "c0055", "c0093"}:
            text = render_rerank_text(item)
            targets[sid] = {"text": text, "len_chars": len(text), "has_label_accuracy": "label accuracy" in text.lower(), "has_EM": "Exact Match" in text or "(EM)" in text}

    max_length = runtime.reranker.max_length
    rows = []
    for qname, query in [("zh", question), ("exp", expanded)]:
        for sid, info in targets.items():
            text = info["text"]
            pair = [query, text]
            # tokenize like FlagEmbedding roughly: encode query and passage
            if tokenizer is None:
                enc = None
                q_ids = p_ids = None
                total = None
                truncated_text_tail = None
            else:
                # Separate encode then see truncation of passage
                q_enc = tokenizer(query, add_special_tokens=False, truncation=False)
                p_enc = tokenizer(text, add_special_tokens=False, truncation=False)
                q_ids = q_enc["input_ids"]
                p_ids = p_enc["input_ids"]
                # FlagReranker typically uses [CLS] q [SEP] p [SEP] with truncation
                # Approximate remaining for passage: max_length - len(q) - 3
                budget = max_length - len(q_ids) - 3
                kept = p_ids[: max(0, budget)]
                truncated = tokenizer.decode(kept)
                total = 1 + len(q_ids) + 1 + len(p_ids) + 1
                truncated_text_tail = truncated[-120:]
                full_tail = text[-120:]
            score_full = runtime.reranker.score(query, [text])[0]
            # Also score only the last sentence emphasizing label accuracy
            last_sentence = text
            if "label accuracy" in text.lower():
                # isolate last 200 chars
                tail = text[-200:]
                score_tail = runtime.reranker.score(query, [tail])[0]
            else:
                tail = None
                score_tail = None
            row = {
                "qname": qname,
                "query": query,
                "query_chars": len(query),
                "sid": sid,
                "max_length": max_length,
                "doc_chars": len(text),
                "query_tokens": len(q_ids) if q_ids is not None else None,
                "doc_tokens": len(p_ids) if p_ids is not None else None,
                "approx_total_tokens": total,
                "passage_budget": (max_length - len(q_ids) - 3) if q_ids is not None else None,
                "truncated_keeps_label_accuracy": (
                    "label accuracy" in (truncated_text_tail or "").lower()
                    or "label accuracy" in (truncated or "").lower()
                )
                if tokenizer is not None and sid == "c0055"
                else None,
                "full_has_label_accuracy": info["has_label_accuracy"],
                "truncated_tail": truncated_text_tail,
                "full_tail": full_tail if tokenizer is not None else text[-120:],
                "score_full": score_full,
                "score_tail200": score_tail,
                "tail200": tail,
            }
            rows.append(row)
            print(
                qname,
                sid,
                "q_tok", row["query_tokens"],
                "d_tok", row["doc_tokens"],
                "budget", row["passage_budget"],
                "total", row["approx_total_tokens"],
                "keep_la", row["truncated_keeps_label_accuracy"],
                "score", round(score_full, 4),
                "tail_score", None if score_tail is None else round(score_tail, 4),
            )

    OUT.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
