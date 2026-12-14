"""向量索引脚本：用确定性哈希向量为正式复核语料建立内存索引。

**唯一数据源**：``data/chunks/{ACTIVE}/chunks.jsonl``。脚本不再现场重算切块，
否则改一个参数就会出现「磁盘产物 / 索引 / 运行时」三套不一致且无人发现。

注：本地语义 Embedding 模型未配置，这里使用哈希向量做可运行索引，
    不能作为语义检索效果的正式指标。
"""

from __future__ import annotations

import argparse
import hashlib
import sys

from _bootstrap import ROOT  # noqa: F401
from src.chunking.parser import resolve_source
from src.chunking.store import active_version, check_artifacts, load_artifacts
from src.config.settings import load_config
from src.corpus.loader import load_corpus
from src.embedding.hash_model import DeterministicHashEmbedding
from src.embedding.vector_store import InMemoryVectorStore
from src.exceptions import CorpusNotReadyError
from src.paths import PAPERS_META_DIR, VECTOR_DB_DIR
from src.retrieval.index_text import filter_indexable, render_index_text


def _corpus_fingerprint(papers: list) -> str:
    per_paper = {}
    for paper in sorted(papers, key=lambda item: item.paper_id):
        path = resolve_source(paper.source_file)
        per_paper[paper.paper_id] = hashlib.sha1(path.read_bytes()).hexdigest()[:12]
    return hashlib.sha1(
        "\n".join(f"{key}:{value}" for key, value in per_paper.items()).encode("utf-8")
    ).hexdigest()[:16]


def main() -> int:
    parser = argparse.ArgumentParser(description="构建向量索引（正式复核语料）")
    parser.add_argument(
        "--directory",
        default="",
        help=f"文献元数据目录。默认 {PAPERS_META_DIR.relative_to(ROOT)}。",
    )
    parser.add_argument("--version", default="", help="切块版本，默认取 data/chunks/ACTIVE。")
    args = parser.parse_args()

    try:
        version = args.version or active_version()
        chunks, _parents, report = load_artifacts(version)
    except CorpusNotReadyError as exc:
        print(exc)
        return 2

    # 一致性校验：产物必须是「当前参数 + 当前语料」生成的
    source = args.directory or str(PAPERS_META_DIR)
    papers = load_corpus(source)
    problem = check_artifacts(
        report,
        load_config().chunking.model_dump(),
        _corpus_fingerprint(papers),
    )
    if problem:
        print(f"{problem}（{version}），拒绝建索引。请先重跑 scripts/build_chunks.py。")
        return 3

    indexed = filter_indexable(chunks)
    skipped = len(chunks) - len(indexed)
    embedder = DeterministicHashEmbedding()
    VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)
    store = InMemoryVectorStore(VECTOR_DB_DIR / "vector_index.json")
    # 先按论文清退旧条目：切块规则一变，老的 chunk_id 可能已经不存在，
    # add_documents 只覆盖不删除，会留下幽灵条目污染检索。
    for paper_id in sorted({chunk.paper_id for chunk in chunks}):
        store.delete_by_paper_id(paper_id)
    vectors = embedder.encode([render_index_text(chunk) for chunk in indexed])
    created = store.add_documents(indexed, vectors)
    print(
        f"切块版本 {version}：{len(chunks)} 块中 {len(indexed)} 块进索引，"
        f"跳过 {skipped}（标题 / 引用条目 / 公式 / 过短残渣）。"
    )
    print(f"正式索引写入 {created} 条到 {(VECTOR_DB_DIR / 'vector_index.json').relative_to(ROOT)}。")
    print("索引文本 = 标题 > 章节（表格加题注）+ 原文；存储 content 仍为原文。")
    print("向量类型：确定性哈希（非语义向量，不作为检索效果结论）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
