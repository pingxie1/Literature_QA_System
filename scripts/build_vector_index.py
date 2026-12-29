"""向量索引脚本：按配置的 embedding 后端（正式为本地 BGE-M3）建立索引。

**唯一数据源**：``data/chunks/{ACTIVE}/chunks.jsonl``。脚本不再现场重算切块，
否则改一个参数就会出现「磁盘产物 / 索引 / 运行时」三套不一致且无人发现。

``embedding.provider=hash`` 只用于显式测试/离线对照；正式配置为 local，
缺模型路径或目录时直接失败，禁止悄悄退回哈希。
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.chunking.parser import resolve_source
from src.chunking.store import active_version, check_artifacts, load_artifacts, page_sources
from src.config.settings import load_config
from src.corpus.loader import load_corpus
from src.embedding.api_model import ApiEmbedding
from src.embedding.factory import build_embedder
from src.embedding.vector_store import (
    InMemoryVectorStore,
    build_index_manifest,
    embedding_manifest_identity,
    index_exists,
    snapshot_paths,
)
from src.exceptions import CorpusNotReadyError, DependencyError
from src.paths import PAPERS_META_DIR, VECTOR_DB_DIR, vector_index_path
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
    parser.add_argument("--reuse-vectors-from", help="只更新元数据时，复用指定版本的相同索引文本向量。")
    parser.add_argument(
        "--incremental-from",
        help="增量构建：复用指定版本中模型与索引文本完全一致的已有向量，仅对新增或变更块编码。",
    )
    parser.add_argument("--format", choices=["npz", "json"], default="npz")
    parser.add_argument("--convert-from", type=Path, help="把已有 JSON 索引转换为同目录的二进制副本，不编码")
    args = parser.parse_args()
    if args.convert_from:
        source = args.convert_from
        if (args.format != "npz" or args.incremental_from or args.reuse_vectors_from
                or source.suffix != ".json" or not source.is_file()):
            parser.error("--convert-from 需要现有 JSON 文件且只支持转换为 npz")
        store = InMemoryVectorStore(source, format="json")
        if not len(store):
            parser.error("没有可转换的向量")
        store.save(source, "npz")
        print(f"已转换 {len(store)} 条向量，保留原文件。输出 {snapshot_paths(source)[1:]}")
        return 0

    try:
        version = args.version or active_version()
        chunks, _parents, report = load_artifacts(version)
    except CorpusNotReadyError as exc:
        print(exc)
        return 2

    # 一致性校验：产物必须是「当前参数 + 当前语料」生成的
    source = args.directory or str(PAPERS_META_DIR)
    ids = {chunk.paper_id for chunk in chunks}
    papers = [p for p in load_corpus(source) if p.paper_id in ids]
    config = load_config()
    problem = check_artifacts(report, config.chunking.model_dump(), _corpus_fingerprint(papers))
    if "page_sources" in report and report["page_sources"] != page_sources(papers):
        problem = "页码映射已变化"
    if problem:
        print(f"{problem}（{version}），拒绝建索引。请先重跑 scripts/build_chunks.py。")
        return 3

    indexed = filter_indexable(chunks)
    skipped = len(chunks) - len(indexed)
    target = vector_index_path(version, config.embedding) or (VECTOR_DB_DIR / "vector_index.json")
    index_texts = [render_index_text(chunk) for chunk in indexed]
    manifest = build_index_manifest(config.embedding, indexed, index_texts)
    if args.reuse_vectors_from:
        source_path = vector_index_path(args.reuse_vectors_from, config.embedding)
        if not source_path or not index_exists(source_path) or target == source_path:
            parser.error("需指定另一版本的现有索引")
        store = InMemoryVectorStore()
        store.reuse_vectors(InMemoryVectorStore(source_path), indexed, manifest)
        store.save(target, args.format)
        print(f"已复用 {len(store)} 条向量，元数据已同步到 {target}")
        return 0
    reused_vectors: dict[str, list[float]] = {}
    if args.incremental_from:
        source_path = vector_index_path(args.incremental_from, config.embedding)
        if not source_path or not index_exists(source_path) or target == source_path:
            parser.error("需指定另一版本的现有索引")
        prev_store = InMemoryVectorStore(source_path)
        prev_emb = (prev_store.manifest or {}).get("embedding")
        if prev_emb != embedding_manifest_identity(config.embedding):
            print(f"旧索引模型配置与当前不一致，拒绝增量复用（{args.incremental_from}）。")
            return 3
        for chunk, text in zip(indexed, index_texts):
            entry = prev_store._items.get(chunk.chunk_id)
            if entry is not None:
                prev_chunk, prev_vec = entry
                if prev_chunk.content == chunk.content and render_index_text(prev_chunk) == text:
                    reused_vectors[chunk.chunk_id] = list(prev_vec)
    to_encode_pairs = [
        (chunk, text)
        for chunk, text in zip(indexed, index_texts)
        if chunk.chunk_id not in reused_vectors
    ]
    encoded_map: dict[str, list[float]] = {}
    if to_encode_pairs:
        try:
            embedder = build_embedder(
                config.embedding,
                project_root=ROOT,
                use_query_cache=False,
            )
        except DependencyError as exc:
            print(f"向量模型不可用：{exc}")
            return 2
        texts_to_encode = [text for _c, text in to_encode_pairs]
        if isinstance(embedder, ApiEmbedding):
            def _progress(done: int, total: int) -> None:
                if done == total or done % max(embedder.batch_size * 10, 320) == 0:
                    print(f"云端向量编码进度：{done}/{total}", flush=True)

            new_vecs = embedder.encode(texts_to_encode, on_batch=_progress)
        else:
            new_vecs = embedder.encode(texts_to_encode)
        for (chunk, _text), vec in zip(to_encode_pairs, new_vecs):
            encoded_map[chunk.chunk_id] = list(vec)
    vectors = [
        reused_vectors[chunk.chunk_id]
        if chunk.chunk_id in reused_vectors
        else encoded_map[chunk.chunk_id]
        for chunk in indexed
    ]
    target.parent.mkdir(parents=True, exist_ok=True)
    store = InMemoryVectorStore()
    store.manifest = manifest
    created = store.add_documents(indexed, vectors)
    store.save(target, args.format)
    if args.format == "npz":
        target = snapshot_paths(target)[1]
    if args.incremental_from:
        print(
            f"增量构建完成：复用 {len(reused_vectors)} 条，新编码 {len(to_encode_pairs)} 条。"
        )
    print(
        f"切块版本 {version}：{len(chunks)} 块中 {len(indexed)} 块进索引，"
        f"跳过 {skipped}（标题 / 引用条目 / 公式 / 过短残渣）。"
    )
    print(f"正式索引写入 {created} 条到 {target.relative_to(ROOT)}（切块版本 {version}）。")
    print("索引文本 = 章节（表格加题注）+ 原文，不含论文标题；存储 content 仍为原文。")
    if config.embedding.provider == "hash":
        print("向量类型：确定性哈希（显式配置 hash，非语义向量，不作为检索效果结论）。")
    elif config.embedding.provider == "api":
        print(f"向量类型：云端 API {config.embedding.model_name}（独立路径，不覆盖本地快照）。")
    else:
        print(f"向量类型：本地 BGE-M3 {config.embedding.model_path}。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
