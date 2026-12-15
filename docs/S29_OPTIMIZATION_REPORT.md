# S29：离线检索诊断、过引用修复与批处理韧性

分支：`exp/s29-citation-and-rerank`（自 `main@69244a6` 拉出）。
`main` / `origin/main` 全程未改；本轮未修改 `models/` 权重、语料、切块与索引。

## 结论摘要

| 阶段 | 结果 | 是否保留改动 |
| --- | --- | --- |
| 0 基线 | 改动前 389 passed；加载 15.6–16.6 s；单题检索 25.4–38.4 s；P002 五题真实生成 4 成功（Q1/Q2/Q3/Q5）、Q4 仍被 429 阻断 | 仅记录 |
| 1 离线检索 A/B | 开发集无任何方案提升 gold 数或事实点：V0/V2 9/13、12/13，V1 掉到 11/13；词法融合也无净增益；截断不是 c0055 原因 | **无生产改动**（仅诊断结论） |
| 2 过引用修复 | Q1 真实回答首句的 c0021 过引用被剥离且句子保留；新增 6 项回归测试 | `fix(generation)` |
| 3 429 与批处理 | 可恢复批处理、请求预算、串行限制、429 熔断、失败分类；新增 9 项测试 | `feat(pipeline)` |
| 4 正式验收 | 低峰续跑后 Q1–Q5 全部 answered；人工核对正确，Q2 一处措辞 minor；结论 `PASS_WITH_MINOR`（见 §4） | — |
| 5 扩展测试 | P002 10 题离线 13/18 top5；19 篇 38 题离线 gold 检索 33/38 (86.8%) top5、36/38 (94.7%) top30；真实多篇生成受 429 阻断 | — |

改动后全量测试：**404 passed, 0 failed**（原 389 + 新增 6 + 新增 9；`test_inline_citations` 的提示词版本断言随 v6 更新）。

---

## 0. 阶段 0：锁定基线

### 0.1 测试与耗时

- `E:/anaconda/python.exe -m pytest -q`：改动前 **389 passed**；阶段 2/3 完成后 **404 passed**。
- 本机（CPU，8 线程）`build_runtime()` 加载 BGE-M3 + bge-reranker-v2-m3 + 复用索引（3369 块）：**15.63–16.56 s**。
- P002 单题检索耗时（hybrid、扩展查询、candidate_k=30、rerank top5）：

| 题 | Q1 | Q2 | Q3 | Q4 | Q5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 检索耗时 (s) | 38.42 | 29.35 | 25.69 | 25.39 | 27.04 |

### 0.2 S28 五题真实端到端基线

统一条件：P002、hybrid、top_k=5、`temperature=0`、`max_tokens=8000`、v5 提示词（阶段 2 之前）。
Q1/Q2/Q5 来自 S28 试跑缓存（`storage/cache/s28_e2e_pilot_responses.json`，未记录 attempts/429）；
Q3/Q4 用当前 main 基线代码、独立空缓存 `storage/cache/s29_stage0_q34.json` 串行补齐（题间隔 600 s，最多一次机会，遇 429 即停）。

| 题 | 状态 | 真实调用 attempts | 429 次数 | 缓存命中 | 耗时 | 引用 | 人工核对 |
| --- | --- | ---: | ---: | --- | --- | --- | --- |
| Q1 | answered | 未记录（S28 试跑） | 未记录 | 否 | — | c0015, c0021 | 正确；首句对 c0021 过引用（阶段 2 修复） |
| Q2 | answered | 未记录（S28 试跑） | 未记录 | 否 | — | c0022, c0032, c0023, c0016, c0025 | 正确 |
| Q3 | answered | 1 | 0 | 否 | 64.8 s（LLM 21.4 s） | c0045 | 正确：NQ/TQA/WQ/CT |
| Q4 | error (`rate_limited`) | 4 | 4 | 否 | 109.1 s（LLM 70.8 s） | — | 未生成；检索 top5 已有 c0045，缺 c0055 |
| Q5 | answered | 未记录（S28 试跑） | 未记录 | 否 | — | c0058 | 正确：11.8% |

**基线判定**：4 题成功、1 题（Q4）受服务端限流阻断；**不能当作完整五题质量对比基线**，只能在 Q1/Q2/Q3/Q5 上做对照。
Q4 的 429 是服务端限流（HTTP 429，无 Retry-After），不是认证/模型/检索错误。

---

## 1. 阶段 1：离线检索诊断与 A/B（不调用 LLM）

开发集：`data/evaluation/s24_gold.json` 5 题（Q1–Q5）。
held-out：5 题，取开发集未覆盖的 P002 章节，**只在开发集结论确定后用于验证**：

| id | 问题 | gold chunk | gold facts |
| --- | --- | --- | --- |
| H1 | RAG 在摘要式问答任务上使用哪个数据集？ | P002:c0046 | MSMARCO, NLG |
| H2 | RAG 在 Jeopardy 问题生成任务上使用什么评价指标？ | P002:c0051 | Q-BLEU-1, SQuAD-tuned |
| H3 | RAG-Sequence 在 Open MS-MARCO NLG 上比 BART 高出多少？ | P002:c0063 | 2.6 Bleu, 2.6 Rouge-L |
| H4 | 人工评估中 BART 比 RAG 更事实性的比例是多少？ | P002:c0066 | 7.1%, 42.7%, 17% |
| H5 | RAG 在 FEVER 的 2-way 分类上准确率与 RoBERTa 模型相差多少？ | P002:c0080 | 2.7% |

### 1.1 Q4 的 c0055 掉在哪一层

| 块 | vector@30 | BM25@30 | RRF 池排名 | rerank 排名 | rerank 分数 |
| --- | --- | --- | ---: | ---: | ---: |
| c0045（gold，EM） | 4 | 1 | 2 | 5 | 0.8484 |
| c0055（gold，label accuracy） | 未进（S26 vector@200 为 32） | 4 | 23 | 30 | 0.1087 |

结论：c0055 在 **召回层已进候选池**（BM25 第 4），掉在 **重排层**（0.1087 对 top5 最低 0.8484）。
消费侧：`c0093` 结果表题注同时列 Exact Match / Label Accuracy，Q4 事实点仍可 3/3，但定义句 c0055 不进 top5。

### 1.2 Q1 缺失核对（c0032 / c0028）

- `P002:c0032`（Generator: BART，含 BART-large 与 concatenate 句）：在 RRF 池第 2（vector 3 / BM25 5），rerank 第 15，属重排层掉出。
- `P002:c0028`（102 字符，原文 `The retrieval component ... based on DPR [26]. DPR follows a bi-encoder architecture:`）：
  `indexable=False`，父块 `P002:p0010`，章节 `2 Methods > 2.2 Retriever: DPR`。
  根因是 `min_indexable_chars=180`（短正文不建索引）；未改切块/索引阈值（改动需独立提交 + 重建索引，本轮不做）。

### 1.3 重排输入形式 A/B

同一候选池（`candidate_k=30`、扩展查询、RRF k=60），仅改重排输入文本：

- V0 现行：完整章节路径 + 表格题注（若有）+ 子块正文；
- V1 仅正文：只要 `content`；
- V2 末级章节标题：只保留章节路径最后一段 + 题注 + 正文。

| 变体 | 开发集 gold Recall@5 | 开发集事实点 | 开发集 MRR | held-out gold Recall@5 | held-out 事实点 | held-out MRR |
| --- | --- | --- | ---: | --- | --- | ---: |
| V0 现行 | **9/13** | **12/13** | 0.7400 | 4/5 | 9/10 | 0.8333 |
| V1 仅正文 | 9/13 | 11/13 | 0.8000 | 4/5 | 9/10 | 0.6792 |
| V2 末级标题 | 9/13 | 12/13 | 0.7400 | 5/5 | 10/10 | 0.8500 |

- V1 开发集事实点掉 1（Q4 的 c0093 表离开 top5，3/3→2/3），**拒绝**。
- V2 开发集无任何提升（C0055 仅 30→29；Q2 的 c0032 5→7），虽 held-out 全部命中，仍不满足通过条件，**不保留**。
- 重排单题耗时 16.7–30.0 s，V2 与 V0 同量级，延迟不是拒绝原因。

### 1.4 重排分数 + 轻量词法特征融合（开发集调参）

词法特征：`bm25_norm`（池内 BM25 分数归一化）、`overlap`（查询词在正文中的覆盖率）。
在开发集上扫 `w ∈ {0.05,0.1,0.15,0.2,0.3,0.5}`，再在 held-out 验证：

- BM25 融合：开发集 gold 不升，w≥0.3 时 9/13→8/13，MRR 下降；拒绝。
- overlap 融合：w=0.1 时开发集 MRR 0.7400→0.7667，但 gold 仍 9/13、事实点仍 12/13；held-out 无变化（4/5、9/10）。
- V2+overlap w=0.15：开发集 MRR 0.7667，held-out 5/5、10/10；但开发集 gold/facts 无提升，仍是调参后“看起来更聪明”，按门槛不保留。

### 1.5 截断/窗口与查询构造（Q4 c0055）

- token 数：扩展查询 33 tokens + c0055 重排输入 134 tokens = 167 < 512，**未被截断**；
  `max_length=512` 与 `256` 分数完全相同（0.10865）。
- 窗口：head 300 字符 0.03786、tail 300 字符 0.00571、tail 200 字符 0.00980；
  四句单独打分 0.0158 / 0.0002 / 0.0006 / 0.2263（max-pool 0.2263，仍远低于 top5 的 0.8484）。
  结论：不是截断丢句，也不是末句缺失，是 reranker 对“定义句”语义打分低。
- 查询构造（同池只换重排查询）：`开放域问答 FEVER 评价指标` c0055 排 28；加 `Exact Match label accuracy` 后排 10（c0045 第 1），仍不进 top5。S26 已测的 metric/原问/扩展/子查询变体为 11–33 名，且原问重排会伤 Q1/Q2（7/13）；不重复采用。

### 1.6 阶段 1 结论

**没有方案达到通过条件**（开发集 gold 事实点或 c0055 进 top5），按约束回滚：生产检索/重排/词表/切块/索引**零改动**，仅保留诊断记录。

---

## 2. 阶段 2：修复同句过引用与校验边界

### 2.1 问题

S28 真实 Q1 回答（已保存）首句：

> RAG 使用 Dense Passage Retriever (DPR) 作为检索器，使用 BART 作为生成器 `[vector:P002:c0015][vector:P002:c0021]`。

`c0015` 原文含 DPR/BART；`c0021` 只讲 retriever/generator 组件（`p_eta`/`p_theta`），没有点出 DPR/BART，属于**相关但非直接支撑**。

### 2.2 修复（只删引用标记，不删句子）

`src/generation/citation_validator.py`：

- 同句并列多个内联 id 时，从句子抽取关键锚点（大写缩写如 DPR/BART、连字符专名如 RAG-Sequence、首字母大写短语如 Dense Passage Retriever、数字/指标），并排除问句本身已含的主题词（如 RAG）。
- 每个被引 id 必须至少命中一个锚点；否则从该句剥离其引用标记并记 warning `移除仅主题相关、未直接支撑该句的引用: ...`。
- 单 id、无锚点、或所有 id 都不命中锚点时不拆（宁可漏判不误杀），兼容合理改写、跨块综合引用、旧式无内联引用回答。

`src/generation/prompt_builder.py`：`PROMPT_VERSION` v5→`qa-answer-v6-direct-citations`，新增“同句并列引用时每个 id 都必须直接包含该句关键事实”的约束。

### 2.3 验证

- 新增 `tests/test_s29_citation_pruning.py`（6 项）：真实 Q1 回答回放（首句 c0021 被移除、DPR/BART 与后两句保留、warning 存在）、跨块综合两 id 均保留、无锚点改写不拆、单 id 不拆、同括号多 id 只留直接 id、旧式回答走全局并集。
- `tests/test_inline_citations.py` 更新提示词版本断言为 v6。
- 全量测试 404 passed。
- 真实模型小样本复验：见 §4 的 Q1（v6 + 空缓存）。

---

## 3. 阶段 3：429 与批量运行韧性

### 3.1 实现

- `src/pipeline/batch_runner.py` + `scripts/run_batch_qa.py`：
  - 每题结果**原子写回**结果文件；续跑时已完成（answered / insufficient_evidence）题目跳过，只重跑失败或未完成题，结果按 task_id 覆盖，不重复打包。
  - `batch.max_requests_per_run` 限制单次运行累计的模型 HTTP 尝试次数（按题累加；单题内仍受 `llm.max_retries` 限制，预算在题间检查；不会无限重试）。
  - `batch.max_consecutive_rate_limited`：连续 N 题 429 立即停止本次运行（默认 1）。
  - `batch.max_concurrency`：只允许 1，配置 >1 加载即报错，runner 也会拒绝。
  - `batch.interval_seconds`：题间隔配置化；超时/重试/退避继续由 llm 配置控制。
  - 失败类别：`server_rate_limited` / `server_timeout` / `model_empty_response` / `model_truncated` / `model_response_invalid` / `server_error` / `network_error` / `auth_failed` / `not_configured` / `retrieval_or_unknown` / `runner_exception`；成功为 `none`。`failure_reason` 经 `scrub()` 脱敏。
  - `storage/batch/*` 已加入 `.gitignore`。
- 差异说明：预算按题间检查，单题最多可消耗 `1 + llm.max_retries` 次请求，因此单次运行可能比 `max_requests_per_run` 最多多出“最后一题的剩余尝试”，但不影响“禁止无限重试”的目标。

### 3.2 Mock 验证（`tests/test_batch_runner.py`，9 项）

- 续跑跳过成功题、只重跑失败题；成功题 `finished_at` 未被覆盖；结果文件始终为合法 JSON。
- 预算 2 时只跑前 2 题，第 3 题保持未处理；续跑只跑第 3 题。
- 429 / timeout / empty_response 分别归入 `server_rate_limited` / `server_timeout` / `model_empty_response`。
- 中途抛异常时保留已成功题，异常原因脱敏（`sk-***`），后续题继续并可恢复。
- 题间隔生效、并发 >1 拒绝、题干不一致拒绝混写、重复 task_id 拒绝。
- 真实 Pipeline + 429 集成测试：首次 429 后缓存条目数 0（失败不污染缓存），续跑成功后才写入 1 条。

---

## 4. 阶段 4：P002 五题正式验收

执行方式：`scripts/run_batch_qa.py --tasks data/evaluation/s29_stage4_tasks.json --cache-path storage/cache/s29_stage4_empty.json --output storage/batch/s29_stage4.json --max-requests 12/8 --interval 60/300/300 --max-consecutive-rate-limited 1`。
独立空缓存、串行、v6 提示词；结果逐题落盘 `storage/batch/s29_stage4.json`，成功题自动跳过、失败/未完成题原地续跑。
先后三轮：① 首轮（19:19–19:26，间隔 60 s）Q1 成功、Q2 触发 429 熔断；② 第二轮（20:06–20:21，间隔 300 s）Q2/Q3 成功、Q4 4×429 熔断；③ 第三轮（22:22–22:32，间隔 300 s，预算 8）Q4/Q5 成功、`stop_reason=completed`。

| 题 | 状态 | 失败类别 | 累计 attempts | 其中 429 | 其中 timeout | 缓存命中 | 最终耗时 | 人工核对 |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| Q1 | answered（第①轮） | none | 4 | 3 | 0 | 否 | 151.0 s（LLM 119.7 s） | 正确：DPR/BART 引 c0015；第二句引 c0057 与原文一致；**无 c0021 过引用** |
| Q2 | answered（第②轮） | none | 2 | 1 | 0 | 否 | 89.7 s（LLM 53.1 s） | 核心正确：潜在变量 z（c0022）、top-K 检索（c0023/c0025）、x 与 z 拼接（c0032）、RAG-Sequence/RAG-Token（c0022+c0023/c0025）均逐句直接支撑；**minor**：末句“对这些分布进行求平均”是原文 marginalized 的松散改写（实为按检索概率边缘化/加权求和），无凭空数字 |
| Q3 | answered（第②轮） | none | 2 | 1 | 0 | 否 | 59.5 s（LLM 23.2 s） | 正确：NQ/TQA/WQ/CT 四个数据集与 c0045、c0044、c0019 直接对应；无过引用（仅句末缺句号） |
| Q4 | answered（第③轮） | none | 4 | 2 | 1 | 否 | 226.2 s（LLM 189.4 s） | 正确：开放域 QA 引 c0045（report Exact Match (EM) scores）；表 c0093 中 NQ/TQA/WQ/CT 指标为 Exact Match；FEVER 的 Label Accuracy 由 c0093 表头（FVR-3/FVR-2，表题注指明 FEVER）支撑；无数字超出证据；c0062 作为冗余表被校验剥离，不影响支撑 |
| Q5 | answered（第③轮） | none | 1 | 0 | 0 | 否 | 55.3 s（LLM 16.0 s） | 正确：11.8% 与 c0058 原文 “achieving 11.8% accuracy in such cases for NQ” 逐字对应；仅句末缺句号 |

- 第③轮批次：processed = [Q4, Q5]、skipped = [Q1, Q2, Q3]、attempts_used = 5、stop_reason = `completed`、pending = []；Q4 尝试时间线：attempt1 timeout（22:24:30）→ attempt2 429（22:24:40）→ attempt3 429（22:25:00）→ attempt4 成功；Q5 首次成功。
- 缓存最终 5 条成功响应（Q1–Q5），失败未污染缓存；各题 `cache_hit=false`（跳过题未重调）。
- 阶段 4 三轮正式批次累计：21 attempts（14×429、2×timeout、5 次成功），其中第①轮 8（6×429+1×timeout）、第②轮 8（6×429）、第③轮 5（2×429+1×timeout）。阶段 0 补齐的 Q3/Q4 另有 5 attempts（Q3 1 次成功；Q4 4×429）。

**验收结论：`PASS_WITH_MINOR`。** Q1–Q5 全部 answered、无 pending；answered 题目核心事实正确，引用逐句有直接证据支撑，无未支撑数字/指标与新增过引用；已知 minor 为 Q2 末句“求平均”措辞及 Q3/Q5 句末缺句号；全量测试 404 passed。按门槛允许快进合入 main 并同步 `exp/s24-retrieval-baseline`。

---

## 5. 阶段 5：扩展测试

### 5.1 P002 10 题离线检索（开发集 5 + held-out 5）

使用生产 V0 重排输入（本轮无改动），指标口径同 §1：

| 集合 | 题数 | gold Recall@5 | 事实点覆盖 | MRR@5 | 均耗时 |
| --- | ---: | --- | --- | ---: | ---: |
| 开发集 | 5 | 9/13 (69.2%) | 12/13 (92.3%) | 0.7400 | 25–38 s（阶段 0 计时） |
| held-out | 5 | 4/5 (80.0%) | 9/10 (90.0%) | 0.8333 | 重排约 24–30 s |
| 合计 | 10 | 13/18 (72.2%) | 21/23 (91.3%) | 0.7867 | — |

### 5.2 19 篇全量离线 gold 检索评估（不调用 LLM）

口径：每篇论文从 `data/extraction` 的 datasets / metrics 各取 1 个带 `evidence.quote` 且能定位到索引块的条目，
用实体名构造问题（如「该论文中 Exact Match (EM) 评价指标的定义是什么？」），按 `paper_id` 过滤、hybrid + rerank、
返回 top30（与生产 `candidate_k=30` 同序）；gold = 含该 quote 的索引块（每篇每字段 1 题，共 38 题）。

已跑完 38 题（`data/evaluation/s29_eval19_v2.json`；`build_runtime` 16.53 s；单题 14.3–51.3 s，均 33.8 s）：

| 字段 | 题数 | gold Recall@5 | in_top30 | MRR@5 | 均耗时 |
| --- | ---: | --- | --- | ---: | ---: |
| datasets | 19 | 17/19 (89.5%) | 17/19 (89.5%) | 0.6667 | 30.9 s |
| metrics | 19 | 16/19 (84.2%) | 19/19 (100%) | 0.6422 | 36.7 s |
| 合计 | 38 | **33/38 (86.8%)** | **36/38 (94.7%)** | **0.6544** | 33.8 s |

未进 top5 的 5 题（4 篇论文）：

| 论文 | 字段 | gold 块 | gold 排名 | 说明 |
| --- | --- | --- | ---: | --- |
| P010 | datasets（MMLU） | c0145 | 未进 top30 | 召回层缺失；top5 为 c0291/c0247/c0246/c0143/c0245 |
| P011 | metrics（Accuracy） | c0056 | 7 | 召回进池，重排掉出 |
| P013 | metrics（裁判准确率 accuracy） | c0082 | 29 | 召回进池，重排掉出 |
| P018 | datasets（CRAG 数据划分） | c0054 | 未进 top30 | 召回层缺失 |
| P018 | metrics（Accuracy（accurate 比例）） | c0074 | 8 | 召回进池，重排掉出 |

每篇两题都进 top5 的论文 15/19；P010、P011、P013、P018 至少一题未命中。
口径局限：自动 gold 仅覆盖“实体名型问题”（问某数据集/指标的作用或定义），不等同于人工 19 篇 QA gold，不能替代人工评估。

### 5.3 分层真实生成

**未执行**：阶段 4 早先被 429 反复阻断期间未启动；后续低峰续跑只补跑 P002 的 Q4/Q5，未扩大规模做 5 篇 × 2 题真实生成，不伪造多篇生成结论。

---

## 6. 未解决与后续

1. Q4 的 c0055 属于 reranker 语义打分瓶颈（定义句 0.1087，末句 0.2263，top5 最低 0.8484），切 block / 新建指标子句索引才可能解，需重建索引，超出本轮；
2. 服务端 429 仍需靠低峰时段与跨轮重试规避（阶段 4 三轮累计 21 attempts 中 14×429、2×timeout，Q4 单题 226.2 s 才成功），批量真实生成仍不宜扩大；
3. 19 篇自动 gold 仅覆盖实体名型问题，不能替代人工 19 篇 QA gold；未命中 5 题中 2 题（P010 MMLU、P018 CRAG 数据划分）未进 top30（召回层），3 题（P011/P013/P018 metrics）进 top30 但重排掉出 top5；
4. Q1 的 c0028（102 字符）仍因 180 字符门槛不进索引，短正文门槛调整需独立提交并重建索引；
5. Q2 末句“对这些分布进行求平均”对原文 “marginalized” 属措辞 minor（应为边缘化/加权求和），Q3/Q5 句末缺句号；不影响事实与引用验收，后续提示词/质量任务可收紧。
