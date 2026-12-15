"""S30：c0055（FEVER 指标定义句）切块变量筛选（不调用 LLM、不写产物）。

S29 已证明：只改重排输入/窗口/单句打分不能把 c0055 送进 top5。
本轮试的是切块变量（去重叠加前缀、把段尾定义句按句窗切成独立子块），
先在 Q4 上做重排分数筛选：若最高分仍低于基线 top5 第 5 名，就不进入全量重建评估。
"""

from __future__ import annotations

import json
import time

from _bootstrap import ROOT  # noqa: F401

from src.chunking.parser import parse_document
from src.chunking.splitter import split_sentences
from src.chunking.store import load_artifacts
from src.config.settings import load_config
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime
from src.corpus.loader import load_corpus
from src.paths import PAPERS_META_DIR
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.index_text import render_context_text

OUT = ROOT / "data/evaluation/s30_c0055_screen.json"


def _text(meta: dict, content: str) -> str:
    return render_context_text(meta, content, block_type="paragraph", caption=None)


def main() -> int:
    settings = load_config()
    runtime = build_runtime(settings, llm=MockLLM())
    assert runtime.reranker is not None
    gold = json.loads((ROOT / "data/evaluation/s24_gold.json").read_text(encoding="utf-8"))
    q4 = next(p for p in gold["probes"] if p["probe_id"] == "Q4")
    query = q4["question"]
    search_query = expand_query_for_retrieval(query)

    matched = runtime._retrieve(query, "hybrid", 30, paper_id="P002")
    top5 = [
        (m.child.chunk_id, round(float(m.child.metadata.get("rerank_score", 0.0)), 4))
        for m in matched[:5]
    ]
    threshold = float(matched[4].child.metadata.get("rerank_score", 0.0))
    matched_map = {m.child.chunk_id: m for m in matched}

    children, _parents, _ = load_artifacts()
    c55 = next(c for c in children if c.chunk_id == "P002:c0055")
    meta = c55.metadata
    overlap = int(meta.get("overlap_prefix_chars", 0))
    dedup = c55.content[overlap:]
    block = next(
        b
        for paper in load_corpus(PAPERS_META_DIR)
        if paper.paper_id == "P002"
        for b in parse_document(paper)
        if b.get("block_id") == meta.get("block_id")
    )
    sentences = split_sentences(block["content"])
    tail1 = sentences[-1]
    tail2 = "".join(sentences[-2:])
    tail3 = "".join(sentences[-3:])
    variants = {
        "V0_base_chunk": c55.content,
        "B1_dedup_overlap_prefix": dedup,
        "B2_tail_1_sentence": tail1,
        "B3_tail_2_sentences": tail2,
        "B4_tail_3_sentences": tail3,
    }
    texts = [_text(meta, v) for v in variants.values()]
    ts = time.monotonic()
    scores = runtime.reranker.score(search_query, texts)
    score_s = time.monotonic() - ts
    rows = {name: round(float(score), 4) for name, score in zip(variants, scores)}
    out = {
        "schema": 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "question": query,
        "search_query": search_query,
        "baseline_top5": top5,
        "baseline_top5_min_score": round(threshold, 4),
        "baseline_c0055_rank": next(
            (idx + 1 for idx, m in enumerate(matched) if m.child.chunk_id == "P002:c0055"),
            None,
        ),
        "baseline_c0055_top30_score": round(
            float(matched_map["P002:c0055"].child.metadata.get("rerank_score", 0.0)), 4
        )
        if "P002:c0055" in matched_map
        else None,
        "variants": {name: {"text_chars": len(v), "score": rows[name], "text": v} for name, v in variants.items()},
        "passes_top5_threshold": {name: rows[name] >= threshold for name in variants},
        "rerank_s": round(score_s, 2),
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("threshold", round(threshold, 4), "top5", top5)
    for name in variants:
        print(name, rows[name], "PASS" if rows[name] >= threshold else "below")
    print("WROTE", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
