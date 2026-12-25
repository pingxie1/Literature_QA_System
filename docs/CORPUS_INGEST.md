# 正式语料接入说明

## 当前状态

- **活动文本语料（20 篇，P001–P020，全部 `PASS_WITH_REVIEW`）**：对应活动切块 `ACTIVE=v3_s30_pages_p020`（7,182 子块、1,555 父块、4,135 可索引）与配套 BGE-M3 增量向量索引（前 19 篇向量与 `v3_s30_pages` 逐位一致，原 `v3_s30_pages` 产物保留可回退）。
- **P021（SciRAG）**：仅在隔离临时目录完成语料质量专项离线回放（见 [CORPUS_QUALITY_P021_REPORT.md](CORPUS_QUALITY_P021_REPORT.md)），尚未纳入正式语料、切块或图谱。

| 目录 | 内容 |
|---|---|
| `data/raw/` | `P00X_clean.md` 清理后正文，以及同名 `P00X_clean.pages.json` 页码映射 |
| `data/extraction/` | `P00X_*.json` v1.1 结构化抽取 |
| `data/metadata/papers/` | `P00X.json` Paper 元数据视图（`load_corpus` 读取） |
| `data/metadata/reviews/` | `P00X_review.json` 原始复核结论（归档） |
| `data/definitions/` | 按切块版本保存的本地定义索引与清单（`v3_s30_pages` / `v3_s30_pages_p020`） |

来源目录：`D:/毕设/Literature Question Answering System Integrating RAG and Knowledge Graph/data/literature`。
整合脚本 `scripts/ingest_reviewed_corpus.py` 默认带正式目录写保护（`src/corpus/isolation.py`），支持显式论文清单隔离验证，只复制不修改来源文件。页码文件需与正文一起放入 `data/raw`，说明见 [PAGE_MAPPING.md](PAGE_MAPPING.md)。

## 门禁标准

按需求以复核结论为准：`dataset=formal` 且 `review_status ∈ {PASS, PASS_WITH_REVIEW}` 允许进入正式流程。
门禁集合在 `src/schemas/paper.py` 的 `FORMAL_REVIEW_STATUSES`，可按需收紧。

环境变量 `ALLOW_FORMAL_CORPUS` 保留为显式开关：默认放行；设 `0` 强制拒绝。

## 已知限制

- 当前线上图谱默认指向 `curated_v3`（20 篇、2,443 实体、2,456 关系，覆盖 8 类关系含 `DEFINED_AS`）；历史 `curated_v1`（81 Paper / 71 CITES）与 `curated_v2`（20 篇 / 7 类关系）隔离保留。
- 活动切块与图谱现已对齐至 20 篇（P001–P020）；P021 仅完成离线验证。
- 正式检索需要本地 BGE-M3 与 bge-reranker-v2-m3 权重和匹配的向量索引。哈希向量仅供显式测试。
- 数据、切块、定义索引、图谱和向量索引目录受 `.gitignore` 管理；干净克隆须自行恢复语料与产物。

## 处理流程

```powershell
python -X utf8 scripts/check_corpus.py
python -X utf8 scripts/check_readiness.py
python -X utf8 scripts/check_neo4j_connection.py
python -X utf8 scripts/build_definitions.py
```

如需在隔离目录演练导入或构建，务必传入独立目标路径（参见 `src/corpus/isolation.py`），不要覆盖已有正式语料、切块和索引。
