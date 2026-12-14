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

正式运行时在进问答之前还有一条数据准备链，读取 19 篇复核文献的元数据视图：

```text
load_corpus
    |
    v
build_chunks
    |
    +---------------------------+
    |                           |
    v                           v
DeterministicHashEmbedding   BM25Searcher
    |                           |
    v                           |
InMemoryVectorStore             |
    |                           |
    +-------------+-------------+
                  |
                  v
            QAPipeline

entities.json + relations.json
    |
    v
build_graph -> Neo4jClient(mock)
```

正式数据链现在只保留函数，不执行：

```text
确认后的文献（review_status=PASS 且 dataset=formal）
    -> load_corpus / validate_corpus
    -> build_chunks
    -> LocalEmbedding + 向量库
    -> build_graph -> 真实 Neo4j
```

触发这条链的脚本在环境变量确认之前会直接退出。
