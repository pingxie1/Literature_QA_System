# 阶段 G 验收报告：检索召回分层诊断与答案边界收口

日期：2026-12-17。分支：`opt/phase-g`，Git 起点 `d086c5eabb0e8c7b72d1298f82bb4f0826da51a8`（`codex实施上文里阶段123的优化`，与 `origin/opt/phase-f` 一致）。
代码/测试提交：`3b2df3a27258e2641a0374fa17e98180764c3284`（`3b2df3a`，G2 引用校验边界修复、诊断脚本与 23 项阶段 G 测试）；本报告与 `docs/OPT_LOG.md` 随最终文档提交入库，最终 HEAD/远端分支/工作区状态在推送后由交付说明核对记录。
**状态：PASS（G1 无候选同时满足门槛，按门槛 h 保留阶段 F 默认检索配置；G2 等价日期与指标定义不足边界修复完成并通过 12 题离线回放；遗留项见第 8 节）。**

约束确认：本阶段**未调用任何真实 LLM API**；未修改语料、切块产物、现有索引文件、gold 的 chunk_id、gold/splits 的答案事实、阶段 D/E/F 原始缓存与日志；未修改 `config.yaml`/默认检索参数（`mode=hybrid`、`top_k=5`、`candidate_k=30`、`max_length=512`、`batch_size=8`、`RRF k=60`、embedding BGE-M3、reranker bge-reranker-v2-m3）、prompt（仍为 `qa-answer-v6-direct-citations`）、模型/权重与 `hybrid_kg`/Neo4j 路径；未连接 Neo4j；未提交 `.env`、storage 缓存/日志、原始回答或临时脚本；未提交 `.vscode/` 与 `docs/CONVERSATION_SUMMARY.md`；`eval/gold.json` 仍全部 `verified=false`；离线检索对照与缓存回放均不是在线回答准确率或人工确认结果。

## 1. Git 起点与分支

- 起点核对：`git status --short --branch` 显示当前分支 `opt/phase-g`、工作区仅原有未跟踪 `.vscode/` 与 `docs/CONVERSATION_SUMMARY.md`；`git fetch origin` 后 `HEAD = origin/opt/phase-f = d086c5eabb0e8c7b72d1298f82bb4f0826da51a8`；`git log --oneline -5` 顶部为阶段 F 文档提交 `d086c5e`。`opt/phase-g` 为基于阶段 F 完成提交的本地分支（前序已创建，无既有阶段 G 提交未覆盖）。
- 阶段分支：`opt/phase-g`。
- 固定样本：`eval/gold.json` 中 `paper_id=P002`、`split=dev` 的 12 题，保持原文件顺序；全量 dev 为 34 题、heldout 为 14 题（`eval/splits.json` 未修改）。
- 阶段新增诊断脚本：`scripts/diagnose_phase_g_retrieval.py`（只调用本地检索/重排，不调用真实 LLM；记录每题 vector/BM25/RRF/rerank 排名分数、top5、gold 分层诊断与耗时；输出写入 Git 忽略的 `storage/logs/phase_g_*`）。分层诊断以与生产 `QAPipeline.retrieve` 相同的扩展查询、`fetch_k=max(top_k,candidate_k)=30`、两路 `rrf_fusion(k=60)`、过滤 paper、去重、重排排序逻辑复算并保存候选池。

## 2. G1：基线复现与分层诊断

### 2.1 阶段 F 基线复现

- 阶段 F 默认配置实测参照（`storage/logs/phase_f_local_retrieval_final_default.json`）：平均检索 **24.98 s**、平均 rerank **24.55 s**；gold@5 **15/20**、至少命中 **11/12**、全部命中 **8/12**。
- 本阶段复测 `scripts/benchmark_local_retrieval.py --label phase_g_baseline`（`storage/logs/phase_g_baseline.json`）：平均检索 **26.91 s**、其中 embed 0.60 s、vector_search 0.02 s、bm25 0.02 s、fuse 0.003 s、**rerank 26.27 s**；gold@5 **15/20**、至少命中 **11/12**、全部命中 **8/12**；**12 题 top5 chunk 列表与阶段 F 逐题完全一致**。较阶段 F 均值高约 7.7%，属同机负载波动，仍在“约 25 s 小幅波动”范围内，基线成立。
- 分层诊断运行（`storage/logs/phase_g_diag_p002_dev_baseline.json`，`--scope p002_dev`）：平均检索 25.98 s（rerank 25.54 s），命中与上面一致，top5 与基准逐题一致。

### 2.2 P002 dev 12 题分层诊断与逐题 top5

表注：`v/BM/rrf/rerank` 为 gold chunk 在对应层的名次（`-` 表示未进入该层 top30 候选或 BM25 无命中；rrf 为融合去重后池内名次，池大小 34～47）；`rerank score` 为归一化重排分数；`lost` 表示丢失层。

| task_id | 最终 top5（阶段 G 基线） | gold 命中 | gold 分层诊断（chunk: v/BM/rrf/rerank score/top5 名次/丢失层） |
| --- | --- | --- | --- |
| s24:Q1 | c0057, c0015, c0023, c0016, c0021 | 2/4 | c0015: 10/6/6/0.6988/2；c0021: 20/-/32/0.4155/5；c0032: 3/5/2/0.2052/—/rerank；c0028: 13/7/8/0.1225/—/rerank |
| s24:Q2 | c0023, c0025, c0022, c0016, c0032 | 4/5 | c0021: 7/-/19/0.6570/—/rerank；c0022: 2/-/15/0.7885/3；c0023: 8/-/20/0.8654/1；c0025: 1/-/14/0.8096/2；c0032: 3/3/1/0.6824/5 |
| s24:Q3 | c0045, c0044, c0019, c0043, c0056 | 1/1 | c0045: 1/11/5/0.9962/1 |
| s24:Q4 | c0093, c0084, c0062, c0094, c0045 | 1/2 | c0045: 4/1/2/0.8484/5；c0055: -/4/23/0.1087/—/rerank |
| s24:Q5 | c0058, c0093, c0044, c0080, c0086 | 1/1 | c0058: 1/1/1/0.9755/1 |
| s29_heldout:H1 | c0046, c0045, c0044, c0063, c0019 | 1/1 | c0046: 10/14/5/0.8038/1 |
| s29_heldout:H2 | c0093, c0045, c0087, c0065, c0049 | 0/1 | c0051: 9/8/5/0.4314/—/rerank |
| s29_heldout:H3 | c0063, c0066, c0065, c0019, c0082 | 1/1 | c0063: 1/1/1/0.9997/1 |
| s29_heldout:H4 | c0066, c0065, c0089, c0082, c0019 | 1/1 | c0066: 2/2/2/0.9994/1 |
| s29_heldout:H5 | c0080, c0093, c0094, c0062, c0087 | 1/1 | c0080: 1/1/1/0.9973/1 |
| s29_eval19:P002:datasets | c0041, c0085, c0086, c0133, c0113 | 1/1 | c0041: 1/1/1/0.2435/1 |
| s29_eval19:P002:metrics | c0045, c0093, c0062, c0137, c0055 | 1/1 | c0045: 19/2/8/0.2635/1 |

结论：12 题中全部 5 个缺失 gold（Q1 c0032/c0028、Q2 c0021、Q4 c0055、H2 c0051）**都已进入 RRF 候选池**（且当前 `v3_s30` 均 `indexable=true`），没有一个是召回层缺失；它们全部在 **reranker 层**跌出 top5。其中 Q2 c0021（第 6，0.6570 对第 5 名 c0032 0.6824）与 H2 c0051（第 6，0.4314 对第 5 名 c0049 0.5007）只差一位；Q1 c0032/c0028 分别在第 15/18；Q4 c0055 在第 30（0.1087 对 top5 最低 0.8484）。

## 3. G1 候选实验与拒绝理由

每次只改一个变量/一个通用排序信号，均基于固定 12 题和同一候选池/重排分数；未修改语料/切块/索引/gold，不重复 S26/S27/S29/S30 已否定的 query rewrite、原问/子查询切换、词法融合、截断窗口、简单 section boost、单纯调整 RRF、BM25 补位、句级重排、切块变体。

| 候选 | 配置/逻辑 | 实验结果（P002 dev 12 题） | 性能/延迟 | 结论与拒绝理由 |
| --- | --- | --- | --- | --- |
| 基线（无改动） | 阶段 F 默认：hybrid、top_k=5、candidate_k=30、max_length=512、batch_size=8、RRF k=60 | gold@5 15/20、至少命中 11/12、全中 8/12；12 题各层 top5 见 §2.2 | 平均检索 26.91 s（bench）/25.98 s（诊断），rerank 26.27/25.54 s | 冻结基线，后续“已命中 gold 不得跌出 top5”的对照 |
| 候选 A：父块组内重排分数聚合 | 对同一 parent 内候选，用 `rerank_score + λ·max(同父其他候选重排分)` 或 `max(own, α·父组最大分)` 调整排序（不新增模型调用；离线在已存 12 题候选池重排分数上计算） | λ=0.3/0.5 时 gold@5 16/20、至少命中 12/12、全中 9/12（H2 c0051 进 top5），但 **Q2 已命中 gold c0032 被挤出 top5**（新 top5 含 c0021 但丢 c0032）；λ=0.05～0.2 仍丢 Q2 c0032 且无增益；`parent_max` α=0.7～0.8 丢 Q1 c0021，α=0.9～1.0 另丢 Q2 c0032、Q4 c0045 | 离线排序，无额外推理；未实现生产改动 | 违反门槛 b（原先命中的 gold 在对应题跌出 top5）；且父块聚合会放大同父非 gold 兄弟块、扰动其他题（如 Q1/Q4），不采用 |
| 候选 B：内容级跨语言向量相似度 | 用现有本地 BGE-M3 对“原问/扩展问 × 仅子块 content（不改索引文本、不改 reranker 输入）”计算 cosine，作为重排辅助信号；与 S29 重排输入形式 A/B 及词法融合的本质区别：不改 cross-encoder 输入文本，不依赖 surface 词重合，而是新增 chunk 正文语义匹配信号 | 先做 1–2 题 smoke：Q2 c0021 在“原问×正文”cosine 排名第 4/47，但 H2 目标 c0051 仅排 **第 33/39**（扩展问第 20/39），无法改善 H2；且 Q2/H2 top1 仍为原重排候选，未见稳定支撑 | 需额外编码 39～47 个子块，实测分别增加约 **25.8 s / 29.8 s 每题**，总耗时将超过阶段 F 均值 25 s 的 1.2 倍（≈30 s）门槛 | smoke 未通过（H2 缺失 gold 无提升）且延迟不满足门槛 f；未进入全量 12 题生产运行，不采用 |
| 候选 C：重排低置信区间用 RRF 名次破平 | 保持 rerank 分数为主序：按 rerank 分数从高到低分“置信带”（与带锚点分差 ≤ margin 的候选同带），仅在带内按已有 RRF 池名次升序重排（零额外推理；与 S26 全局线性融合 `α·norm(RRF)+(1−α)·norm(rerank)` 的本质区别：不混合分数尺度、不改 RRF 参数，只对低置信近似分做次序仲裁） | 离线在已存 12 题候选池/分数扫描 margin：0.08/0.10/0.11 均 15/20；**0.12 时 16/20、至少命中 12/12、全中 9/12、无已命中 gold 丢失**（H2 c0051 进 top5，Q2 c0021 仍未进），但 11/12 题 top5 顺序或成员变化（如 datasets 的 c0113→c0053、metrics c0062→c0138、H4 c0019→c0109）；0.13/0.15 虽 15/20 但 **Q1 已命中 c0021 被挤出**；0.18 降至 14/20 且丢 Q1 c0021；0.20 为 15/20 | 零额外计算；离线统计，未实现生产改动 | 增益完全依赖 **margin=0.12 单点**（±0.01 即结果翻转/丢 gold），边界过窄、属不稳定调参且改变 11/12 题 top5 成员/次序；在 dev 34 / heldout 上退化风险高，不冻结、不采用 |

- 候选 A/B/C 均未达到门槛 a–h 的全部要求；按门槛 h **不修改检索生产代码与默认配置**，保留阶段 F 默认配置。没有为“有改动”而改代码。
- G1 冻结后最终生效检索参数与代码位置：`config.yaml` 中 `retrieval.rerank.enabled=true`、`candidate_k=30`、`max_length=512`、`batch_size=8`、`rrf_k=60`；检索入口 `src/pipeline/qa_pipeline.py:220-329`（`QAPipeline.retrieve`）、查询扩展 `src/retrieval/query_expand.py:31-51`、重排适配/排序 `src/retrieval/reranker.py:20-126`、RRF `src/fusion/rank_fusion.py:12-60`、去重 `src/fusion/deduplicator.py:22-48`、索引文本 `src/retrieval/index_text.py:54-68`。以上均与阶段 F 完成提交一致，本阶段无检索/重排/配置改动。

## 4. G2：答案边界收口

### 4.1 修复 1：中文日期与英文月份表达的等价归一（`s29_eval19:P002:datasets`）

- **问题复现**：阶段 D/E 缓存回答首句含 `2018 年 12 月`，所引 `P002:c0041` 原文为 `the December 2018 dump`；旧数字校验只做字面数词匹配，`12` 在证据中无独立数字 `12`，触发整句删除并残留“它是……”残句；阶段 E 修复了删句后的 citations 残留，但句子仍被删。
- **通用修复**（`src/generation/citation_validator.py`）：
  - 新增 `_extract_dates()` 识别中文年月日/中文月日（`2018 年 12 月`、`2018 年 12 月 20 日`、`12 月`）、ISO 日期（`2018-12`、`2018-12-20`）与英文月份名（`December 2018`、`Dec. 2018`、`December 20, 2018`、`20 December 2018` 等），统一为 `(year, month, day)` 分量；长匹配优先，避免把 `December 2018` 拆成孤立 `2018`。
  - 新增 `_date_equivalent()`：只有**答案日期写出的分量在证据某个日期表达中全部等价存在**才算等价（如 `2018 年 12 月` = `December 2018`；`2018-12` = `December 2018`；答案只写 `2018 年` 可由 `December 2018` 支撑；答案写日 `20 日` 而证据只有 `December 2018` 则不支撑）。
  - 新增 `_mask_supported_dates()`：在 `_grounded_sentences()` 抽取数字/指标前，仅把已通过等价校验的日期表达遮盖；日期之外的普通数字仍走原有严格字面校验。**未放宽**数字/指标落地规则与引用存在性规则。
- **效果（离线回放）**：`s29_eval19:P002:datasets` 第一句与 `[vector:P002:c0041]` 保留，完整展示为 `该论文使用 2018 年 12 月的 Wikipedia dump 作为所有实验的非参数化知识源，将其分割成 100 字的块，总共 21M 文档，并构建 MIPS 索引 [vector:P002:c0041]。它是主要结果的索引，用于与 2016 年的 dump 进行比较，以展示知识更新 [vector:P002:c0085][vector:P002:c0086]。`；`evidence_ids` 与 `citations` 为 c0041、c0085、c0086（`citation_index` 1/2/3），无“删除未落在所引证据中的数字/指标”与删句警告，无残句或错位引用。
- **严格性正反测试**：`tests/test_phase_g_boundaries.py` 覆盖 8 组等价日期正例与 4 组不匹配/不完整日期反例（年/月/日不符、证据只有裸年份无月份表达、证据无日期）；普通未支撑数字测试（同句同时含合法日期与 `12 个数据集`、`12%`）仍整句删除并警告，确保不是全局豁免数字 `12`。

### 4.2 修复 2：指标定义类问题的证据不足边界（`s29_eval19:P002:metrics`）

- **问题复现**：问题为 `该论文中 Exact Match (EM) 评价指标的定义是什么？`；阶段 D/E 缓存回答承认证据只提到 Exact Match 分数但未定义该指标，旧校验仍标记 `answered` 且保留 1 条引用。
- **通用规则**（`src/generation/citation_validator.py`）：
  - 新增 `_metric_definition_terms(question)`：仅在问题同时具备（a）定义/含义/计算方式类问法（中文：定义、含义、怎么计算、如何计算、计算方式、公式、解释、指的是/是指、是什么等；英文：definition/define/meaning/explain 或 how is/are … computed/calculated/measured/defined 等）与（b）指标线索（`_METRIC` 词表命中或 `评价指标/指标/metric/measure` 等）时触发；返回问题中的目标指标词（无 `_METRIC` 命中时回退提取问题中非停用拉丁词）。普通“使用什么评价指标/有哪些指标/多少准确率”等非定义追问不会触发。
  - 新增 `_evidence_defines_metric(evidence_text, metric_terms)`：在最终所引证据文本中定位目标指标词，仅当指标词附近窗口内出现定义/计算/公式线索（如 `is defined as`、`computed/calculated/measured as`、`measures/computes`、`the percentage/fraction/proportion/ratio/number of`、`defined/formula/means/refers to`、`=`、`定义为/计算方法/占比/比例/百分比` 等）才认为证据给出了定义；只有指标名称出现（如 `report Exact Match (EM) scores`）视为未定义。
  - 在 `validate_citations()` 完成引用与数字校验后，若问题命中上述定义类指标追问且最终所引证据未给出定义/计算方式，则**降级为 `insufficient_evidence`**：正文替换为标准拒答 `根据当前检索证据，无法确定。`、清空 `citations`/`evidence_ids`、保留 `retrieval_results`，并追加警告 `METRIC_DEFINITION_MISSING_WARNING = 问题要求给出评价指标的定义，但所引证据未给出该指标的定义或计算方式`（附目标指标词）；`ValidationResult.ok=True`，不删改检索证据。
  - **未改 prompt**（`PROMPT_VERSION` 仍为 `qa-answer-v6-direct-citations`），无需失效缓存键或调用真实 API；规则为确定性校验逻辑。
- **效果（离线回放）**：`s29_eval19:P002:metrics` 由 `answered` 变为 `insufficient_evidence`（拒答 `根据当前检索证据，无法确定。`，0 引用；`warning_counts.metric_definition_missing=1`，`downgraded_to_refusal=true`，`validation.has_warning=true`）。
- **不退化为一律拒答的测试**：同问题的证据给出明确定义/计算方式（`is defined as ...`、`measures the fraction of ...`、`compute ... as ...`）时保持 `answered` 与原引用；`使用什么评价指标`/`What evaluation metrics are used...` 等非定义问法不触发；`RAG 的定义是什么？` 非指标定义问法不触发；并有 `_validation_summary` 计数测试确认诊断汇总识别新警告。
- **诊断汇总接入**：`src/evaluation/answer_diagnostic.py` 的 `_WARNING_MARKERS` 与 `_validation_summary.warning_counts` 新增 `metric_definition_missing`，`has_warning` 与 `downgraded_to_refusal` 可正确统计。

## 5. G2 离线回放与 G1/G2 对照

- 离线回放设计：将阶段 D 原始缓存 `storage/cache/llm_responses_phase_d_p002_flashx.json` 复制到独立路径 `storage/cache/llm_responses_phase_d_p002_flashx_replay_phase_g.json`（复制后 SHA-256 均为 `fae32aa806cf6839b3ef06e1e2fd290b76cdacf0d1d0977fd013611aa4bf1dd3`）；任务文件 `storage/logs/phase_g_replay_p002_tasks.json` 由 `--tasks-only` 生成，固定 P002 dev 12 题；所有输出写入新路径 `storage/logs/phase_g_replay_p002_*`。未修改/覆盖阶段 D/E/F 原始缓存与日志（回放后再次核对阶段 D 缓存 `fae32aa8...`、阶段 D diag `50eccb1f...`、阶段 D summary `5c41cc55...`、阶段 E diag `f6fc0141...`、阶段 E summary `7898a85d...` 均不变）。
- 回放命令：
  ```bash
  python scripts/eval_answer_diagnostic.py --offline-replay \
      --tasks storage/logs/phase_g_replay_p002_tasks.json \
      --output storage/logs/phase_g_replay_p002_diag.json \
      --cache-path storage/cache/llm_responses_phase_d_p002_flashx_replay_phase_g.json \
      --summary-path storage/logs/phase_g_replay_p002_summary.json \
      --attempts-log storage/logs/phase_g_replay_p002_attempts.json \
      --retrieval-log storage/logs/phase_g_replay_p002_retrieval.json
  ```
- 回放账本：`execution_mode=offline_cache_replay`、`live_api_calls_allowed=false`、`attempts_total=0`、`retries=0`、`model_successful_responses=0`、`cache_hits=12`、`stop_reason=completed`、`attempt_ledger_matches_records=true`；离线平均检索 26.14 s（rerank 25.71 s），12 题批处理窗口约 313.8 s（15:48:26→15:53:40 UTC）。
- 检索对照：G2 回放检索 top5 与阶段 E 回放逐题完全一致（未改检索）；gold@5 仍 15/20、至少命中 11/12、全中 8/12。
- 状态/引用对照（阶段 D 真实 API → 阶段 E 回放 → 阶段 G 回放）：

| 指标 | 阶段 D 真实 API | 阶段 E 离线回放 | 阶段 G 离线回放 |
| --- | ---: | ---: | ---: |
| total / answered / insufficient_evidence / error / pending | 12 / 11 / 1 / 0 / 0 | 12 / 12 / 0 / 0 / 0 | **12 / 11 / 1 / 0 / 0** |
| 有警告题数 | 3 | 2 | **2**（H4 间接引用裁剪；metrics 指标定义不足） |
| 降级拒答题数 | 1（H3 无效引用） | 0 | **1**（metrics 指标定义不足） |
| 删除句子总数 | 1 | 1 | **0** |
| 删除未落地数字/指标警告数 | 1 | 1 | **0** |
| 正文保留无效内联引用数 | 0 | 0 | **0** |
| `metric_definition_missing` 警告数 | — | — | **1** |
| s24 机械关键词覆盖（仅机械子串，非准确率） | 8/13 (0.6154) | 8/13 (0.6154) | 8/13 (0.6154) |

- G2 逐题回放对照（before=阶段 E 回放，after=阶段 G 回放）：

| task_id | before 状态 / 引用 | after 状态 / 引用 | 变化 |
| --- | --- | --- | --- |
| s24:Q1 | answered / c0015, c0057 | answered / c0015, c0057 | 无（正文与引用不变） |
| s24:Q2 | answered / c0023, c0025, c0032 | answered / c0023, c0025, c0032 | 无 |
| s24:Q3 | answered / c0045 | answered / c0045 | 无 |
| s24:Q4 | answered / c0062, c0093 | answered / c0062, c0093 | 无 |
| s24:Q5 | answered / c0058 | answered / c0058 | 无 |
| s29_heldout:H1 | answered / c0046 | answered / c0046 | 无 |
| s29_heldout:H2 | answered / c0065, c0093 | answered / c0065, c0093 | 无 |
| s29_heldout:H3 | answered / c0063 | answered / c0063 | **阶段 E 修复保持**（原 `[vector:...]` 包装仍被接受，无警告） |
| s29_heldout:H4 | answered / c0066, c0065（裁剪 c0089 警告） | answered / c0066, c0065（裁剪 c0089 警告） | **阶段 E 修复保持**（正文/引用/evidence_ids 一致） |
| s29_heldout:H5 | answered / c0080 | answered / c0080 | 无 |
| s29_eval19:P002:datasets | answered / c0085, c0086（首句与 c0041 被删） | **answered / c0041, c0085, c0086**（首句保留，无警告） | **修复 1**：日期等价归一恢复首句与 c0041 引用 |
| s29_eval19:P002:metrics | answered / c0045 | **insufficient_evidence / 0 引用**（拒答；metric_definition_missing 警告） | **修复 2**：证据未定义指标，降级拒答 |

- 离线回放无法验证的项（明确标注）：本次 12 题全部命中阶段 D 缓存并完成离线校验重算，无缓存未命中题；但**未调用真实 LLM API、未重跑在线问答**，因此不能验证（a）模型在新规则下的生成侧行为（尤其 metrics 由校验层降级，若在线重新生成模型是否自行拒答或给出不同表述未知）；（b）新缓存键/新问题下的在线响应；（c）人工答案正确性（全部 12 题 `requires_human_review=true`、`eval/gold.json` 仍 `verified=false`）。机械关键词覆盖仅作辅助，不代表准确率。

## 6. dev 34 题与 heldout 14 题最终检索结果

由于 G1 按门槛 h 未采用任何候选、检索代码/配置与阶段 F 默认冻结一致，以下为最终配置下的实际运行结果（非候选调参）：

| 集合 | 题数 | gold@5 命中 | 至少命中题 | 全中题 | 平均检索 / rerank | 与基线核对 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| P002 dev（固定 12 题） | 12 | 15/20 | 11/12 | 8/12 | 26.91 s / 26.27 s（bench） | 12/12 top5 与阶段 F 完全一致 |
| dev 全量（`--scope dev`，§2 同一最终配置） | 34 | **32/42** | **28/34** | **25/34** | **27.48 s / 27.05 s** | 34/34 题 top5 与阶段 A 串行基线逐题一致（无差异）；较阶段 F P002 基线无变化 |
| heldout 14 题（方案冻结后一次最终运行） | 14 | **14/14** | **14/14** | **14/14** | **27.36 s / 26.93 s** | 与阶段 A 基线一致（14/14），未出现退化 |

- dev 34 缺失 gold 分布（与阶段 A 基线一致）：P002 12 题的 Q1 c0032/c0028、Q2 c0021、Q4 c0055、H2 c0051；另有 `s29_eval19:P010:datasets`（P010:c0145）、`P011:metrics`（c0056）、`P013:metrics`（c0082）、`P018:datasets`（c0054）、`P018:metrics`（c0074）未进 top5。heldout 14 题全部 gold 均在 top5（含 P011–P019 各题）。
- 逐题 12 题最终 top5/分层诊断见 §2.2；heldout 数据集逐题明细存本地忽略文件 `storage/logs/phase_g_diag_heldout14_final.json`。
- 说明：dev 34 与 heldout 14 为离线检索对照（MockLLM 路径，不生成答案），不能称为在线准确率；耗时受本机负载影响约 ±8%。

## 7. 测试、修改文件与代码位置

- 新增/更新代码：
  - `src/generation/citation_validator.py`：新增 `METRIC_DEFINITION_MISSING_WARNING`（L52）、日期正则与 `_extract_dates`（L175）、`_date_equivalent`、`_mask_supported_dates`（L252）、`_metric_definition_terms`（L271）、`_evidence_defines_metric`（L300）；`_grounded_sentences` 数字抽取使用等价日期遮盖（L608）；`validate_citations` 末尾加入指标定义不足降级（L735-756）。
  - `src/evaluation/answer_diagnostic.py`：`_WARNING_MARKERS` 增补指标定义警告（L82），`_validation_summary.warning_counts` 新增 `metric_definition_missing`（L407-409）。
  - `scripts/diagnose_phase_g_retrieval.py`：新增阶段 G 分层诊断脚本（`diagnose_question` L103、`main` L247；参数 `--scope p002_dev|dev|heldout|all`、`--label`、`--output`；支持离线分层统计与逐题明细，不调用真实 LLM）。
  - `tests/test_phase_g_boundaries.py`：新增 9 个测试函数、共 **23** 项参数化用例（等价日期正例、错日期反例、普通未支撑数字仍拦截、metrics 定义不足降级、有定义不降级、非定义指标问题不降级、非指标定义不降级、诊断警告计数）。
  - `tests/test_phase_e_citation_boundaries.py`：`test_deleted_sentence_removes_its_citations_and_evidence_ids` 的样例答案由“2018 年 12 月”（现按等价日期保留）改为不匹配的“2018 年 11 月”，保留对“删除句子后 citations/evidence_ids 同步清理”这一行为的回归覆盖；断言相应改为 `2018 年 11 月` 不在正文。其余 11 项不改。
- 定向测试：`tests/test_phase_g_boundaries.py`、`tests/test_phase_e_citation_boundaries.py`、`tests/test_s29_citation_pruning.py`、`tests/test_bare_number_atoms.py`、`tests/test_inline_citations.py`、`tests/test_evidence_boundary.py`、`tests/test_optimization.py`、`tests/test_answer_diagnostic.py` → **88 passed**（退出码 0，约 9 s）。
- 全量测试：`E:/anaconda/python.exe -m pytest`（日志 `storage/logs/phase_g_final_pytest.log`）→ **528 passed, 0 failed, 0 skipped, 0 errors（89.53 s）**（阶段 F 基线 505 + 本阶段新增 23；测试不访问网络、不调用真实 LLM）。
- 修改文件清单：
  - `src/generation/citation_validator.py`
  - `src/evaluation/answer_diagnostic.py`
  - `scripts/diagnose_phase_g_retrieval.py`（新增）
  - `tests/test_phase_g_boundaries.py`（新增）
  - `tests/test_phase_e_citation_boundaries.py`（更新 1 项旧边界断言）
  - `docs/OPT_PHASE_G_REPORT.md`（本报告）、`docs/OPT_LOG.md`（阶段 G 记录）
- 未修改：`config.yaml`、`src/config/settings.py`、`src/pipeline/qa_pipeline.py`、`src/retrieval/*`、`src/fusion/*`、`src/generation/prompt_builder.py`、`eval/gold.json`、`eval/splits.json`、语料/切块/索引/模型权重、阶段 D/E/F 原始缓存与日志、`.env`；未新增依赖。

## 8. 未解决问题、遗留项与 NOT_RUN

### 8.1 本轮已经解决的问题

- `s29_eval19:P002:datasets` 中文日期 `2018 年 12 月` 与证据 `December 2018` 的等价归一口径：不再因字面 `12` 缺失误删首句，恢复首句与 c0041 引用，无残句/错位引用；普通未支撑数字/百分比仍严格拦截。
- `s29_eval19:P002:metrics` 证据仅出现指标名称、未给定义/计算方式时，按通用校验规则降级为 `insufficient_evidence` 拒答并清空引用；有明确定义/计算的指标定义题、非定义指标问法、非指标定义问法均不误伤；新增诊断警告计数。
- 阶段 E 的声明引用包装兼容、裁剪后 citations/evidence_ids 同步修复在 12 题离线回放中保持（H3/H4 不回退）。
- 完成 G1 基线复现（15/20、11/12、8/12、12 题 top5 与阶段 F 完全一致）、12 题完整分层诊断、3 个通用候选的受控筛选与拒绝记录；确认缺失 gold 全部在候选池内、丢在 rerank 层，未做无依据或重复已否定方向的改动。

### 8.2 仍未解决的问题

- **检索 recall 未提升**：G1 无候选同时满足全部门槛，按门槛 h 保留阶段 F 默认检索配置；固定 12 题 gold@5 仍 15/20、至少命中 11/12、全中 8/12；缺失 gold 仍为 Q1 c0032/c0028、Q2 c0021、Q4 c0055、H2 c0051（均在 rerank 层丢失）。dev 34 仍 32/42，heldout 14 仍 14/14。
- **rerank 语义打分瓶颈**：Q4 c0055（0.1087 对门槛 0.8484）、Q1 c0032/c0028、Q2 c0021、H2 c0051 的分数/名次问题未根本解决；候选 A/C 均因掉已命中 gold 或边界过窄被拒，候选 B 受 H2 无效与延迟超门槛限制。
- **metrics 题仅在校验层降级**：离线回放基于阶段 D 旧回答，未调用真实 API 验证模型在新规则/提示下的生成侧行为；若未来在线重新生成，模型表述可能与旧缓存不同；当前 prompt 未改、`PROMPT_VERSION` 未升。
- **gold 仍全部未人工验证**：`eval/gold.json` 48 题 `verified=false`；本阶段结论仅为离线检索对照与缓存回放，不是人工确认的答案质量结论或在线准确率。
- **答案质量边界仍有其他遗留**（历史记录、本轮未扩大范围）：如 s24:Q4 FEVER 指标归属/Label Acc. 表述、H2 指标清单、Q2 机械关键词覆盖低（仅机械子串统计）等仍需人工核对；阶段 F 的 LLM 模型延迟（平均约 65 s）与 120 s 非通用 SLA 问题仍在。
- **dev/heldout 数据集局限**：heldout 14 题规模小于 30 题目标（缺少 16 题新题），且泄漏扫描显示部分旧题已归 dev；19 篇自动 gold 的 P010/P018 datasets 自动 gold 块不含题面实体名等问题属评测集构造问题，非本轮检索/切块缺陷。

### 8.3 留到阶段 H 的问题

- `default_mode=hybrid_kg` 与 Hybrid+KG 默认路径；
- Neo4j 集成/连接与图谱端到端（本阶段未连接/启动/导入 Neo4j）；
- 真实 API 超时验收（在线超时/成功率/120 s 超时表现）；
- gold 人工验证（48 题 `verified=false`，人工 verdict 未填）；
- 最终 48 题验收（dev 34 + heldout 14 全量人工/在线验收，以及补齐 heldout 题数至目标）。

### 8.4 NOT_RUN

- 未调用真实 LLM API、未重跑在线问答、未重跑阶段 D 在线评测；未修改/覆盖阶段 D/E/F 缓存与日志。
- 未修改语料/切块/索引/gold/权重/prompt/config 默认值；未新增检索候选生产改动（候选 A/C 仅离线筛选、候选 B 仅 smoke）。
- 未连接 Neo4j、未运行 `hybrid_kg`/图谱端到端；未运行真实生产服务/压测；未做人工 gold verdict；未对 dev 34/heldout 14 生成答案（仅离线检索对照）。
- 候选 B 未跑全量 12 题（在 2 题 smoke 即因 H2 无效与延迟不满足门槛拒绝）；候选 A/C 未进入生产实现与端到端 rerank 计时运行（离线复用已存候选池/重排分数筛选后拒绝）。
