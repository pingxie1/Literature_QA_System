# V1–V4 线上升级与系统验证验收记录

2026-12-26 补测与发布验证见第五节，分支 `fix/qa-stability-and-glm53-flash`。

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
| `v3`（`curated_v3`+定义通道） | 21/21 (100%) | 19/21 | 21/21 (100%) | 20/21 | [0.8454, 1.0000] | **19/21（按原 JSON 复算为 47 条图证据）** |

- **客观解读**：在完整 BGE-M3 跨语言密集检索 + 重排下，文本基线自身已达 21/21 Hit@5（印证此前纯 BM25 基线 17/36 的瓶颈主要来自中英词面差异）；`curated_v3` 保持了**零检索退化**，并为 19/21 题注入了带明确关系类型（`PROPOSES` / `USES` / `USES_DATASET` / `EVALUATES_WITH` / `APPLIED_TO`）的可溯源结构化图证据。
3. **在线配对问答（V3-B）历史记录**　2026-12-25 旧模型连续 8 次读取超时，批量调用中止。次日使用新模型从头完成两组配对，结果见第五节。
4. **175 条分层原文核验签字与回写（用户授权代理核验）**：
   - 按 7 类关系分层固定种子（`seed=20261225`）每类抽 25 条生成 `storage/logs/kg_v3_human_spot_check.csv`（175 行，同步映射至全表 `storage/logs/kg_v3_review.csv` 共 370 行）。
   - 经用户明确授权，由代理逐条对照 `data/raw/Pxxx_clean.md` 原文、PDF 页码与上下文完成 175/175 逐行核验签字（`human_verdict=agree`），**口径说明：本次签字为用户授权代理对照原文与页码核验签字，非真人专家独立标注**。
   - **逐条核验细节与边界备注**：175/175 原文逐字命中，0 条须翻转关系、0 条 `PROPOSES`/`USES` 混淆；其中 7 行在 `human_note` 注明细微边界——P002 两行表格引文（`P002-6de660699021d4` p.6 Table 2 `BLEU-1`、`P002-a434f447dceebb` p.19 Table 7 `FEVER-3-way`）为 HTML 表格单元格且在 raw 原文逐字匹配；P007 两行（`Biography Generation` 为 FactScore 任务式基准名、`Retrieval Frequency` 见 Figure 3c）；P017 三行 `CITES`（`P017-b3fe30f9db4a51`、`P017-cf995b6ddf70fd`、`P017-edac823359fdb6`）引用边属实，单篇抽取题名尾含年份已由 `global_registry` 归并规范化。
   - **回写与缺陷修复**：回写时发现 P008（`[271]`/`[272]`）与 P012（`[25]`/`[26]`）原文书目各存在同名重复条目导致 [apply_review_decisions.py](../scripts/apply_review_decisions.py) 的 `unique()` 报多值冲突；已修复为多候选时按行内 `quotes` 精确匹配 `doc["relations"]` 证据消歧（仍无唯一解则报错），并补充单测 `test_apply_disambiguates_duplicate_cited_title_by_quotes`。
   - **回写结果与 95% Wilson 下界**：首次运行 `apply_review_decisions.py --sheet storage/logs/kg_v3_human_spot_check.csv` 回写 `data/graph/aliases/v2/P*.json` **`已应用 175 / 跳过 0 / 冲突 0`**，二次复跑 **`已应用 0 / 跳过 175 / 冲突 0`**（幂等）；175 行分层抽检表（`storage/logs/kg_v3_human_spot_check_precision.json`）7 类关系全部 `25/25`、精确率 `100%`、**95% Wilson 下界 `0.8668`（均 ≥ 0.85 通过）**；全量 370 行表（`storage/logs/kg_v3_precision.json`）累计已签字 181 行（175 抽检 + 6 引用提示）、待确认 0 行，7 类 Wilson 下界 `0.9124`–`0.9465`。冻结产物 `data/graph/curated/v1`、`v2`、`v3` 与 `_shadow` 均未改动。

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

## 五、2026-12-26 问答稳定性与 V3-B 补测

### 5.1 同题配对问答

使用 `v3_s30_pages_p020`、BGE-M3、BM25、bge-reranker-v2-m3，回答取前 5 条。两组都用 `glm-5.3-flash`、`reasoning_effort=low`、温度 0，不传 `thinking`，跳过响应缓存。先跑 HREL04、11、16、19、21、22，两组共 12 次均在 15 秒内返回，再续跑其余 18 题。固定题单和配置，复用相同查询与文本的重排分。配对期间两组使用同版校验器，保留后续集合、`vs.` 和章节定位规则补丁之前的在线结果。

| 预设规则通过数 | 纯文本 none | curated_v3 | v3 相对变化 |
| --- | ---: | ---: | --- |
| 单篇方法、数据集、指标、任务 | 15/15 | 13/15 | HREL04、08 由通过变为未通过 |
| 角色辨析 | 2/3 | 3/3 | HREL16 由拒答变为通过 |
| 跨篇聚合 | 1/3 | 2/3 | HREL19 恢复，HREL20 两组均未通过 |
| 应拒答或明确否定 | 3/3 | 3/3 | 各有 2 题状态为拒答，另 1 题靠文本否定通过 |
| 正例小计 | 18/21 | 18/21 | 仅 v3 有 10 题最终引用了图证据，共 14 条 |
| 全部 | **21/24（87.5%）** | **21/24（87.5%）** | 同过 19，同错 1，各自独过 2 |

- 正例要求已回答、有引用、命中每组至少一个指定词，跨篇题还须包含全部目标论文编号。负例认可拒答状态或文本中的否定词。两组各有一条状态仍为 answered 的否定回答，其中 v3 的 HREL24 含多余状态文本。此为自动判分，不能推断人工语义准确率或图谱提升了总体准确率。
- 两组各 24 次最终调用状态均为 ok，响应缓存命中 0 次。v3 的 HREL01 尝试 2 次，合计 18.643 秒，其余 47 次均在 15 秒内。两组校验器各有 4 题累计删 5 句，最终引用 ID 全部在各自检索结果内。v3 的 HREL04 将数量改写为“4500 万”，HREL08 增写“4 选 1”，均因缺少相同数字表述被裁剪。HREL20 涉及多篇论文，仍有漏答。
- **独立检索复跑**　以 10 条为检索上限，逐题比对历史与新日志。21 道正例的 Hit@5、Complete@5、Hit@10、Complete@10 依次保持 21、19、21、20 题，逐题无退化。HREL09 新增 4 条图证据。按正例前十名逐题累加 `graph_count`，旧日志为 19 题 47 条（原报告误记 45 条），新日志为 20 题 51 条。问答取 5 条时图槽位配额不同，Complete@5 为 none 19/21、v3 20/21，不能与取 10 条后截前五的结果混算。

### 5.2 七道示例题与追加复核

首轮重建题单按 Q1、Q2、Q3 各连续两次，Q4–Q7 各一次。全部关闭响应缓存，60 秒超时，10/10 一次返回并回答，超时 0/10，模型耗时均值 3.477 秒。与此前报告的 4/10 超时仅作描述性对照。

| 题目 | 前五图证据数 | 首轮逐次删句数 | 观察 |
| --- | ---: | --- | --- |
| Q1 限 P002，RAG 使用什么检索器 | 0 | 0、0 | 两次均为 DPR 双编码器，所引两块一致 |
| Q2 DPR 在 Natural Questions 上如何评测 | 0 | 1、1 | 集合逗号与千位分隔混淆，比较缩写引发断句 |
| Q3 哪些论文使用了 FEVER 数据集 | 3 | 0、1 | 第二次因章节号裁掉 P013 |
| Q4 P001 的 DPR 在 Natural Questions 上用了哪些指标 | 2 | 0 | 以指标类型筛选锚点 |
| Q5 哪些论文和 P002 使用了相同的数据集 | 4 | 0 | 双方引文覆盖 P001、P005、P006、P007，前五结果不保证穷举 |
| Q6 P012 中 Hit@1 指标的定义是什么 | 1 | 0 | 引用 P012:c0076，参数化定义要求同块出现 Hit@k 与 k=1 |
| Q7 RAG 使用了 FEVER 吗 | 3 | 0 | 路由至 USES_DATASET |

**追加在线 4 次单独记录**　修复集合、缩写和简写章节号后，Q2 两次耗时 6.289、4.681 秒，均未删句。Q3 两次耗时 4.148、3.726 秒，分别删 0、1 句。最后一次出现完整标题“4.2 Datasets 节”。补充精确匹配所引块章节元数据后，用原始回答和原命中 ID 重建证据离线复核，四次均回答且删句为 0。Q2 两次均保留 78.4% 与 59.1% 的比较，Q3 都保留 P013、P007、P002、P010。最终规则尚未再做在线确认，首轮结果不作覆盖。

### 5.3 冷启动与同进程后续查询

秒为单位。加载指构建运行时，首问与热查询均从调用问答入口计时，另加加载才是从启动开始的耗时。热查询取同进程余下问题，P95 用最近秩法。首轮 OMP 线程数为 4，追加用默认设置，期间存在其他评测负载。这里只报告当时观测值。

| 阶段 | 加载 | 检索（含重排） | 其中重排 | 模型 | 端到端 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 首轮首问 | 26.65 | 56.22 | 53.20 | 2.54 | 58.76 |
| 首轮热查询 9 次均值 | — | 69.80 | 69.18 | 3.58 | 73.39 |
| 首轮热查询中位数 | — | 72.12 | 71.56 | 3.85 | 75.97 |
| 首轮热查询 P95 | — | 89.07 | 88.54 | 4.69 | 93.29 |
| 追加首问 | 25.67 | 38.97 | 37.73 | 6.29 | 45.27 |
| 追加热查询 3 次均值 | — | 35.75 | 34.79 | 4.19 | 39.94 |

首轮模型耗时均低于 15 秒，整条问答链仍受本地重排限制。配对评测存在重复重排分复用，未用于此表。

### 5.4 冻结回放、严格路由与发布核验

- 全量离线回归 `python -X utf8 -m pytest -o addopts= -q --tb=short` 通过 925 项，0 失败、0 错误，用时 175.66 秒。v1、v2、v3 分别执行 `build_curated_graph.py --validate-only` 均通过，冻结目录、`_shadow`、原 Gold 与 K 原始响应哈希未变。
- K 阶段 30 个任务中 24 份有原始响应。校验输入指纹与证据顺序后只读重放，回答/拒答从 17/7 变为 20/4。P012 S3 两种提示和 P006 S3 legacy 恢复回答，另有 P006 structured_graph 与 P016 datasets legacy 恢复部分正文。共 5 份正文变动，不能当作新增独立题目。
- 在真实 `curated_v1` 上，S、S3 各运行 8 道负例，两组查图、图命中、替换文本槽位均为 0/8。P006 正对照分别命中 2、3 条。三版投影实库核验均无冲突。三次主动关闭客户端后，下次检索均恢复 KG_READY，未切换到 mock。
- `scripts/qa_release_checks.py` 的 `replay`、`routing` 无模型调用，`smoke` 和 `recheck` 会发起在线请求。配对脚本 `scripts/evaluate_kg_heldout.py` 使用 `--groups none v3 --top-k 5 --with-answers`，试跑加 `--only-selected --answer-ids HREL04,HREL11,HREL16,HREL19,HREL21,HREL22`，扩展题集时去掉选题参数并加 `--resume`，两次使用同一输出文件。
- 本机 `storage/logs/` 留存配对结果 `kg_heldout_v3_paired_qa.json`、`kg_heldout_v3_pairs.csv`，检索对照 `kg_heldout_v3_retrieval.json`、`kg_heldout_v3_low_retrieval.json`，首轮与追加 `qa_glm53_low_smoke.json`、`qa_glm53_low_recheck.json`、`qa_glm53_low_recheck_replay.json`、`qa_glm53_latency.csv`，以及 `replay_diff.csv`、`strict_v1_routing.json`、`qa_release_graph.json`。这些原始日志与明细表仅保留在本机。
