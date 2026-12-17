# 阶段 D 验收报告：P002 固定 12 题端到端真实问答诊断

日期：2026-12-17。分支：`opt/phase-d`，起点 `3163e19a791dd50352512065ed06d3989d877e70`（父分支 `codex实施上文里阶段123的优化`）。
代码/测试提交：`c465357`（诊断入口与纯函数汇总）、`b4946a1`（离线测试）；本报告与 `docs/OPT_LOG.md` 随最终文档提交入库。
**状态：PASS_WITH_WARNINGS**（固定 12 题完整跑完：11 answered / 1 insufficient / 0 error / 0 pending；无 429；存在 2 次 timeout、1 次 truncated 重试及若干答案/引用警告，详见下文）。

约束确认：未修改问答核心链路、prompt 版本/内容、引用校验规则、检索模式/reranker/embedding/top_k/并行策略、`config.yaml` 默认值、模型权重、gold 数据、语料、切块产物、向量索引、阶段 C `data/graph/v2/_shadow` 与图谱报告；未安装/启动/连接/导入 Neo4j；未运行 `hybrid_kg`（默认配置为 `hybrid_kg`，本阶段任务显式指定 `mode="hybrid"`）；未提交 `.env`、API key、缓存、日志、原始回答或临时脚本；未提交 `docs/CONVERSATION_SUMMARY.md`（保持未跟踪）；未把诊断结果称为正式答案准确率；`eval/gold.json` 48 题（P002 dev 12 题）仍全部 `verified=false`。

## 1. 完成情况总览

| 项目 | 内容 | 结果 |
| --- | --- | --- |
| 固定样本 | `eval/gold.json` 中 `paper_id=P002`、`split=dev`，保持原文件顺序 | 恰好 **12** 题，无 heldout，任务字段 `task_id/question/paper_id/mode=hybrid/top_k=5` |
| 模型切换 | 原 `.env` 模型 `glm-4.7-flash` 连续 429；按用户修改切换为 `glm-4.7-flashx` | 切换后 12 题 0 次 429；旧模型失败日志保留作环境限制证据 |
| 连接/限流探测 | `glm-4.7-flashx` 轻量请求 2 次 | 2/2 OK（30.4 s、5.4 s），0 429 / 0 timeout |
| 完整链路 smoke test | 1 道完整 `QAPipeline`（s24:Q1，hybrid/top_k=5/P002，超时临时 120 s，独立 smoke 缓存） | `answered`，86.38 s（检索 29.86 s 含 rerank 29.07 s；LLM 56.51 s，1 attempt），2 条引用，无校验警告 |
| 正式 12 题运行 | 串行、60 s 间隔、独立输出与缓存文件、`--timeout-seconds 120` | **12/12 完成**：11 answered、1 insufficient_evidence、0 error、0 pending；`stop_reason=completed` |
| 请求账本 | 真实模型尝试 15 次（12 ok、2 timeout、1 truncated、0 429） | 3 次重试全部集中在 s24:Q4（timeout→truncated→timeout→ok）；缓存命中 0 |
| 离线测试 | 新增 12 项离线测试（固定样本/汇总/观测包装/路径忽略） | 全量 `python -m pytest` → **483 passed, 0 failed, 0 skipped, 0 errors（86.73 s）** |

## 2. 固定样本（P002 dev 12 题）

来源：`eval/gold.json`，`paper_id == "P002"` 且 `split == "dev"`，保持原文件顺序；`eval/gold.json`/`eval/splits.json` 未修改。全部 12 题 `verified=false`，不使用 heldout 题目（holdout 题本题集合 excluded）。

| # | task_id | 题目 | gold_chunk_ids |
| ---: | --- | --- | --- |
| 1 | s24:Q1 | RAG 使用什么检索器和生成器？ | P002:c0015, P002:c0021, P002:c0032, P002:c0028 |
| 2 | s24:Q2 | RAG 如何把检索到的文档送入生成器？ | P002:c0021, P002:c0022, P002:c0023, P002:c0025, P002:c0032 |
| 3 | s24:Q3 | RAG 在哪些开放域问答数据集上做实验？ | P002:c0045 |
| 4 | s24:Q4 | RAG 在开放域问答和 FEVER 上分别使用什么评价指标？ | P002:c0045, P002:c0055 |
| 5 | s24:Q5 | 无法从检索文档中直接抽取答案时，RAG 在 NQ 上能达到多少准确率？ | P002:c0058 |
| 6 | s29_heldout:H1 | RAG 在摘要式问答任务上使用哪个数据集？ | P002:c0046 |
| 7 | s29_heldout:H2 | RAG 在 Jeopardy 问题生成任务上使用什么评价指标？ | P002:c0051 |
| 8 | s29_heldout:H3 | RAG-Sequence 在 Open MS-MARCO NLG 上比 BART 高出多少？ | P002:c0063 |
| 9 | s29_heldout:H4 | 人工评估中 BART 比 RAG 更事实性的比例是多少？ | P002:c0066 |
| 10 | s29_heldout:H5 | RAG 在 FEVER 的 2-way 分类上准确率与 RoBERTa 模型相差多少？ | P002:c0080 |
| 11 | s29_eval19:P002:datasets | 该论文中 English Wikipedia dump (2018-12) 在数据或语料方面起什么作用？ | P002:c0041 |
| 12 | s29_eval19:P002:metrics | 该论文中 Exact Match (EM) 评价指标的定义是什么？ | P002:c0045 |

任务文件由 `scripts/eval_answer_diagnostic.py --tasks-only` 生成到本地忽略路径 `storage/logs/phase_d_p002_tasks.json`（不提交）；12 题固定，不因运行结果增删。

## 3. 模型切换与旧模型环境限制

### 3.1 旧免费模型 `glm-4.7-flash`（环境限制证据，不计入正式样本）

- 首轮在线运行：3 题处理全部失败，真实尝试 **12 次 = 11 次 HTTP 429 + 1 次 timeout**，0 次成功响应，0 缓存命中；3 题 `error`、9 题 `pending`，触发 `max_consecutive_rate_limited=3` 熔断停止（`stop_reason=rate_limited`）。
- 第二轮续跑中途被暂停/终止，部分结果未纳入本轮统计；旧模型的输出、日志、缓存与旧摘要保留在本地忽略路径，未与新模型结果混合：
  - `storage/logs/phase_d_p002_diag.log`（含 11×429 + 1×timeout 原始记录）
  - `storage/logs/phase_d_p002_diag.json`、`storage/logs/phase_d_p002_summary.json`、`storage/logs/phase_d_p002_attempts.json`、`storage/logs/phase_d_p002_retrieval.json`
  - `storage/cache/llm_responses_phase_d_p002.json`
- 这些旧记录只作为环境限制证据，不作为已完成样本。

### 3.2 新模型 `glm-4.7-flashx`

用户将 `.env` 中模型名改为 `glm-4.7-flashx` 后：

- 轻量连接探测 2 次：均成功（首轮 30.4 s 冷启动，第二次 5.4 s）；0 次 429、0 次 timeout、0 次认证/网络错误。
- 完整 `QAPipeline` smoke test（s24:Q1，hybrid/top_k=5/P002，临时超时 120 s，独立 smoke 缓存 `storage/cache/llm_responses_phase_d_smoke_flashx.json`）：状态 `answered`，总耗时 **86.38 s**（检索总耗时 29.86 s：embed 0.59 s、rerank 29.07 s；模型请求 56.51 s，1 次尝试成功）；2 条引用（`vector:P002:c0015`、`vector:P002:c0016`）；无引用校验警告；非缓存命中。
- 因 smoke test 单次模型延迟 56.51 s 已接近默认 60 s 超时，按授权本次 12 题运行**仅本次**通过 `--timeout-seconds 120` 临时将模型请求超时调到 120 s（写入报告与运行参数 `llm_timeout_seconds=120.0`），未修改 `config.yaml`。实际 12 题平均模型延迟 **65.0 s**（含 Q4 重试总延迟），如果不提高超时会明显截断/超时。
- 本次 12 题使用全新输出/缓存文件，未复用旧模型结果与缓存：
  - 输出：`storage/logs/phase_d_p002_diag_flashx.json`、日志 `storage/logs/phase_d_p002_diag_flashx.log`
  - 缓存：`storage/cache/llm_responses_phase_d_p002_flashx.json`（smoke 使用独立缓存，未命中本批）
  - 摘要与观测：`storage/logs/phase_d_p002_summary_flashx.json`、`storage/logs/phase_d_p002_attempts_flashx.json`、`storage/logs/phase_d_p002_retrieval_flashx.json`
  - 均为 Git 忽略的本地产物，未提交。

## 4. 本次运行参数（实际生效值）

| 参数 | 值 | 来源 |
| --- | --- | --- |
| 模型 | `glm-4.7-flashx` | `.env`（`LLM_MODEL_NAME`），仅在报告中记录模型名，不含密钥 |
| 模式 | `hybrid` | 任务显式指定（非 `config.yaml` 默认 `hybrid_kg`） |
| `top_k` | 5 | 任务显式指定 |
| 并发 | 1（串行） | `batch.max_concurrency=1` |
| 题间隔 | 60.0 s | 本次一次性覆盖 |
| 单次运行最大尝试 | 60 | 本次一次性覆盖 |
| 连续限流熔断阈值 | 3 题 | 本次一次性覆盖 |
| 单次模型请求超时 | 120.0 s（仅本次临时覆盖） | `--timeout-seconds 120`；`config.yaml` 仍为默认 60 s |
| LLM 重试 | `max_retries=3`，backoff 10/20/40 s，截断重试额度 12000 | 沿用 `config.yaml`，未改 |
| prompt | `qa-answer-v6-direct-citations` | 未改 |
| embedding | local / `bge-m3` | 沿用当前配置，未改 |
| reranker | enabled / `models/reranker/bge-reranker-v2-m3` | 沿用当前配置，未改（每轮检索约 26–40 s） |
| `max_requests_per_run` 预算消耗 | 15 / 60 | 批处理请求账本 |

## 5. 请求账本与完成情况

- 运行时间窗口：`2026-12-17T07:47:54.254105+00:00` 开始 → `2026-12-17T08:19:06.527599+00:00` 结束（约 31 分 12 秒，含模型加载与 60 s 题间隔）。
- 完成情况：`total=12`、`answered=11`、`insufficient_evidence=1`（s29_heldout:H3）、`error=0`、`pending=0`；本轮 `processed=12`、`skipped=0`、`stop_reason=completed`；未触发连续 429 熔断。
- 真实模型请求账本（`attempt_ledger`，与各题 `llm_attempts` 记录完全一致 `attempt_ledger_matches_records=true`）：
  - 总尝试 **15** 次；成功返回 **12** 次（`ok=12`）；最终失败题 0 题。
  - **429 = 0 次**；**timeout = 2 次**；**truncated = 1 次**；`empty_response=0`、`response_invalid=0`、`auth_failed=0`、`not_configured=0`、`network_error=0`、`server_error=0`、`unknown_error=0`。
  - 重试次数 **3** 次，全部发生在 `s24:Q4`：`[timeout, truncated, timeout, ok]`（4 次尝试最终成功）。
  - 缓存命中 **0** 次；所有 12 道答案均来自本次真实模型调用（未把缓存命伪装成新请求，也未漏记失败尝试）。
- 耗时：12 题 `elapsed_s` 合计 1212.21 s（平均 101.02 s/题）；平均检索耗时 35.99 s（其中平均 rerank 35.49 s）；平均模型延迟 65.0 s/题；单题最长 `s24:Q4` 426.38 s（3 次失败重试 + 成功）。

## 6. 逐题结果（状态、答案摘要、引用、耗时、attempts）

| task_id | 状态 | attempts（账本） | elapsed_s | 模型延迟 s | 引用数 | gold@5 命中 | 校验警告/降级 | 答案摘要 |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| s24:Q1 | answered | 1（ok） | 75.08 | 45.61 | 2 | 2/4 | 无 | 使用 DPR 作为检索器、BART 作为生成器，并补充检索器初始化说明 |
| s24:Q2 | answered | 1（ok） | 69.45 | 32.66 | 3 | 4/5 | 无 | 说明检索文档作为潜在变量、RAG-Sequence/Token 边缘化、拼接输入与内容 |
| s24:Q3 | answered | 1（ok） | 61.89 | 28.42 | 1 | 1/1 | 无 | 列出 NQ、TQA、WQ、CuratedTrec 四个开放域 QA 数据集 |
| s24:Q4 | answered | 4（timeout,truncated,timeout,ok） | 426.38 | 388.93 | 2 | 1/2 | 无 | 回答开放域 QA 指标 B-1/QB-1/R-L/Label Acc.，并称 FEVER 用 Exact Match |
| s24:Q5 | answered | 1（ok） | 59.23 | 18.60 | 1 | 1/1 | 无 | 回答 11.8%（引 P002:c0058） |
| s29_heldout:H1 | answered | 1（ok） | 67.87 | 29.34 | 1 | 1/1 | 无 | 回答 MSMARCO NLG task v2.1 |
| s29_heldout:H2 | answered | 1（ok） | 102.81 | 64.75 | 2 | 0/1 | 无 | 回答 Jeopardy 生成使用 Q-BLEU-1、B-1、QB-1、R-L 及人类评估 |
| s29_heldout:H3 | insufficient_evidence | 1（ok） | 76.55 | 38.95 | 0 | 1/1 | 丢弃无效引用 1 次，降级为拒答 | 模型引用未被接受，输出“根据当前检索证据，无法确定。” |
| s29_heldout:H4 | answered | 1（ok） | 68.98 | 30.21 | 3 | 1/1 | 移除仅主题相关引用 1 次 | 回答 7.1%（引 c0066、c0065；c0089 被从正文句裁剪） |
| s29_heldout:H5 | answered | 1（ok） | 60.16 | 20.67 | 1 | 1/1 | 无 | 回答 RAG 与 RoBERTa 准确率相差 2.7% |
| s29_eval19:P002:datasets | answered | 1（ok） | 58.59 | 31.67 | 3 | 1/1 | 删除数字/指标 1 次 + 删除句子 1 句 | 剩余答案说明该 dump 用作主要结果索引并与 2016 dump 比较以展示知识更新 |
| s29_eval19:P002:metrics | answered | 1（ok） | 85.22 | 50.26 | 1 | 1/1 | 无 | 说明证据提到报告 Exact Match (EM) 但未给出定义（状态仍 answered） |

### 6.1 逐题答案原文与引用（供人工复核）

> 说明：以下为引用校验后的展示答案（与批处理结果一致）；完整 citation quote 与原始检索快照保存在本地忽略文件 `storage/logs/phase_d_p002_summary_flashx.json`、`storage/logs/phase_d_p002_diag_flashx.json` 中，不入库。全部题目 `requires_human_review=true`。

- **s24:Q1**（answered，引 c0015 §1 Introduction；c0057 §4.1 ODQA）
  - 答案：`RAG 使用 Dense Passage Retriever (DPR) 作为检索器，使用 BART 作为生成器 [vector:P002:c0015]。RAG 的检索器初始化使用 DPR's retriever [vector:P002:c0057]。`
  - 检索 top5 chunk：`P002:c0057, P002:c0015, P002:c0023, P002:c0016, P002:c0021`；gold 命中 `c0015(rank2), c0021(rank5)`，缺 `c0032, c0028`（`c0028` 为 s24 标注 `not_in_index`）。
  - 机械关键词覆盖（DPR/BART）：2/2。
- **s24:Q2**（answered，引 c0023 §2.1、c0025 §2.1、c0032 §2.3）
  - 答案：`RAG 将检索到的文档视为潜在变量 $z$。在 RAG-Sequence 模型中，它将检索到的文档视为单个潜在变量，使用 top-K 近似，生成器为每个文档产生输出序列概率，然后进行边缘化 [vector:P002:c0023]。在 RAG-Token 模型中，它为每个目标标记从不同的潜在文档中抽取，生成器为每个文档产生下一个输出标记的分布，然后进行边缘化 [vector:P002:c0025]。在生成器内部，为了将输入 $x$ 与检索到的内容 $z$ 结合，它们被直接拼接起来 [vector:P002:c0032]。`
  - 检索：`P002:c0023, P002:c0025, P002:c0022, P002:c0016, P002:c0032`；gold 命中 4/5（缺 `c0021`）。
  - 机械关键词覆盖：0/3（答案用中文表述 latent documents/marginalize/concatenate x with z，机械英文子串不命中；**不代表答案错误**，需人工判断）。
- **s24:Q3**（answered，引 c0045 §3.1）
  - 答案：`RAG 在 Natural Questions (NQ)、TriviaQA (TQA)、WebQuestions (WQ) 和 CuratedTrec (CT) 上进行了实验 [vector:P002:c0045]。`
  - 检索：`c0045(rank1), c0044, c0019, c0043, c0056`；gold 1/1。
  - 机械关键词覆盖：4/4。
- **s24:Q4**（answered，引 c0062 §4.1、c0093 §4.5；attempts 4 次）
  - 答案：`RAG 在开放域问答任务上使用的评价指标包括 B-1、QB-1、R-L 和 Label Acc. [vector:P002:c0062]；在 FEVER 任务上使用的评价指标是 Exact Match [vector:P002:c0093]。`
  - 检索：`c0093(rank1), c0084, c0062(rank3), c0094, c0045(rank5)`；gold 命中 `c0045(rank5)`，缺 `c0055`。
  - 机械关键词覆盖：1/3（命中 Exact Match，缺 EM、label accuracy；答案中的 `Label Acc.` 与 gold 术语字面不一致，需人工核对）。
- **s24:Q5**（answered，引 c0058 §4.1）
  - 答案：`11.8%`
  - 检索：`c0058(rank1), c0093, c0044, c0080, c0086`；gold 1/1；机械关键词覆盖：1/1（`11.8%`）。
- **s29_heldout:H1**（answered，引 c0046 §3.2）
  - 答案：`RAG 在摘要式问答任务上使用了 MSMARCO NLG task v2.1 [vector:P002:c0046]。`
  - 检索：`c0046(rank1), c0045, c0044, c0063, c0019`；gold 1/1；无参考答案，需人工核对。
- **s29_heldout:H2**（answered，引 c0065 §4.3、c0093 §4.5）
  - 答案：`RAG 在 Jeopardy 问题生成任务上使用了 Q-BLEU-1、B-1、QB-1、R-L 以及人类评估 [vector:P002:c0065][vector:P002:c0093]。`
  - 检索：`c0093(rank1), c0045, c0087, c0065(rank4), c0049`；gold `c0051` 未进 top5（0/1）；需人工核对该指标答案。
- **s29_heldout:H3**（insufficient_evidence，0 引用）
  - 答案：`根据当前检索证据，无法确定。`
  - 检索：`c0063(rank1), c0066(rank2), c0065(rank3), c0019, c0082`；gold 1/1。
  - 引用校验：`丢弃无法对应检索证据的引用: [vector:P002:c0063]`，降级为拒答（`downgraded_to_refusal=true`）——虽然检索到了 gold chunk，模型给出的引用串未被接受，需人工复核原始输出（见本地忽略文件）。
- **s29_heldout:H4**（answered，引 c0066 §4.3、c0065 §4.3、c0089 §4.5）
  - 答案：`人工评估中 BART 比 RAG 更事实性的比例是 7.1% [vector:P002:c0066] [vector:P002:c0065]`
  - 检索：`c0066(rank1), c0065(rank2), c0089(rank3), c0082, c0019`；gold 1/1。
  - 校验：`移除仅主题相关、未直接支撑该句的引用: vector:P002:c0089`；正文已移除 c0089，但 `citations/evidence_ids` 列表仍保留 c0089（现有引用校验行为，本阶段未改核心，需人工复核）。
- **s29_heldout:H5**（answered，引 c0080 §4.4）
  - 答案：`RAG 的准确率与 RoBERTa 模型相差 2.7% [vector:P002:c0080]`
  - 检索：`c0080(rank1), c0093, c0094, c0062, c0087`；gold 1/1；需人工核对数值方向/口径。
- **s29_eval19:P002:datasets**（answered，引 c0041 §3、c0085 §4.5、c0086 §4.5）
  - 答案：`它是主要结果的索引，用于与 2016 年的 dump 进行比较，以展示知识更新 [vector:P002:c0085][vector:P002:c0086]。`
  - 检索：`c0041(rank1), c0085(rank2), c0086(rank3), c0133, c0113`；gold 1/1。
  - 校验：`删除未在所引证据中出现的数字/指标: 12` 并删除 1 句（`该论文使用 2018 年 12 月的 Wikipedia dump ... 21M 文档 ... 构建 MIPS 索引 [vector:P002:c0041]。`）；导致答案以代词“它是”开头、缺少前句背景，需人工复核。
- **s29_eval19:P002:metrics**（answered，引 c0045 §3.1）
  - 答案：`The provided evidence mentions reporting Exact Match (EM) scores but does not define the metric [vector:P002:c0045].`
  - 检索：`c0045(rank1), c0093, c0062, c0137, c0055`；gold 1/1；需人工复核这种“证据不足但状态为 answered”的边界。

## 7. 检索与引用诊断汇总

- 检索诊断：12/12 题都有可追溯的 top5 evidence/chunk 列表；gold chunk 在 top5 的命中为 **15/20**；至少命中 1 个 gold 的题 **11/12**；全部 gold 都进 top5 的题 **8/12**。未命中的 gold 主要来自 `s24:Q1`（c0032/c0028，其中 c0028 为 not_in_index）、`s24:Q2`（c0021）、`s24:Q4`（c0055）、`s29_heldout:H2`（c0051）。
- 引用校验：3 道题出现警告（s29_heldout:H3 丢弃无效引用并降级拒答；s29_heldout:H4 间接引用裁剪；s29_eval19:P002:datasets 删除未落地数字 12 并删除 1 句）；删除句子总数 1；降级拒答题 1；输出正文中保留无法对应检索证据的内联引用数 **0**。
- 机械关键词覆盖（仅针对 s24 的 5 题，共 13 个 gold_facts）：命中 **8/13（0.6154）**；分题：Q1 2/2、Q2 0/3、Q3 4/4、Q4 1/3、Q5 1/1。该数字只是机械子串覆盖，**不能称为正确率或人工确认**；Q2 因中文表述与英文事实词形不同而未命中，不能据此判定答错。

## 8. 初步发现与下一步建议（本阶段未修改核心问答代码）

1. **模型延迟仍是主要瓶颈**：`glm-4.7-flashx` 无 429，但单题模型延迟平均 65 s、单次成功最高 64.75 s（H2），Q4 因 timeout/truncated 重试耗时 426 s；smoke 与 12 题均在临时 120 s 超时下完成。后续若要常规配置，需要在非诊断阶段评估超时/重试参数或模型配置（本阶段未改 `config.yaml`）。
2. **H3 检索命中 gold 却因无效引用被降级拒答**：模型输出声明了 `[vector:P002:c0063]` 形式的引用，但引用校验报告“丢弃无法对应检索证据的引用”。建议人工查看本地原始输出，判断是模型引用格式问题还是校验边界问题。
3. **datasets 题删除句子后上下文断裂**：引用校验删除含不落地数字 `12` 的整句后，剩余答案以“它是……”开头，虽然引用了 c0041/c0085/c0086，但答案可读性下降；建议人工复核并评估是否需要在后续阶段优化提示或校验（本阶段不动核心）。
4. **H4 间接引用裁剪后 citations 仍含被裁剪 id**：正文句已移除 c0089，但 `citations`/`evidence_ids` 仍包含 c0089；建议人工确认这是否符合预期引用展示语义。
5. **个别答案需人工重点核对**：Q4 的 FEVER 指标归属与 `Label Acc.` 表述、H2 的指标清单（且 gold c0051 未进 top5）、metrics 题“证据未定义指标但状态 answered”；此外 s24 机械覆盖仅作辅助，不能代替人工 gold 确认。
6. **旧模型日志与失败样本**：`glm-4.7-flash` 环境限制证据（11×429+1×timeout）继续保留在本地忽略目录，不纳入 12 题样本；后续重跑必须继续使用独立 output/cache 路径。

## 9. 局限与 NOT_RUN

- 全部 48 题 gold 仍 `verified=false`（本阶段 12 题同样未人工确认）；本报告只是 P002 固定 12 题诊断，**不是正式答案准确率**。
- 仅覆盖 P002 的 dev 12 题，未覆盖 heldout 其他论文；s24 机械关键词覆盖仅 5 题且为机械子串检查，不是人工评分。
- 未使用知识图谱、未连接/启动/导入 Neo4j、未运行 `hybrid_kg`（虽然 `config.yaml` 默认模式为 `hybrid_kg`，本次任务显式 `mode=hybrid`）。
- 未修改 `config.yaml` 的默认超时（仍为默认 60 s）；`--timeout-seconds 120` 仅本次运行生效并记录。
- 未修改 prompt、引用校验规则、检索/rerank/embedding/top_k/并行策略、gold、权重、语料、切块、正式索引、阶段 C shadow。
- 未进行人工 verdict 填写；未补造参考答案；未把模型自评当作人工确认。
- 未提交任何原始回答、缓存、日志、任务文件、观测文件或 `.env`；`docs/CONVERSATION_SUMMARY.md` 保持未跟踪未提交。
- 未跑 Neo4j、未跑真实生产服务、未跑阶段 E。

## 10. 修改文件清单与测试

- 新增代码（`c465357`）：
  - `src/evaluation/answer_diagnostic.py`：固定样本选择（严格 12 题，顺序稳定）、任务生成、s24 参考加载、机械关键词覆盖、请求/失败/完成情况纯函数汇总、`RecordingLLM`、`RecordingRuntime`（支持逐题观测回调与增量落盘）、事件/观测映射与续跑合并。
  - `scripts/eval_answer_diagnostic.py`：`--tasks-only` 离线生成任务；在线运行复用 `build_runtime`/`run_batch`，一次性覆盖 batch/超时参数，使用独立缓存与输出路径；逐题持久化观测与重试账本。
- 新增测试（`b4946a1`）：`tests/test_answer_diagnostic.py`（12 项离线测试）：固定 12 题与顺序、无 heldout、任务字段与 `mode=hybrid`、`--tasks-only` 子进程离线、answered/insufficient/error/pending 汇总、请求与失败/重试/缓存账本、机械关键词覆盖、观测包装回调、尝试账本与映射合并、默认路径 Git 忽略、无密钥泄漏。
- 文档：`docs/OPT_PHASE_D_REPORT.md`（本文件）、`docs/OPT_LOG.md`（追加阶段 D 记录）。
- 全量测试：`python -m pytest` → **483 passed, 0 failed, 0 skipped, 0 errors（86.73 s）**。
