# 正式语料接入说明

## 当前状态

19 篇复核文献（P001–P019，全部 `PASS_WITH_REVIEW`）已整合进本工程：

| 目录 | 内容 |
|---|---|
| `data/raw/` | `P00X_clean.md` 清理后正文，以及同名 `P00X_clean.pages.json` 页码映射 |
| `data/extraction/` | `P00X_*.json` v1.1 结构化抽取 |
| `data/metadata/papers/` | `P00X.json` Paper 元数据视图（`load_corpus` 读取） |
| `data/metadata/reviews/` | `P00X_review.json` 原始复核结论（归档） |

来源目录：`D:/毕设/Literature Question Answering System Integrating RAG and Knowledge Graph/data/literature`。
整合脚本 `scripts/ingest_reviewed_corpus.py` 可重复执行，只复制不修改来源文件。页码文件需与正文一起放入 `data/raw`，说明见 [PAGE_MAPPING.md](PAGE_MAPPING.md)。

P020 尚未入库。纳入计划见 [KG_EXTRACTION_V2_PLAN.md](KG_EXTRACTION_V2_PLAN.md)。

## 门禁标准

按需求以复核结论为准：`dataset=formal` 且 `review_status ∈ {PASS, PASS_WITH_REVIEW}` 允许进入正式流程。
门禁集合在 `src/schemas/paper.py` 的 `FORMAL_REVIEW_STATUSES`，可按需收紧。

环境变量 `ALLOW_FORMAL_CORPUS` 保留为显式开关：默认放行；设 `0` 强制拒绝。

## 已知限制

- 正式问答图谱是 Curated v1：81 个 Paper、71 条已确认 CITES，只覆盖 10 篇来源论文的部分出边。Method / USES / PROPOSES 尚未进入该数据集。
- 19 篇 shadow 抽取产物与正式 Neo4j 数据集分开保存，不能直接当作生产图谱。
- 正式检索需要本地 BGE-M3 权重和匹配的向量索引。哈希向量仅供显式测试。
- 数据、切块和索引目录受 `.gitignore` 管理；干净克隆须自行恢复语料与产物。

## 处理流程

```bash
python scripts/check_corpus.py
python scripts/build_chunks.py
python scripts/build_vector_index.py
python scripts/check_readiness.py
python scripts/check_neo4j_connection.py
```

如需重新导入来源数据，执行 `python scripts/ingest_reviewed_corpus.py`。已有 K1 环境不要覆盖现成语料、切块和索引。
