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

`mode` 为 `vector`、`hybrid` 或 `hybrid_kg`。正式默认是 `hybrid_kg`。页面还可显式选择策略 `A` / `B` / `S` / `S3`：`S` 与 `S3` 只在单篇范围、问题明确询问该文出向引用时补图；`S3` 在可用时至少保留 3 个图槽。图服务不可用时回退到文本检索。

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
    +---------------------------+
    |                           |
    v                           v
BGE-M3 向量索引              BM25Searcher
    |                           |
    +-------------+-------------+
                  |
                  v
            QAPipeline

shadow 抽取 -> 人工复核 -> Curated v1
                  |
                  v
         Neo4j（dataset_id=curated_v1）
                  |
                  v
            graph_search
```

哈希向量只用于显式测试。Curated v1 目前只有已确认的 Paper 节点和 CITES 出边。页码来自切块元数据，说明见 [PAGE_MAPPING.md](PAGE_MAPPING.md)。
