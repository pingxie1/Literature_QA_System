# 正式语料接入与全文页码映射

## 一、正式语料现状与门禁

- **活动文本语料（20 篇，P001–P020，全部 `PASS_WITH_REVIEW`）**：对应活动切块 `ACTIVE=v3_s30_pages_p020`（7,182 子块、1,555 父块、4,135 可索引）与配套 BGE-M3 增量向量索引（前 19 篇向量与 `v3_s30_pages` 逐位一致，原 `v3_s30_pages` 产物保留可回退）。
- **P021（SciRAG）**：仅在隔离临时目录完成语料质量专项离线回放（见 [OPTIMIZATION_HISTORY.md](OPTIMIZATION_HISTORY.md) 第 9 节），尚未纳入正式语料、切块或图谱。

| 目录 | 内容 |
|---|---|
| `data/raw/` | `P00X_clean.md` 清理后正文，以及同名 `P00X_clean.pages.json` 页码映射 |
| `data/extraction/` | `P00X_*.json` v1.1 结构化抽取 |
| `data/metadata/papers/` | `P00X.json` Paper 元数据视图（`load_corpus` 读取） |
| `data/review_metadata/Pxxx/` | 如有新版复核元数据，保存 `manifest.json`、`references.json` 和 `review.json`。现有 20 篇使用历史兼容模式 |
| `data/definitions/` | 按切块版本保存的本地定义索引与清单（`v3_s30_pages` / `v3_s30_pages_p020`） |

来源为同级 `语料清理与复核系统/02_语料库/正式语料`。上游已交付至 P023。接入时还需只读核对 `06_运行数据/流程.db` 的交付状态、批次和未决项。
整合脚本 `scripts/ingest_reviewed_corpus.py` 默认带正式目录写保护（`src/corpus/isolation.py`），支持显式论文清单隔离验证，只复制不修改来源文件。页码文件需与正文一起放入 `data/raw`。

### 语料 V2.2 与增量接入

上游 P021–P023 的清理、人工核页与复核记录见[语料优化历程](../../语料清理与复核系统/文档/优化历程.md)。P023 暴露的版式、算法和引文错页问题由上游处理。本项目负责检查交付状态、正文和页码指纹、结构化 JSON 及复核元数据的一致性。新版来源的 `edit_anchored`、`pdf_anchors` 和 `human_verified` 分别表示修订片段锚定、PDF 文本分片定位和人工核页。

在问答项目根目录运行下列命令可将指定篇目写入独立的临时目录。脚本默认清单仍为 P001–P020，试验不切换 `ACTIVE`。

```powershell
$trial = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
python -B -X utf8 scripts/ingest_reviewed_corpus.py --papers P021 --data $trial
```

正式扩容还需核对新增篇的切块、定义、向量与图谱范围，并用同一评测集做回归。图谱模块的 P021 离线候选与此处的接入验证分别管理。

### 门禁标准

按需求以复核结论为准：`dataset=formal` 且 `review_status ∈ {PASS, PASS_WITH_REVIEW}` 允许进入正式流程。门禁集合在 `src/schemas/paper.py` 的 `FORMAL_REVIEW_STATUSES`，可按需收紧。环境变量 `ALLOW_FORMAL_CORPUS` 保留为显式开关：默认放行；设 `0` 强制拒绝。

### 已知限制

- 当前线上图谱默认指向 `curated_v3`（20 篇、2,443 实体、2,456 关系，覆盖 8 类关系含 `DEFINED_AS`）；历史 `curated_v1`（81 Paper / 71 CITES）与 `curated_v2`（20 篇 / 7 类关系）隔离保留。
- 活动切块与图谱现已对齐至 20 篇（P001–P020）；P021 仅完成离线验证。
- 正式检索需要本地 BGE-M3 与 bge-reranker-v2-m3 权重（或云端重排 API）和匹配的向量索引。哈希向量仅供显式测试。
- 数据、切块、定义索引、图谱和向量索引目录受 `.gitignore` 管理；干净克隆须自行恢复语料与产物。

### 常规检查与构建命令

```powershell
python -X utf8 scripts/check_corpus.py
python -X utf8 scripts/check_readiness.py
python -X utf8 scripts/check_neo4j_connection.py
python -X utf8 scripts/build_definitions.py
```

如需在隔离目录演练导入或构建，务必传入独立目标路径（参见 `src/corpus/isolation.py`），不要覆盖已有正式语料、切块和索引。

---

## 二、全文页码映射协议与复现

当前活动切块 `v3_s30_pages_p020`（20 篇）及前序基线 `v3_s30_pages`（19 篇、462 页、6,423 子块、1,372 父块、175 个跨页子块）均已覆盖 PDF 物理页码映射。映射覆盖率不代表逐条人工核对的准确率。

### 数据约定

- 清理模块在 `Pxxx_clean.md` 同目录交付 `Pxxx_clean.pages.json`，保存论文编号、正文/PDF/解析 JSON 的 SHA-256、页数、明确识别的印刷页、行内位置与未定位行。正文指纹按 UTF-8 和 LF 计算。
- `lines[].line` 为从 1 开始的 Markdown 行号。去除标题符和空白后，每个 `[end, page]` 覆盖上一个结束位置（首段从 0 开始）至 `end` 之前的字符。页码从 PDF 首页 1 起算，原始 JSON 的 `page_num` 从 0 开始。
- `Chunk.page` 为最小物理页；完整页集合在 `metadata.pdf_pages`（可不连续）；仅在所有涉及页都有数字页脚时输出 `metadata.printed_pages`。引用将这些键放在顶层。
- 先在原始 HTML 表上定位，子分片继承原表范围；段落按真实字符区间定位，重叠句计入两块；父块合并所有子块的页集合。未定位的正文保留空值，涉及未知区间的父块**绝不推断**。无独立映射时仍支持 Markdown 单独一行的 `<!-- page: 7 -->`。
- `page_methods` 标记说明：`exact`（原文命中）、`joined`（续文拼接）、`context`（重复内容结合上下文消歧）、`formatted`（格式归一后命中）、`anchors`（同一原始块多锚点）、`pdf_checked`（对照 PDF 登记的区间，历史 19 行例外登记于上游 `04_清理程序/pdf_reviewed_spans.json` 并受指纹约束）、`marker`（显式页标）。

### 页码更新与验证

新增论文按清理复核流程交付，导入时将 Markdown 和同名 `.pages.json` 一起放入 `data/raw`。如需从已有清理库恢复历史页码或增量构建新切块版本：

```powershell
python ../语料清理与复核系统/04_清理程序/export_page_maps.py data/raw
python scripts/build_chunks.py --version <new_version> --no-activate
python scripts/build_vector_index.py --version <new_version> --incremental-from v3_s30_pages
```

维护时应使用新版本名，确认 `build_report.json` 中的 `page_unresolved`、`multi_page_children` 和重建结果后再切换 `data/chunks/ACTIVE`。只有原模型配置、块顺序、编号、正文和索引文本一致时才允许复用向量；运行中的 Web 会话需重新加载运行时。

验证命令：`python -m pytest tests/test_page_mapping.py`（上游运行 `python -B 04_清理程序/tests/acceptance.py`）。
