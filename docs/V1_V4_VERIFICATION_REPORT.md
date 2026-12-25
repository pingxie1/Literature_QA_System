# V1–V4 线上升级与系统验证验收记录

2026-12-25 · 分支 `feat/curated-v3-and-definition-channel` · 活动切块 `v3_s30_pages_p020`（20 篇）· 默认图谱 `curated_v3`

本文记录 V1（`curated_v3` + 定义通道实库联调）、V2（P020 增量向量索引与 `ACTIVE` 切换回归）、V3（24 题独立留出关系评测与人工抽检表准备）与 V4（引用校验边界修复与 `eval/gold_v2.json` 修订）的实测结果、发现并修复的缺陷以及剩余未决项。

---

## 一、V1：线上默认配置实库与降级联调

在本机 `litqa-local`（Neo4j 2026.10.2 Enterprise，5,519 总节点）上只读复验三套隔离投影全部通过（0 冲突）：

| 数据集 | 逐篇实体 | 业务关系 | 校验结论 |
| --- | ---: | ---: | --- |
| `curated_v3`（线上默认） | 2,443 | 2,456（8 类，含 `DEFINED_AS`） | `ok: true`，0 冲突 |
| `curated_v2`（冻结） | 2,441 | 2,454（7 类） | `ok: true`，0 冲突 |
| `curated_v1`（K1 基线） | 81 | 71（CITES） | `ok: true`，0 冲突 |

真实 `build_runtime()`（BGE-M3 + bge-reranker-v2-m3 + Neo4j `curated_v3` + `definition_channel.enabled=true`）实测结果（日志 `storage/logs/v1_v2_live_report.json`、`storage/logs/v1_webqsp_live_fix.json`）：

1. **定义/组件（P002，`hybrid_kg`）**：`"RAG 使用什么检索器和生成器？"` Top-2 精准返回 `def:P002:c0028`（`P002_R118`，PDF 第 3 页）与 `def:P002:c0032`（`P002_R119`，PDF 第 3 页），`retrieval_paths=["graph", "definition"]`。
2. **在线 LLM 单题核验（P002）**：`status="answered"`，答复 `"RAG 使用 DPR 作为检索器 [def:P002:c0028]。RAG 使用 BART-large 作为生成器 [def:P002:c0032]。"`，引用校验 0 错误 0 警告，页码精准落点 PDF 第 3 页，`degraded=false`。
3. **单篇关系（P001）**：返回 `USES_DATASET`（`English Wikipedia Dump (2018-12-20)`，第 4 页）与 4 条 `EVALUATES_WITH`（Top-k Retrieval Accuracy、Exact Match、QPS、Index Build Time）。
4. **实库联调发现并修复的关键缺陷（三路 RRF 图饥饿）**：
   - **现象**：初测全库查询 `"哪些论文用了 WebQSP？"` 在 `hybrid_kg` 下 `graph_hits` 为空。
   - **根因**：线上三路 RRF 融合 `[vector, bm25, graph]` 时，同时命中向量与 BM25 的文本块获得双路 RRF 分（约 `2/61`），而单路图谱命中最高仅 `1/61`，当双路重叠文本块 ≥10 时所有图结果均被压至 `top_k` 之外并被截断（此前开发探针仅融合 `[bm25, graph]` 两路因此未暴露）。
   - **修复**：在 [qa_pipeline.py](../src/pipeline/qa_pipeline.py) 中，对 `curated_v2`/`curated_v3` 结构化关系路由（`strategy == "v2"` 且 `reason ∈ {PROPOSES, USES, USES_DATASET, EVALUATES_WITH, APPLIED_TO}`）启用受控关系图槽位保护（复用 `apply_graph_min_slots`，不覆盖定义通道、不影响 `curated_v1` 或 `S/S3` 引用路由）。
   - **修复后实库复验**：`"哪些论文用了 WebQSP？"` 完整返回 `P011_R019`、`P014_R016`、`P015_R010`、`P016_R017`（4 篇全覆盖，均带 `WebQuestions（WebQSP）` 变体）；`"哪些论文使用了 FEVER 数据集？"` 返回 P002/P010 3 条 `USES_DATASET` 边；新增回归单测 `test_curated_v3_cross_paper_relation_survives_two_channel_text_rrf`。
5. **断库降级**：关闭 `qa.graph_client` 后再次查询 P002，`kg_capability="KG_UNAVAILABLE"`，`last_graph_degradation="KG_UNAVAILABLE，已使用本地定义索引"`，Top-2 仍稳定命中 `def:P002:c0028` 与 `def:P002:c0032`。

---

## 二、V2：P020 上线切换与 Gold 留出集回归

1. **增量 BGE-M3 向量索引**：扩展 [build_vector_index.py](../scripts/build_vector_index.py) 支持 `--incremental-from v3_s30_pages`，严格核对模型配置与每块索引文本一致后复用前 19 篇 3,622 条向量、仅新编码 P020 新增 513 块，生成 `storage/vector_db/indexes/v3_s30_pages_p020/vector_index.json`（总计 4,135 条）。逐位校验确认前 19 篇向量与 `v3_s30_pages` **100% 逐位一致**（原 19 篇索引文件零改动）。
2. **切换 `ACTIVE`**：将 `data/chunks/ACTIVE` 切换至 `v3_s30_pages_p020`（7,182 子块、1,555 父块、4,135 可索引），动态更新 [qa_pipeline.py](../src/pipeline/qa_pipeline.py) 语料篇数提示为 20 篇；`check_readiness.py` 确认切块、向量索引、定义索引（`data/definitions/v3_s30_pages_p020`，132 条）与 `curated_v3` 全部 `READY`。
3. **P020 实测检索**：3 道 P020 典型题分别命中 `2.1 OPENSCHOLAR RETRIEVAL PIPELINE`（p.5）、`D.1 COMPARISON OF PES2O V2 AND V3`（p.32）、`B.3.3 CITATION ACCURACY`（p.31）、`3.2 METRICS AND EVALUATION PROTOCOLS`（p.10）及 `PROPOSES`/`EVALUATES_WITH` 图边，Top-5 无 E.4 示例区污染。
4. **Gold 留出集 14 题回归（`hybrid` + 定义通道 + 真实 BGE-M3 + 重排）**：
   - 原 `eval/gold.json` 口径：`Recall@5 = 1.0000`，`nDCG@5 = 0.7887`（与切换前 `v3_s30_pages` 基线完全一致，**零退化**）。
   - 修订 `eval/gold_v2.json` 口径：`Recall@5 = 0.8976`，`nDCG@5 = 0.7878`（与 K1 敏感性复算完全一致）。

---

## 三、V3：独立留出关系评测与人工抽检表准备

1. **独立留出题集与评测脚本**：新增 [eval/kg_relation_heldout_v1.json](../eval/kg_relation_heldout_v1.json)（24 题：单篇方法/数据集/指标/任务 15 题、PROPOSES vs USES 角色辨析 3 题、跨篇聚合 3 题、无依据拒答对照 3 题，与 36 道开发探针 `kg_relation_probe_v1.json` 零重叠）及同口径评测脚本 [scripts/evaluate_kg_heldout.py](../scripts/evaluate_kg_heldout.py)。
2. **三组同口径真实检索对比（`v3_s30_pages_p020`，BGE-M3 + BM25 + bge-reranker-v2-m3，日志 `storage/logs/kg_heldout_v3_retrieval.json`）**：

| 组别 | 正例 Hit@5 | Complete@5 | 正例 Hit@10 | Complete@10 | 95% Wilson (Hit@10) | 正例含图谱结构化证据题数 |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| `none`（无图谱） | 21/21 (100%) | 19/21 | 21/21 (100%) | 20/21 | [0.8454, 1.0000] | 0/21 |
| `v1`（`curated_v1`） | 21/21 (100%) | 19/21 | 21/21 (100%) | 20/21 | [0.8454, 1.0000] | 0/21 |
| `v3`（`curated_v3`+定义通道） | 21/21 (100%) | 19/21 | 21/21 (100%) | 20/21 | [0.8454, 1.0000] | **19/21（45 条关系边）** |

- **客观解读**：在完整 BGE-M3 跨语言密集检索 + 重排下，文本基线自身已达 21/21 Hit@5（印证此前纯 BM25 基线 17/36 的瓶颈主要来自中英词面差异）；`curated_v3` 保持了**零检索退化**，并为 19/21 题注入了带明确关系类型（`PROPOSES` / `USES` / `USES_DATASET` / `EVALUATES_WITH` / `APPLIED_TO`）的可溯源结构化图证据。
3. **在线配对问答（V3-B）状态**：2026-12-25 15:15–15:24 期间，`glm-4.7-flashx` 接口连续出现 8 次 120s 读取超时。遵循超时熔断规范已中止批量调用，留待低峰时段或将单次传输超时放宽至 240–300s 后执行：
   ```powershell
   python -X utf8 scripts/evaluate_kg_heldout.py --chunks-version v3_s30_pages_p020 --top-k 5 --with-answers --answer-ids HREL04,HREL11,HREL16,HREL19,HREL21,HREL22 --output storage/logs/kg_heldout_v3_paired_qa.json
   ```
4. **独立人工抽检表（未伪造人工结论）**：已按 7 类关系分层固定种子（`seed=20261225`）每类抽 25 条生成 175 行待签字表 `storage/logs/kg_v3_human_spot_check.csv`（`human_verdict` 保持空白，结构与 `scripts/apply_review_decisions.py` 兼容）。人工完成审阅签字前，V3 关系准确率仍维持“同 Agent 自审口径”，不宣称为独立人工准确率。

---

## 四、V4：K1 历史质量债收口

### V4.1 引用校验器误拒修复（[citation_validator.py](../src/generation/citation_validator.py)）
- **P012 `Hit@1` 定义误拒**：`_METRIC` 与 `_IDENTIFIER_SPAN` 支持 `hits?@(?:\d+|k)` 等参数化指标；`_METRIC_DEFINITION_CUE` 补充严格限定的 `assesses whether / evaluates the accuracy|precision|recall|...`；`_evidence_defines_metric` 对 `<base>@<N>` 同时匹配通用 `<base>@k` 定义句。不带定义的单纯提及（如 `"We evaluate models using Hit@k and report Hit@1 scores"`）仍被拦截。
- **P006 英文句末年份误拒**：`_supported()` 数字边界由 `(?<![\d.,])...(?![\d.,])` 修正为 `(?<!\d)(?<!\d[.,])...(?!\d)(?![.,]\d)`，放行 `"Peters et al., 2018."` 与 `"2018, NAACL"` 等英文句号/逗号边界，同时仍严格拦截 `1.5` 中的 `1`/`5`、`1,000` 中的 `000` 以及编造年份 `2019`。
- **测试覆盖**：[test_phase_g_boundaries.py](../tests/test_phase_g_boundaries.py) 新增 4 项正反例回放测试，引用边界相关 51 项测试全部通过。

### V4.2 17 道待复核 Gold 题收口（[eval/gold_v2.json](../eval/gold_v2.json)）
- 保留原 [eval/gold.json](../eval/gold.json) 一字不变（SHA-256 记录于 `base_gold_sha256`）。
- 依据 K1 双 Agent PDF 复核证据与 `v3_s30_pages` 可索引校验（剔除不可索引短过渡块 `P009:c0033`），17 道 PENDING 题处置为：**replace 1 题**（`P018:datasets` 替换为 `P018:c0077`/`c0207`）、**supplement 13 题**（留出 5 + 开发 8）、**mark_abstain_expected 3 题**（`P002`/`P005`/`P017` 指标定义题原文确无公式定义，保留检索锚块并标明定义追问应合理拒答）。仍标明为 `agent_pdf_audit_v2_non_human_expert`（非真人专家标注）。
- 同排名敏感性复算（日志 `storage/logs/gold_v2_sensitivity.json`）：

| 集合（复用冻结排名） | `gold.json` (R@5 / MRR@5 / nDCG@5) | `gold_v2.json` (R@5 / MRR@5 / nDCG@5) |
| --- | --- | --- |
| H 开发集 34 题 | 0.7882 / 0.6539 / 0.6812 | 0.7417 / 0.6868 / 0.6557 |
| J 留出集 14 题 | 1.0000 / 0.7167 / 0.7887 | 0.8976 / 0.8095 / 0.7878 |
| H 全量 48 题 | 0.8500 / 0.6722 / 0.7125 | 0.7872 / 0.7226 / 0.6942 |
