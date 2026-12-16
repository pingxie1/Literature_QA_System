# 正式语料接入说明

## 当前状态

19 篇复核文献（P001–P019，全部 `PASS_WITH_REVIEW`）已整合进本工程：

| 目录 | 内容 |
|---|---|
| `data/raw/` | `P00X_clean.md` 清理后正文 |
| `data/extraction/` | `P00X_*.json` v1.1 结构化抽取 |
| `data/metadata/papers/` | `P00X.json` Paper 元数据视图（`load_corpus` 读取） |
| `data/metadata/reviews/` | `P00X_review.json` 原始复核结论（归档） |

来源目录：`D:/毕设/Literature Question Answering System Integrating RAG and Knowledge Graph/data/literature`。
整合脚本 `scripts/ingest_reviewed_corpus.py` 可重复执行，只复制不修改来源文件。

## 门禁标准

按需求以复核结论为准：`dataset=formal` 且 `review_status ∈ {PASS, PASS_WITH_REVIEW}` 允许进入正式流程。
门禁集合在 `src/schemas/paper.py` 的 `FORMAL_REVIEW_STATUSES`，可按需收紧。

环境变量 `ALLOW_FORMAL_CORPUS` 保留为显式开关：默认放行；设 `0` 强制拒绝。

## 已知限制

- 复核数据中没有实体/关系抽取产物，图谱只建立 Paper 节点，不臆造 PROPOSES/USES/CITES 关系。
- 正式语料的向量效果取决于本地模型权重和索引是否已构建；哈希向量仅供显式测试，不能作为检索效果实验结论。
- 默认运行时图谱为空或使用内存 mock；需提供经过证据校验的实体/关系产物并接入 Neo4j，才能声称使用了有效知识图谱。

## 处理流程

```bash
python scripts/check_corpus.py          # 19 篇全部 admissible
python scripts/build_chunks.py          # 切块 -> data/chunks/chunks.json
python scripts/build_vector_index.py    # 哈希向量索引 -> storage/vector_db/
python scripts/build_knowledge_graph.py # 19 个 Paper 节点（内存）
```

如需重新导入来源数据，执行 `python scripts/ingest_reviewed_corpus.py`。
