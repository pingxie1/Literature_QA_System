"""三组共享同一候选语料和 BM25 文本通道。只有显式 --with-answers 才发起问答。"""
import json
import re
from pathlib import Path

from _bootstrap import ROOT
from evaluate_retrieval_modes import wilson_interval
from src.chunking.store import load_artifacts
from src.config.settings import load_config
from src.fusion.rank_fusion import rrf_fusion
from src.knowledge_graph.status import KGCapability, kg_capability
from src.pipeline.qa_pipeline import _bootstrap_graph
from src.retrieval.bm25_search import BM25Searcher
from src.retrieval.entity_matcher import EntityMatcher
from src.retrieval.entity_strategy import relation_entities, resolve_entities
from src.retrieval.graph_search import graph_search
from src.retrieval.index_text import filter_indexable, render_index_text
from src.retrieval.query_expand import expand_query_for_retrieval

VERSION = "v3_s30_pages_p020"


def includes(text, term):
    def key(value):
        return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", value.casefold())
    if len(term) <= 3 and term.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text, re.I) is not None
    return key(term) in key(text)


def coverage(item, rows):
    groups = item["required"][:1] if item["category"] == "role" else item["required"]
    matched = set()
    for pid in item["papers"]:
        eligible = [r for r in rows if r.paper_id == pid and
                    (not r.metadata.get("relation_type") or r.metadata["relation_type"] == item["relation"])]
        text = "\n".join(r.content for r in eligible)
        if all(any(includes(text, term) for term in terms)
               for terms in (groups[:1] if item["category"] == "cross" else groups)):
            matched.add(pid)
    return sorted(matched)


def answer(item, rows, llm):
    from src.generation.answer_parser import parse_answer
    from src.generation.citation_validator import validate_citations
    from src.generation.prompt_builder import build_prompt

    messages = build_prompt(item["question"], rows, structured_graph_evidence=True)
    draft = parse_answer(llm.generate(messages), question=item["question"], mode="hybrid_kg")
    checked = validate_citations(draft, rows)
    text = checked.details["answer"]["answer"]
    terms = list(item["required"])
    if item["category"] == "cross":
        terms.extend([[p] for p in item["papers"]])
    correct = checked.ok and all(any(includes(text, x) for x in group) for group in terms)
    return {"answer": text, "correct": bool(correct)}


def run(args):
    items = json.loads((ROOT / "eval/kg_relation_probe_v1.json").read_text(encoding="utf8"))["items"]
    limit = args.top_k
    if limit <= 0:
        raise ValueError("top_k 必须为正")
    config = load_config()
    llm = None
    if args.with_answers:
        from src.generation.llm_client import OpenAICompatibleLLM
        if not config.llm.api_key:
            raise ValueError("缺少 LLM_API_KEY")
        llm = OpenAICompatibleLLM(api_key=config.llm.api_key, base_url=config.llm.base_url,
                                  model_name=config.llm.model_name, temperature=0)
    chunks = filter_indexable(load_artifacts(VERSION)[0])
    bm25 = BM25Searcher(chunks, texts=[render_index_text(c) for c in chunks])
    report = dict(chunks_version=VERSION, top_k=limit, with_answers=bool(llm), summary={}, results={})
    for version in ("none", "v1", "v2"):
        results, client = [], None
        try:
            if version != "none":
                settings = config.model_copy(deep=True)
                settings.neo4j.dataset_id = "curated_" + version
                settings.neo4j.curated_dir = "data/graph/curated/" + version
                entities, _, client = _bootstrap_graph(chunks, settings)
                if client.is_mock or kg_capability(client) != KGCapability.READY:
                    raise RuntimeError(f"{version} 真实图谱未通过验收")
                matcher = EntityMatcher(entities)
            for item in items:
                q = item["question"]
                scope = re.search(r"P\d{3}", q)
                pid = scope.group() if scope else None
                texts = bm25.search(expand_query_for_retrieval(q), limit, paper_id=pid)
                graph = []
                if client:
                    resolved = (relation_entities(q, matcher, pid) if version == "v2" else
                                resolve_entities(q, matcher=matcher, strategy="S1", paper_id=pid))
                    if resolved:
                        graph = graph_search(resolved.entities, q, client, top_k=limit, max_hops=1)
                rows = rrf_fusion([texts, graph], k=config.retrieval.rrf_k)[:limit]
                matched = coverage(item, rows)
                record = dict(id=item["id"], hit=bool(matched), matched=matched,
                              complete=len(matched) == len(item["papers"]),
                              ids=[r.result_id for r in rows], graph_count=len(graph))
                if llm:
                    record.update(answer(item, rows, llm))
                results.append(record)
            n = len(results)
            hits = sum(r["hit"] for r in results)
            report["results"][version] = results
            report["summary"][version] = dict(
                questions=n, hits=hits, hit_at_k=hits/n, wilson95=wilson_interval(hits, n),
                complete=sum(r["complete"] for r in results),
                answer_accuracy=sum(r["correct"] for r in results)/n if llm else None)
            print(version, report["summary"][version], flush=True)
        finally:
            if client:
                client.close()
    output = Path(args.output_dir) if args.output_dir else ROOT / "storage/logs"
    output.mkdir(exist_ok=True, parents=True)
    target = output / ("kg_relation_answers.json" if llm else "kg_relation_retrieval.json")
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return 0
