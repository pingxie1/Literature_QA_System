# 模块调用关系

```text
用户
  |
  v
app.py（Streamlit，可选）或 answer_question()
  |
  v
QAPipeline
  |
  +------------------+------------------+
  |                  |                  |
  v                  v                  v
vector_search     bm25_search     match_entities
  |                  |                  |
  |                  |                  v
  |                  |            graph_search
  |                  |                  |
  +------------------+------------------+
                     |
                     v
               rrf_fusion
                     |
                     v
           deduplicate_results
                     |
                     v
              可选 rerank
                     |
                     v
       定义通道保底插槽（apply_definition_slots，
       hybrid/hybrid_kg 下绕开 rerank 并支持 curated_v3 DEFINED_AS 回指原子块）
                     |
                     v
               build_prompt
                     |
                     v
             MockLLM 或在线 LLM
                     |
                     v
               parse_answer
                     |
                     v
            validate_citations
                     |
                     v
                AnswerResult
```

`mode` 为 `vector`、`hybrid` 或 `hybrid_kg`。正式默认是 `hybrid_kg`，并启用定义与术语专用通道（`retrieval.definition_channel.enabled=true`）。页面还可显式选择策略 `A` / `B` / `S` / `S3`：`S` 与 `S3` 只在单篇范围、问题明确询问该文出向引用时补图；`S3` 在可用时至少保留 3 个图槽。图服务不可用时回退到文本检索与本地定义索引。

正式运行前的数据准备链：

```text
ingest_reviewed_corpus
    |
    v
load_corpus / check_corpus
    |
    v
build_chunks          （读 Pxxx_clean.md 与同名 .pages.json）
    |
    +---------------------------+---------------------------+
    |                           |                           |
    v                           v                           v
BGE-M3 向量索引              BM25Searcher           build_definitions
    |                           |                  （data/definitions/<ver>/）
    +---------------------------+---------------------------+
                                |
                                v
                           QAPipeline

20 篇核验表 + 定义单一事实源 -> extract_graph(--version v3) -> build_curated_graph(--version v3)
                                                                      |
                                                                      v
                                                         Neo4j（默认 dataset_id=curated_v3）
                                                                      |
                                                                      v
                                                          graph_search / bridge_definitions
```

哈希向量只用于显式测试。线上图谱默认接入 `curated_v3`（20 篇、8 类关系，含 `DEFINED_AS`）；历史 `curated_v1`（仅已确认 Paper 与 CITES 出边）与 `curated_v2`（20 篇、7 类关系）隔离保留。页码来自切块元数据，说明见 [PAGE_MAPPING.md](PAGE_MAPPING.md)。
