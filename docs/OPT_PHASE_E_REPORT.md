# 阶段 E 验收报告：引用校验两个确定性边界缺陷修复与阶段 D 缓存离线回放

日期：2026-12-17。分支：`opt/phase-e`，起点 `2abc80ce35455f45a7b877d43cdc7c77d72b2a61`（`codex实施上文里阶段123的优化` 同步自 `origin` 后的 HEAD）。
代码/测试提交：`f19c596`（`f19c596106a06f46b2476ca8ec28bfcf83f0bff7`，引用校验修复、离线回放开关与 12 项离线测试）；本报告与 `docs/OPT_LOG.md` 随最终文档提交入库。
**状态：PASS_WITH_WARNINGS**（缺陷 A、B/C 已修复，离线回放 12/12 变为 `answered`；保留的记录级问题——datasets 中文日期字面 `12` 仍触发整句删除、metrics 证据未定义定义仍 `answered`、检索 recall 与 rerank 延迟未变化——按约束不在本阶段修改，详见第 8 节）。

约束确认：本阶段未调用任何真实 LLM API，未修改模型/prompt/超时/重试/max_tokens/并发/embedding/reranker/top_k/candidate_k/检索模式/`config.yaml` 默认值，未修改语料/切块/向量索引/图谱/gold/权重，未修改阶段 C `data/graph/v2/_shadow`；未提交 `.env`、缓存、日志、原始回答或临时脚本；未提交 `docs/CONVERSATION_SUMMARY.md`（保持未跟踪）；`eval/gold.json` 仍全部 `verified=false`。

## 1. 起点与范围

- 起始基线：`git fetch origin`、`git switch codex实施上文里阶段123的优化`、`git pull --ff-only` 后 HEAD 为 `2abc80ce35455f45a7b877d43cdc7c77d72b2a61`；工作区当时仅有原有未跟踪 `.vscode/` 与 `docs/CONVERSATION_SUMMARY.md`。随后创建本地分支 `opt/phase-e`。
- 阶段 D 基线：`python -m pytest` 483 passed；阶段 D 真实 API 12 题结果保存在本地忽略目录（`storage/logs/phase_d_p002_*_flashx.*`、`storage/cache/llm_responses_phase_d_p002_flashx.json`），本阶段只读、不覆盖、不提交。
- 本阶段只处理两个确定性引用校验边界缺陷，并对阶段 D 12 题缓存做离线回放对比；不对答案质量、检索配置或提示词做调参。

## 2. 缺陷 A：声明 `evidence_ids` 容忍外层空白/一对方括号

- **复现（阶段 D 真实输出）**：`s29_heldout:H3` 原始模型输出（缓存 key `d9879c0354...`）为 `answer="RAG-Sequence outperforms BART on Open MS-MARCO NLG by 2.6 Bleu points and 2.6 Rouge-L points [vector:P002:c0063]."`、`evidence_ids=["[vector:P002:c0063]"]`。检索 top1 即 gold `P002:c0063`（正文含 `2.6 Bleu points and 2.6 Rouge-L points`），但旧 `_resolve_id()` 直接用原始字符串比对 `by_id` 与裸 chunk id 正则，`"[vector:P002:c0063]"` 无法解析 → 警告“丢弃无法对应检索证据的引用: [vector:P002:c0063]” → `kept_ids` 为空 → 错误“模型给出的引用都不在检索证据中” → 降级为 `insufficient_evidence` 拒答。
- **修复**：`src/generation/citation_validator.py` 新增 `_normalize_declared_id()`，仅做 `strip()` 并去掉最外层一对方括号后再 `strip()`；`_resolve_id()` 在解析前先规范化，之后仍只接受本次检索证据中真实存在的 `result_id` 或唯一绑定的裸 `chunk_id`。未知 ID（如 `[vector:P002:c9999]`）、父块上下文编号（`C1`、`[C1]`）、未检索到的 `P999:c0001` 仍全部拒绝。未改 prompt，未改模型，未改缓存内容。
- **修复后行为**：H3 离线回放变为 `answered`，正文保留原文，`evidence_ids=["vector:P002:c0063"]`，`citations=[{citation_index:1, chunk_id:"P002:c0063", ...}]`，无“丢弃无法对应检索证据的引用”警告，数字/指标 `2.6`、`Bleu`、`Rouge-L` 均按原规则在所引子块中落地。

## 3. 缺陷 B/C：正文裁剪/删除后 `citations`、`evidence_ids` 与正文不一致

- **复现（阶段 D 真实输出）**：
  - `s29_heldout:H4`：原句为 `人工评估中 BART 比 RAG 更事实性的比例是 7.1% [vector:P002:c0066] [vector:P002:c0065] [vector:P002:c0089]`。间接引用裁剪已从正文移除仅主题相关的 `vector:P002:c0089`，但旧 `validate_citations()` 仍按裁剪前的 `kept_ids` 生成 `citations`/`evidence_ids`，导致二者残留 `c0089`。
  - `s29_eval19:P002:datasets`：第一句因中文日期字面 `12` 未在所引英文子块中落地而被整句删除（连同 `[vector:P002:c0041]`），但旧输出仍保留 `c0041` 的 citation 与 `evidence_ids`。
- **修复**：`validate_citations()` 在 `_grounded_sentences()` 完成句子删除/数字指标删除/间接引用裁剪后，从最终正文 `answer_text` 重新提取仍出现的有效结果 ID（`present_ids`）；若最终正文仍有内联引用，则 `final_ids` 按原 `kept_ids` 顺序过滤为只保留 `present_ids`，`citations` 基于 `final_ids` 从 1 连续重新编号（`enumerate(..., start=1)`），`evidence_ids` 同步为 `final_ids`。若 `final_ids` 为空或正文已无可展示文本，则沿用/保持 `insufficient_evidence` 拒答并清空 `citations`/`evidence_ids`。最终正文没有内联引用的历史式回答（以及裁剪后只剩无引用句子的兼容场景）仍保留原有“声明证据全局并集”行为，现有 S28 兼容测试不回退。
- **修复后行为**：
  - H4：正文不变，仍引用 `c0066`、`c0065`；`citations`/`evidence_ids` 均只含 `vector:P002:c0066`、`vector:P002:c0065`，`citation_index` 为 1、2；`c0089` 不再残留；保留“移除仅主题相关引用: vector:P002:c0089”警告。
  - datasets：正文仍为删除第一句后的第二句；`citations`/`evidence_ids` 均只含 `vector:P002:c0085`、`vector:P002:c0086`，`citation_index` 为 1、2；`c0041` 不再残留；保留删除数字 `12` 与删除句子警告。
- **未放宽规则**：数字/指标落地规则、间接引用锚点裁剪规则、句末引用归属、父块不可引用、未命中所引证据拒绝均未改。

## 4. 离线回放设计（零真实 API 调用）

- 脚本 `scripts/eval_answer_diagnostic.py` 新增 `--offline-replay`：
  - 缓存文件不存在时在构造运行时之前直接以退出码 4 退出（`OFFLINE_REPLAY_CACHE_MISSING`）。
  - 使用 `src/evaluation/answer_diagnostic.py` 中新增的 `OfflineReplayLLM` 替代 `OpenAICompatibleLLM`；它不持有任何 HTTP 客户端，`generate()` 只抛出 `OfflineReplayCacheMiss`。
  - `OfflineReplayCacheMiss` 有意继承 `BaseException`（非 `Exception`）：`LLMChannel`、`QAPipeline.answer_question` 与 `batch_runner.run_batch` 都只捕获 `Exception`，因此任一缓存未命中会立即传播到脚本顶部捕获退出（退出码 4），不重试、不进入退避 sleep、不写失败兜底记录，更不会回退到真实 API；单测验证 `LLMChannel.complete` 直接抛出且 `sleep` 调用 0 次。
  - 离线模式强制 `interval_seconds=0`，并在 `run_parameters` 显式写入 `execution_mode="offline_cache_replay"`、`live_api_calls_allowed=false`，与阶段 D 真实 API 运行记录区分。
- 缓存与输出隔离：将阶段 D 缓存复制到独立文件 `storage/cache/llm_responses_phase_d_p002_flashx_replay_phase_e.json`（复制前后 SHA-256 均为 `fae32aa806cf6839b3ef06e1e2fd290b76cdacf0d1d0977fd013611aa4bf1dd3`），回放输出全部写入新路径 `storage/logs/phase_e_replay_p002_*`；未覆盖阶段 D 的 `phase_d_p002_*_flashx.*` 或原始缓存。
- 回放命令：
  ```bash
  python scripts/eval_answer_diagnostic.py --offline-replay \
      --tasks storage/logs/phase_e_replay_p002_tasks.json \
      --output storage/logs/phase_e_replay_p002_diag.json \
      --cache-path storage/cache/llm_responses_phase_d_p002_flashx_replay_phase_e.json \
      --summary-path storage/logs/phase_e_replay_p002_summary.json \
      --attempts-log storage/logs/phase_e_replay_p002_attempts.json \
      --retrieval-log storage/logs/phase_e_replay_p002_retrieval.json
  ```
- 回放账本：`attempts_total=0`、`retries=0`、`model_successful_responses=0`、`cache_hits=12`、`attempt_ledger_matches_records=true`，`stop_reason=completed`，12/12 题命中缓存（相对阶段 D 真实 API：15 attempts=12 ok+2 timeout+1 truncated、0 cache_hits）。因无任何模型尝试事件，本次未生成 attempts 明细文件，账本见 summary。
- 阶段 D 原始产物校验：`phase_d_p002_diag_flashx.json`（SHA-256 `50eccb1f...`）与 `phase_d_p002_summary_flashx.json`（SHA-256 `5c41cc55...`）回放前后不变；回放是缓存离线重算（检索 + 解析 + 引用校验），不是新的真实 API 结果，也不得与阶段 D 真实 API 结果混为一谈。

## 5. 离线回放前后对比

- 完成情况：阶段 D 真实 API 为 11 answered / 1 insufficient_evidence（H3）/ 0 error / 0 pending；阶段 E 离线回放为 **12 answered / 0 insufficient_evidence / 0 error / 0 pending**。
- 引用校验汇总：有问题警告题数 3→2；降级拒答题 1→0；删除句子总数仍 1；正文保留无效内联引用总数仍 0。
- 检索诊断：12/12 题均有检索快照，top5 gold 命中仍 **15/20**，至少命中 1 个 gold 仍 **11/12**，全部 gold 命中仍 **8/12**；逐题 top5 `chunk_id` 顺序与 gold 命中与阶段 D 完全一致（回放未改变检索）。
- s24 机械关键词覆盖仍 **8/13（0.6154）**，仅机械子串统计，不是准确率。
- 回放 12 题平均检索耗时 34.79 s（其中 rerank 34.37 s），阶段 D 平均检索耗时 35.99 s（rerank 35.49 s）；批处理窗口 `08:50:37→08:57:35 UTC` 约 418 s，脚本总墙钟 448.3 s（含运行时加载，无模型调用、无 60 s 题间隔）。该耗时为离线回放环境观测，不等同于真实服务延迟指标。

逐题状态/引用对比（`before` 为阶段 D 真实 API 最终结果，`after` 为阶段 E 缓存离线回放结果）：

| task_id | 修复前状态 / 引用数 | 修复后状态 / 引用数 | 变化 |
| --- | --- | --- | --- |
| s24:Q1 | answered / 2 | answered / 2 | 无（答案、引用不变） |
| s24:Q2 | answered / 3 | answered / 3 | 无 |
| s24:Q3 | answered / 1 | answered / 1 | 无 |
| s24:Q4 | answered / 2 | answered / 2 | 无 |
| s24:Q5 | answered / 1 | answered / 1 | 无 |
| s29_heldout:H1 | answered / 1 | answered / 1 | 无 |
| s29_heldout:H2 | answered / 2 | answered / 2 | 无 |
| s29_heldout:H3 | insufficient_evidence / 0（警告：丢弃包装引用并降级） | **answered / 1**（无警告） | 缺陷 A 修复：恢复 c0063 答案 |
| s29_heldout:H4 | answered / 3（c0066,c0065,c0089） | answered / **2**（c0066,c0065） | 缺陷 B/C 修复：正文/引用/evidence_ids 一致，保留间接引用裁剪警告 |
| s29_heldout:H5 | answered / 1 | answered / 1 | 无 |
| s29_eval19:P002:datasets | answered / 3（c0041,c0085,c0086） | answered / **2**（c0085,c0086） | 缺陷 B/C 修复：删除句的 c0041 不再残留，正文不变 |
| s29_eval19:P002:metrics | answered / 1 | answered / 1 | 无（证据未定义指标但仍 answered，仅记录不修） |

H3/H4/datasets 回放最终展示：

- H3：`RAG-Sequence outperforms BART on Open MS-MARCO NLG by 2.6 Bleu points and 2.6 Rouge-L points [vector:P002:c0063].`；`evidence_ids=["vector:P002:c0063"]`；citation 1=P002:c0063。
- H4：`人工评估中 BART 比 RAG 更事实性的比例是 7.1% [vector:P002:c0066] [vector:P002:c0065]`；`evidence_ids=["vector:P002:c0066","vector:P002:c0065"]`；citation 1=P002:c0066、2=P002:c0065。
- datasets：`它是主要结果的索引，用于与 2016 年的 dump 进行比较，以展示知识更新 [vector:P002:c0085][vector:P002:c0086]。`；`evidence_ids=["vector:P002:c0085","vector:P002:c0086"]`；citation 1=P002:c0085、2=P002:c0086。

## 6. 测试

- 新增 `tests/test_phase_e_citation_boundaries.py`（12 项离线测试）：方括号/空白包装声明 ID 接受、非法 `[unknown]`/`[C1]` 仍拒绝、部分非法声明过滤、H4 间接引用裁剪后 citations/evidence_ids 同步、datasets 删句后 c0041 清理、仅保留正文仍出现 ID 且 `citation_index` 连续、全部内联句删除后降级拒答、无内联历史回答兼容、离线回放占位模型不重试不 sleep、离线回放缺缓存文件退出码 4，以及重放阶段 D H3/H4/datasets 真实缓存样本。
- 定向相关测试：`python -m pytest tests/test_phase_e_citation_boundaries.py tests/test_inline_citations.py tests/test_s29_citation_pruning.py tests/test_evidence_boundary.py tests/test_optimization.py tests/test_answer_diagnostic.py -q` → 61 passed。
- 全量测试：`python -m pytest` → **495 passed, 0 failed, 0 skipped, 0 errors（100.89 s）**（阶段 D 基线 483 + 本阶段新增 12）；测试全程不访问网络、不调用真实 LLM。

## 7. 修改文件清单

- `src/generation/citation_validator.py`：新增 `_normalize_declared_id()` 并在 `_resolve_id()` 应用；`validate_citations()` 改为依据最终 `answer_text` 仍出现的有效内联引用过滤 `citations`/`evidence_ids` 并重排 `citation_index`；保留无内联引用兼容与全部消除时降级逻辑。
- `src/evaluation/answer_diagnostic.py`：新增 `OfflineReplayCacheMiss`（`BaseException`）与 `OfflineReplayLLM` 离线占位模型（不引入网络客户端）。
- `scripts/eval_answer_diagnostic.py`：新增 `--offline-replay` 开关、缓存文件预检与缓存未命中即时中止（退出码 4）、离线模式 `interval_seconds=0` 及运行参数中的 `execution_mode`/`live_api_calls_allowed` 标记。
- `tests/test_phase_e_citation_boundaries.py`：上述 12 项离线回归测试。
- `docs/OPT_PHASE_E_REPORT.md`（本报告）与 `docs/OPT_LOG.md` 阶段 E 记录。
- 未修改：`config.yaml`、prompt（保持 `qa-answer-v6-direct-citations`）、模型/缓存原始回答、gold、语料/切块/索引/图谱/权重、`.env`、阶段 D 原始产物。

## 8. 未解决问题与 NOT_RUN

- **延迟**：rerank 仍是检索主要耗时（离线回放平均检索 34.79 s，其中 rerank 34.37 s）；阶段 D 真实 API 模型延迟平均 65.0 s，且阶段 D 仅当次使用 120 s 超时覆盖，`config.yaml` 仍为默认 60 s。本阶段未调参，延迟问题仍在。
- **检索 recall**：top5 gold 命中 15/20、至少命中 1 个 gold 11/12、全部命中 8/12；H2 的 gold `P002:c0051` 仍未进 top5，Q1 缺 c0032/c0028、Q2 缺 c0021、Q4 缺 c0055；本阶段未修改检索/embedding/reranker，recall 维持原状。
- **metrics 边界**：`s29_eval19:P002:metrics` 的证据 `P002:c0045` 只提到报告 Exact Match (EM) 而未给定义，模型回答“未定义”但校验后状态仍为 `answered`；按用户要求仅记录，不修启发式，不改状态规则。
- **datasets 中文日期字面**：中文“2018 年 12 月”中的 `12` 在英文子块中无独立数字匹配，仍按原数字校验触发整句删除，导致答案以“它是”开头、上下文可读性下降；本阶段按要求不放宽数字校验、不改 prompt/模型，仅修复其 citation/evidence_ids 残留。H4 的间接引用裁剪警告与 datasets 删除句/数字警告是现有规则的预期保留警告（回放仍有 2 题警告）。
- 其他答案正确性仍需人工核对；全部 12 题仍 `requires_human_review=true`，gold 仍 `verified=false`。
- **NOT_RUN**：本阶段未调用真实 LLM API、未重跑阶段 D 在线评测、未改缓存内容、未连接/启动/导入 Neo4j、未运行 `hybrid_kg`/图谱端到端、未进行人工 gold verdict、未改 prompt/config/权重/gold/语料/索引、未跑真实生产服务。
