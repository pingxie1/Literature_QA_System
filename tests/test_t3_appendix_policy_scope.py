"""T3 附录用途与下游检索/引用范围控制验收测试。"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from src.chunking.packer import pack_children, pack_parents
from src.chunking.parser import parse_document
from src.corpus.loader import load_corpus
from src.embedding.hash_model import DeterministicHashEmbedding
from src.embedding.vector_store import InMemoryVectorStore
from src.extraction.alias import load_review_table
from src.extraction.cites_channel import build_cites, query_example_citations
from src.paths import PAPERS_META_DIR, PROJECT_ROOT
from src.retrieval.bm25_search import BM25Searcher
from src.retrieval.index_text import filter_indexable
from src.retrieval.parent import expand_to_parents
from src.retrieval.vector_search import VectorSearcher
from src.schemas.chunk import BlockType, Chunk
from src.schemas.retrieval import RetrievalResult, SourceType

UPSTREAM_CLEANER = PROJECT_ROOT.parent / "语料清理与复核系统" / "04_清理程序"


def _load_upstream_modules():
    if str(UPSTREAM_CLEANER) not in sys.path:
        sys.path.insert(0, str(UPSTREAM_CLEANER))
    import flow
    import references_map
    import review_decisions

    return flow, references_map, review_decisions


def _build_p020_review_metadata(confirm_all: bool = True, leave_unresolved: set[str] | None = None):
    flow, references_map, review_decisions = _load_upstream_modules()
    md_path = PROJECT_ROOT / "data/raw/P020_clean.md"
    md_text = md_path.read_text(encoding="utf-8-sig")
    rules, default_rule = flow.appendix_rules_rich("P020")

    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(flow.SCHEMA)
    c.execute("INSERT INTO batches(id,phase,created) VALUES('BT3','gate2','2026-12-23T00:00:00')")
    c.execute(
        "INSERT INTO docs(pid,batch,stem,title,digest,fingerprints,state,summary,md,info,offset) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        ("P020", "BT3", "P020", "OpenScholar", "d", "{}", "已预审", "{}", md_text, "{}", 1),
    )
    review_decisions.sync_section_proposals(c, "P020", "BT3", md_text, rules, default_rule)
    decs, _, _ = review_decisions.list_decisions(c, "P020")
    skip = leave_unresolved or set()
    if confirm_all:
        for d in decs:
            if d["section_id"] in skip:
                continue
            prop = d["proposal"]
            review_decisions.apply_structured_decision(
                c,
                {
                    "pid": "P020",
                    "batch": "BT3",
                    "decision_id": d["decision_id"],
                    "expected_version": d["version"],
                    "op": "confirm",
                    "actor": "人工",
                    "reason": "T3 测试副本确认分节用途",
                    "content_action": "keep",
                    "final_value": {
                        "purpose": prop["purpose"],
                        "retrieval": prop["retrieval"],
                        "citation_scope": prop["citation_scope"],
                        "apply_to_children": False,
                    },
                },
            )
    rev_json = review_decisions.export_review_json(c, "P020", md_text)
    ref_json = references_map.build_references_map("P020", md_text)
    c.close()
    return {"references": ref_json, "review": rev_json}


def test_p020_e4_isolated_zero_leak_and_real_citations_preserved():
    papers = {p.paper_id: p for p in load_corpus(PAPERS_META_DIR)}
    p020 = papers["P020"]
    meta = _build_p020_review_metadata(confirm_all=True)

    blocks = parse_document(p020, review_metadata=meta)
    children = pack_children(blocks)
    parents = pack_parents(children)

    # 1. 验证 E.4 块：默认可检索示例块为 0，separate 视图可单独查出
    e4_children = [c for c in children if c.metadata.get("policy_section_id") == "E.4"]
    assert len(e4_children) > 200
    assert sum(1 for c in e4_children if c.metadata.get("indexable")) == 0
    assert all(c.metadata.get("retrieval_scope") == "separate" for c in e4_children)
    assert all(c.metadata.get("citation_scope") == "example" for c in e4_children)

    default_indexed = filter_indexable(children, scope="default")
    separate_indexed = filter_indexable(children, scope="separate")
    assert not any(c.metadata.get("policy_section_id") == "E.4" for c in default_indexed)
    assert any(c.metadata.get("policy_section_id") == "E.4" for c in separate_indexed)

    # 2. 同一用途内正文、表格、图注均继承一致策略
    e4_types = {c.block_type for c in e4_children}
    assert BlockType.PARAGRAPH in e4_types
    supp_children = [c for c in children if c.metadata.get("policy_section_id") in {"B", "B.1", "B.2", "C", "C.1", "C.2", "C.3", "D", "D.1", "D.2"}]
    assert any(c.block_type == BlockType.PARAGRAPH for c in supp_children)
    assert any(c.block_type == BlockType.TABLE for c in supp_children)
    assert all(
        c.metadata.get("retrieval_scope") == "default" and c.metadata.get("citation_scope") == "paper"
        for c in supp_children
    )

    # 3. 父块不跨策略边界，默认父块回填泄漏为 0
    parent_map = {p.chunk_id: p for p in parents}
    for p in parents:
        child_scopes = {
            c.metadata.get("retrieval_scope")
            for c in children
            if c.metadata.get("parent_id") == p.chunk_id
        }
        assert len(child_scopes) <= 1, f"父块跨越策略边界：{p.chunk_id} {child_scopes}"

    # 即使把全部子块（含 E.4）灌入 BM25 和向量库，默认范围检索和父块回填对 E.4 泄漏数均为 0
    sample_e4_query = e4_children[5].content[:120]
    bm25 = BM25Searcher(children)
    bm25_default = bm25.search(sample_e4_query, top_k=20, retrieval_scope="default")
    assert all(r.metadata.get("retrieval_scope") == "default" for r in bm25_default)
    assert not any(parent_map[r.metadata["parent_id"]].metadata.get("policy_section_id") == "E.4"
                   for r in bm25_default if r.metadata.get("parent_id") in parent_map)
    bm25_sep = bm25.search(sample_e4_query, top_k=5, retrieval_scope="separate")
    assert bm25_sep and all(r.metadata.get("retrieval_scope") == "separate" for r in bm25_sep)

    # 向量检索同样执行 retrieval_scope 过滤
    embedder = DeterministicHashEmbedding(dimension=64)
    subset = default_indexed[:15] + e4_children[:15]
    store = InMemoryVectorStore()
    store.add_documents(subset, embedder.encode([c.content for c in subset]))
    vsearcher = VectorSearcher(embedder, store)
    vhits_default = vsearcher.search(sample_e4_query, top_k=10, retrieval_scope="default")
    assert all(r.metadata.get("retrieval_scope") == "default" for r in vhits_default)
    vhits_sep = vsearcher.search(sample_e4_query, top_k=5, retrieval_scope="separate")
    assert vhits_sep and all(r.metadata.get("retrieval_scope") == "separate" for r in vhits_sep)

    # 若人工构造一条指向 E.4 父块的命中，默认父块回填也必须拒绝回填（泄漏为 0）
    e4_parent = next(p for p in parents if p.metadata.get("policy_section_id") == "E.4")
    fake_hit = RetrievalResult(
        result_id="test:1",
        source_type=SourceType.BM25,
        content="probe",
        score=1.0,
        paper_id="P020",
        chunk_id="P020:c9999",
        metadata={"parent_id": e4_parent.chunk_id},
    )
    expanded_default = expand_to_parents([fake_hit], parents, retrieval_scope="default")
    assert expanded_default[0].parent is None
    expanded_sep = expand_to_parents([fake_hit], parents, retrieval_scope="separate")
    assert expanded_sep[0].parent is not None

    # 4. 引用通道：85 次 E.4 示例数字事件进入论文匹配为 0，仅剩正文 3.2 (2次) 与 B.3.1 (2次) 共 4 次
    extraction = json.loads((PROJECT_ROOT / "data/extraction/P020_paper.json").read_text(encoding="utf-8"))
    table = load_review_table("P020", extraction["paper"])
    cites = build_cites("P020", children, corrections=table["citations"])
    assert cites.coverage["numeric_marks"] == 4
    example_events = query_example_citations(children)
    e4_num_events = [e for e in example_events if e["kind"] == "numeric" and e["section_id"] == "E.4"]
    assert len(e4_num_events) == 85

    # 5. 正例验证：正文引用（如 Karpukhin et al., 2020 -> P020_CITED025）与真实附录补充实验引用均须找回
    targets = {r["target_entity_id"] for r in cites.relations}
    # 确认正文引用 Karpukhin 2020 与附录 C/D 中的引用（例如 Loshchilov & Hutter 2019 仅在附录 C.1 出现）
    c_only_targets = [
        e["entity_id"] for e in cites.entities
        if "Decoupled weight decay" in e["canonical_name"] or "Dense passage retrieval" in e["canonical_name"]
    ]
    assert len(c_only_targets) == 2
    for tid in c_only_targets:
        assert tid in targets, f"正例引用未找回：{tid}"


def test_unresolved_policy_never_silently_passes_and_parent_override_conflict():
    flow, _, review_decisions = _load_upstream_modules()
    # 上级 B 显式覆盖子节为 default/paper，子节 B.3 的建议为 separate/none -> 冲突必须单独待核
    sections = [
        {
            "section_id": "B",
            "parent_section_id": None,
            "status": "confirmed",
            "proposal": {"purpose": "supplement", "retrieval": "default", "citation_scope": "paper"},
            "decision": {
                "purpose": "supplement",
                "retrieval": "default",
                "citation_scope": "paper",
                "apply_to_children": True,
            },
        },
        {
            "section_id": "B.1",
            "parent_section_id": "B",
            "status": "pending",
            "proposal": {"purpose": "supplement", "retrieval": "default", "citation_scope": "paper"},
            "decision": None,
        },
        {
            "section_id": "B.3",
            "parent_section_id": "B",
            "status": "pending",
            "proposal": {"purpose": "instruction", "retrieval": "separate", "citation_scope": "none"},
            "decision": None,
        },
    ]
    resolved = {s["section_id"]: s for s in review_decisions.resolve_effective_policies(sections)}
    assert resolved["B.1"]["policy_unresolved"] is False
    assert resolved["B.1"]["policy_source"] == "parent_decision:B"
    assert resolved["B.3"]["policy_unresolved"] is True
    assert "例外冲突" in resolved["B.3"]["unresolved_reason"]

    # 未解决策略在下游显式列出且禁止静默放行
    papers = {p.paper_id: p for p in load_corpus(PAPERS_META_DIR)}
    meta = _build_p020_review_metadata(confirm_all=True, leave_unresolved={"E.4"})
    blocks = parse_document(papers["P020"], review_metadata=meta)
    children = pack_children(blocks)
    e4_blocks = [c for c in children if c.metadata.get("policy_section_id") == "E.4"]
    assert all(c.metadata.get("policy_unresolved") is True for c in e4_blocks)
    assert all(c.metadata.get("indexable") is False for c in e4_blocks)
    cites = build_cites("P020", children, corrections={})
    assert cites.coverage["unresolved_policy_blocks"] == len(e4_blocks)
    assert len(e4_blocks) == 310
    assert cites.coverage["numeric_marks"] == 4
