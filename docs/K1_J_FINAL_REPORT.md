# K1-J-FINAL 最终检索与回答评测报告

## 1. 结论摘要

**最终结论：`PASS_J_WITH_OPEN_ITEMS`。**

- **真实检索主运行**：80 个任务全部成功，实际退出码 0（`subprocess.Popen.wait()/returncode`），耗时 2105.11 s（35m05s），`experiment_fingerprint=5731b5880ce73a02e0a6e7f632f664c9854d7a4ec9470d5e18e6a679c100839e` 与绝对路径 plan-only 一致；无重复任务、无错误任务。
- **Heldout 自然题 14 道（A/B/S3 各 14）**：三策略结果 14/14 完全一致，Recall@5=1.0000、MRR@5=0.7167、nDCG@5=0.7887，图证据 0 条、替换文本槽位 0、无 gold 丢失。S3 未误伤自然题，但也没有带来自然题增益。
- **引用扩展正例 10 道（期望关系 76 条；B/S/S3 各 10）**：B 原始图谱基线命中 0/76（0%）；S 严格路由命中 10/76（宏召回 23.17%、微召回 13.16%、题级命中 5/10、精确率整体 1.0、替换槽位 0）；**S3 命中 28/76（宏召回 69.50%、微召回 36.84%、题级命中 10/10、精确率 1.0、平均替换文本槽位 1.8）**。
- **引用负例 8 道（J 仅实测 B）**：B 误触发 0/8（S0 无字面实体匹配）；I_FINAL 历史 S 负例误触发 0/8（对照 D 为 5/8）。J 未重跑 S/S3 负例，严格路由负例证据引用 I_FINAL，限制登记。
- **离线配额消融（S 快照，10 正例）**：配额 0/1/2/3/5 的宏召回 23.17/38.08/53.00/69.50/84.17%，微召回 13.16/19.74/26.32/36.84/50.00%，命中 10/15/20/28/38（分母 76），替换槽位 0/5/10/18/28（均值 0/0.5/1.0/1.8/2.8）。配额 5 达到 `top_k=5` 理论天花板 38/76（宏上限 84.17%、微上限 50.00%）。配额 3 离线复算与 S3 真实运行 **10/10** 逐题一致（快照、最终 ID、chunk ID、替换文本、启用状态与目标图数）。
- **配额 3 对主证据影响**：heldout 自然题替换 0、gold 丢失 0；引用扩展正例共替换 18 个文本槽位（均值 1.8：5 道 `scope_nl` 各替换 1；5 道 `title_intent` 替换 2/2/3/3/3）。**回答层实际质量未测**：无授权本地生成模型、未授权在线 API 调用，真实模型调用 0 次；已交付 30 任务可执行清单、离线提示词/引用校验与批处理 dry-run 证据。
- **Gold 辅助复核**：48 题全部保留原版；AI 建议 SUPPORTED 35（dev 27、heldout 8）、PARTIAL 13（dev 7、heldout 6，其中 10 题为指标定义类、3 题为数据集作用类）；`human_verdict` 非空 0/48、`verified=true` 0/48、原 gold 未改。**仍属代理评测。**
- **完整离线 pytest**：704 项通过，0 失败、0 错误、0 跳过，实际退出码 0（144.84 s）。受保护文件 **371/371 哈希前后不变**。
- **未测/缺口**：人工确认 0/48、真实回答层未测、dev 34 与 all-48 全组合本轮未重跑（冻结 80 任务预算；H/I 历史参数/记录不可证明等价，仅独立参考）、J 负例仅 B、严格路由 S/S3 负例未重跑、引用扩展探针非人工金标、P017 受 `top_k=5` 上限 5/24 约束。
- 正式 `config.yaml` 默认配置未改；缓存 `CACHE_DISABLED`；未写数据库/未重新导入；未联网调用回答模型；未提交或推送。

---

## 2. 基线、环境、代码改动与保护范围

- 时间（Asia/Shanghai）：2026-12-20 01:48–02:40
- 项目：`D:\毕设\Literature_QA_System`；Python：`E:\anaconda\python.exe`
- Git：branch `opt/phase-k1`，HEAD `73239997e82b63232aeea961956dba3b1af5ee8c`（保留原有未提交修改；本轮未 commit/push/reset/切分支）
- 继承：`PASS_I_READY_FOR_J`（H5.1-R4 + I1 + K1-I-FINAL，I 报告 SHA-256 `b24354c6f13622604bbf122931b40a067b8c094ec8b5b59c269bb0183552c392`）
- 真实 Neo4j curated_v1：只读检查通过，81 节点 / 71 条 CITES，`KG_READY`；活动切块 `v3_s30`（6423 子块 / 1372 父块）
- 本轮实验目录：`storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/`
- 缓存：保持 `CACHE_DISABLED`（`enable_rerank_cache=false`；未写入任何缓存文件）
- 正式配置：仍为 `hybrid_kg`、`S0`、图最低配额默认 0、结构化图证据默认关闭；`config.yaml` 未改。当前 `.env` 实测 `LLM_MODEL_NAME=glm-4.7-flashx` 覆盖 `config.yaml` 默认 `glm-4.7-flash`（仅登记，未调用）

**本轮代码改动（保留此前未提交修改）**

| 文件 | 改动 |
| --- | --- |
| `src/pipeline/qa_pipeline.py` | 新增实验入口 `answer_question_experimental`；固定策略映射 A/B/S/S3 与提示词样式 `legacy`(v6)/`structured_graph`(v8)；默认 `answer_question` 行为不变；保存完整 `last_answer_trace`（检索参数、结果 ID、图关系、有效证据、提示词摘要、校验、缓存/模型状态、耗时等） |
| `src/generation/llm_cache.py` | `cache_key` 增加可选 `strategy`/`prompt_style` 隔离字段；省略时历史键完全不变 |
| `src/generation/citation_validator.py` | 图引用追加 `relation_id`/`relation_type`/`source_id`/`target_id`/`source_name`/`target_name`/`direction`/`direction_verified`；方向元数据缺失时追加告警；保留原有引用字段 |
| `scripts/run_j_answer_batch.py`（新） | 可恢复、逐题原子落盘的实验回答批处理入口；默认仅校验任务清单；`--dry-run` 用不联网 `DryRunLLM`；`--execute` 需显式授权；支持 `--max-new-calls` |
| `tests/test_j_answer_experimental.py`（新） | 8 项测试：策略映射、实验入口传参与追溯、结构化提示词与引用元数据、提示词/策略缓存隔离、默认入口兼容、任务清单校验 |

**受保护文件 371/371 前后哈希不变**（`protected_hashes_before.json` SHA-256 `81a2d2c368b95990bcb01f6c12d85a78898a5993569cf5145b58745e7b9e1b46`，`protected_hashes_after.json` SHA-256 `ce2c83f651412b12d4216a5a85cf6056a595e6deb3941144e54b5bede6538df0`；核对摘要见 `analysis/protected_hashes_check.json`）。覆盖 `config.yaml`、`eval/gold.json`、`eval/splits.json`、`eval/kg_citation_probe_v1.json`、原 `storage/logs/gold_review.csv`、Curated v1、模型清单、切块构建报告、H/I 报告与历史实验目录等。桌面计划备份：`plan/plan_backup_before_j_final.md`（SHA-256 `2e864f99afa9fba82e1b4e722970f92bf6c2cfdee4add213470614e6fd6d2256`）。

---

## 3. Gold 辅助复核（48 题，人工确认 0/48）

- 产物：`gold_review/gold_review_j.json`、`gold_review_j.csv`（utf-8-sig）、`gold_review_j_summary.json`、`gold_items_context.json`、preview 文件；脚本 `gold_review/build_j_gold_review.py`。
- 对 48 题原文、原 gold chunk、相邻子块与父块上下文做静态核对，保留原版；AI 建议只写入新目录，不标人工字段、不改 `verified`、不改 `eval/gold.json` 与原 `gold_review.csv`。

| 分组 | SUPPORTED | PARTIAL | 合计 | 人工已确认 |
| --- | ---: | ---: | ---: | ---: |
| dev | 27 | 7 | 34 | 0 |
| heldout | 8 | 6 | 14 | 0 |
| 合计 | 35 | 13 | 48 | 0 |

- 13 条 PARTIAL：指标定义类 10 条（`P002/P003/P005/P007/P011/P013` dev、`P014/P015/P017/P019` heldout；gold 块仅列指标名/表题注/“使用 accuracy”，未给出定义或公式）；数据集作用类 3 条（`P010:datasets` 建议补充同父块相邻子块 `c0143/c0144/c0145`；`P013:datasets` 建议补充 `c0067`；`P016:datasets` gold 仅列名称并指向附录）。全部标注 `review_status=pending_human`、`human_verdict=""`；**未从代理评测中剔除任何题**，仅作风险标注。
- 人工核实/待核/排除记录：`gold_review_j.json` 每行含 `original_gold`、`source_evidence`、`ai_suggested_verdict`、`ai_suggested_gold`、`reason`、`human_verdict`、`review_status`；原版未排除、未修改。人工确认前所有指标均按代理评测报告。
- **暴露范围披露**：H 阶段已查看 all-48 全量汇总（历史 `docs/K1_H_OFFLINE_AUDIT.md`，ALL48 A/C/D Recall@5=0.8500、MRR@5=0.6722、修正后 nDCG@5=0.7125，逐题 tied 48）；I 阶段只在 dev 选策略并冻结 S3；本轮 J 的 heldout 14 未用于调参，引用扩展探针为 I 阶段未使用探针（非完全独立人工金标）。

---

## 4. 实验设计、真实分母与运行记录

- 冻结题单：`plan/j_final_items.json`（32 题）、`plan/j_final_task_spec.json`（80 任务）、`plan/j_design.json`（来源/分母/参数/策略）。参数：`scope=paper`、`top_k=5`、`rerank=true`、`graph_candidate_k=30`、文本候选 30、`record_stages=true`、缓存关闭。
- 策略映射：A=`hybrid/S0/false/quota0`；B=`hybrid_kg/S0/false/quota0`；S=`hybrid_kg/S/true/quota0`；S3=`hybrid_kg/S3/true/quota3`。

| 任务组 | 题数 | 计划 | 真实任务数 | 分母/来源 |
| --- | ---: | --- | ---: | --- |
| Heldout 自然题 | 14 | A,B,S3 | 42 | `eval/gold.json split=heldout`（代理 gold，verified=false） |
| 引用扩展正例 | 10 | B,S,S3 | 30 | `eval/kg_citation_probe_v1.json`（I 轮未使用探针，期望关系 76 条） |
| 引用负例 | 8 | B | 8 | 2 条 probe 负例 + 6 条 I 阶段补充负例 |
| **合计** | **32** | — | **80** | 冻结计划 80/80 成功 |

- **运行记录**：wrapper `plan/run_with_exitcode.py`，PID 22504，`real_run_exit.json` 记录 `returncode=0`、`exit_code_source=subprocess.Popen.wait()/returncode`，开始 2026-12-20 01:56:14、结束 02:31:19，耗时 2105.11 s。
- `run/DONE.json`：`n_success=80`、`n_planned=80`、`n_unique_success=80`、`identical_duplicate_rows=0`、`progress_ok=true`；`progress.json stage=done`、`failed=0`；`run/run.lock` 已释放；`results.jsonl` 80 行 / 80 个唯一 `task_key`。
- 指纹与 plan-only（绝对路径）一致：`5731b5880ce73a02e0a6e7f632f664c9854d7a4ec9470d5e18e6a679c100839e`，计划 80 任务，预估重排调用 80；实际每任务 `rerank=true`、候选深度 30。
- 计划分配合计：A 14、B 32、S 10、S3 24；各组任务数与设计一致，无缺项。

---

## 5. 回答入口接入、离线核验与答案层状态

**答案层真实运行状态：`unmeasured`（真实模型调用 0 次）。** 原因：无本地生成后端，未获得在线 API 费用授权；本轮未发起任何在线回答模型请求，也未修改任何历史缓存。

- 回答题单（`answer/j_answer_tasks.json`，已校验）：30 个任务 = 10 道题 × 3 组合（`A+legacy` 10、`S3+legacy` 10、`S3+structured_graph` 10）；题组：自然 4（heldout `P011:datasets`、`P012:metrics`、`P016:datasets`、`P017:metrics`）、引用正例 4（`cite:P005:title_intent`、`cite:P006:scope_nl`、`cite:P016:scope_nl`、`cite:P017:scope_nl`）、负例 2（`cite:neg:uncovered_P001`、`cite:inbound:P002:who_cites`）；`top_k=5`、`graph_candidate_k=30`。
- 待执行预算/门禁（`answer/j_answer_pending_summary.json`）：`max_model_calls=30`、配置模型 `glm-4.7-flashx`（`.env` 覆盖；`config.yaml` 默认 `glm-4.7-flash`）、单次 `max_tokens=8000`、输出 token 上限 240,000；`online_api_authorized=false`、`local_generation_backend_available=false`。执行需显式授权后使用：
  ```bash
  E:/anaconda/python.exe -B scripts/run_j_answer_batch.py \
    --tasks storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/answer/j_answer_tasks.json \
    --output storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/answer/j_answer_execute.json \
    --cache-path storage/cache/k1_j_llm_responses.json --execute --max-new-calls 30
  ```
- **离线提示词/引用校验**（`answer/offline_answer_check.py`；5 个代表任务，退出码 0，99.84 s；不联网 `CaptureLLM` 占位，非真实回答）：
  - `prompt_check/offline_prompt_check.json`：3 个结构化任务（`P016:scope_nl` S3、`P017:scope_nl` S3、`cite:inbound:P002:who_cites` S3）全部通过——图证据每条 `[graph:...]` 在提示词中**恰好出现 1 次**、编号集合与 trace 结果一致、无 `review_key` 泄漏、无 `UNKNOWN_` 占位；P016/P017 的所有图关系均包含来源论文、关系 `CITES`（来源论文引用目标论文）、目标论文与原始证据。legacy 提示词没有这些结构化方向行，作为对照记录。`P011:datasets` 为 5 条文本证据。负例严格路由 5 文本 / 0 图。
  - `prompt_check/citation_validation_check.json`：使用真实检索证据构造引用；P016/P017 共 3 个图证据测试通过——引用含 `relation_id/relation_type/source_id/target_id/source_name/target_name/direction=source_to_target/direction_verified=true`；合成缺失方向元数据时 `direction_verified=false` 且产生告警“图谱引用缺少有效方向元数据（source_id/target_id/relation_type）”。文本证据引用不带图字段。
  - `prompt_check/cache_strict_mismatch_check.json`：扫描 `storage/cache/` 9 个文件共 57 条历史记录，v8 条目 0；对 5 个已提取提示词计算严格键（model/endpoint/temperature/max_tokens/prompt_version/prompt_digest 且带 strategy/prompt_style 隔离），精确键命中 0、prompt_digest 命中 0；新实验缓存 `storage/cache/k1_j_llm_responses.json` 不存在（0 条）。结论：真实执行时无同输入/模板/模型/参数缓存可回放，按 cache miss 处理。
- **批处理入口 dry-run**：`answer/j_answer_dry_run_subset_tasks.json`（2 题：`P011:datasets|A|legacy`、`cite:P016:scope_nl|S3|structured_graph`）→ `answer/j_answer_dry_run_subset.json`，退出码 0（`answer/batch_dry_run_exit.json`，PID 21700，72.04 s），`ok=2/2`、`pending=0`；本地 `DryRunLLM` 占位 2 次，**非在线调用**（输出 trace 的 `model_name` 显示配置通道名，实际请求为本地占位模型）。
- 说明：离线替身只证明检索→提示词→引用校验→批处理落盘链路可用；**不构成回答正确性、证据支持、引用落地率、拒答或延迟结论**。

---

## 6. Heldout 自然题 14 道：A/B/S3 汇总与逐题差异

真实运行，分母 14 题/策略，gold 为代理标签（verified=false；其中 6/14 题 AI 复核建议 PARTIAL）。

| 策略 | n | Recall@5 | MRR@5 | nDCG@5 | text-budget Recall@5 | 图证据率 | 平均图数 | 平均替换槽位 | 平均耗时 | 相对 A（W/T/L，按 Recall/MRR/nDCG） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| A（hybrid 文本） | 14 | 1.0000 | 0.7167 | 0.7887 | 1.0000 | 0.0000 | 0.0 | 0.0 | 28.43 s | — |
| B（hybrid_kg S0） | 14 | 1.0000 | 0.7167 | 0.7887 | 1.0000 | 0.0000 | 0.0 | 0.0 | 28.37 s | 0/14/0、0/14/0、0/14/0 |
| S3（严格出向+配额3） | 14 | 1.0000 | 0.7167 | 0.7887 | 1.0000 | 0.0000 | 0.0 | 0.0 | 28.33 s | 0/14/0、0/14/0、0/14/0 |

- 14/14 题 S3 与 A 的最终结果 ID 完全相同（B 与 A 亦相同）；自然题在 B 中全部 `no_literal_match`、在 S3 中全部 `strict_blocked_none`（无引用意图），未触发出向图查询。S3 文本槽位损失 0、gold 丢失 0。
- 所有题 Recall@5=1.0，但 7/14 题 gold 未排第 1（MRR<1）：`P014:metrics` MRR 0.200/nDCG 0.387；`P017:datasets` 0.333/0.500；`P015:datasets`、`P015:metrics`、`P016:datasets`、`P019:datasets`、`P019:metrics` 均 0.500/0.631。
- 逐题（A/B/S3 指标一致，故列一份 A 值；S3 图数/替换槽位/一致性见后三列）：

| 题目 ID | 论文 | gold chunk | AI 复核 | Recall@5 | MRR@5 | nDCG@5 | S3 图数 | S3 替换 | S3 结果=A |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| s29_eval19:P011:datasets | P011 | P011:c0056 | SUPPORTED | 1.00 | 1.000 | 1.000 | 0 | 0 | true |
| s29_eval19:P012:datasets | P012 | P012:c0040 | SUPPORTED | 1.00 | 1.000 | 1.000 | 0 | 0 | true |
| s29_eval19:P012:metrics | P012 | P012:c0076 | SUPPORTED | 1.00 | 1.000 | 1.000 | 0 | 0 | true |
| s29_eval19:P013:datasets | P013 | P013:c0066 | PARTIAL | 1.00 | 1.000 | 1.000 | 0 | 0 | true |
| s29_eval19:P014:datasets | P014 | P014:c0089 | SUPPORTED | 1.00 | 1.000 | 1.000 | 0 | 0 | true |
| s29_eval19:P014:metrics | P014 | P014:c0119 | PARTIAL | 1.00 | 0.200 | 0.387 | 0 | 0 | true |
| s29_eval19:P015:datasets | P015 | P015:c0058 | SUPPORTED | 1.00 | 0.500 | 0.631 | 0 | 0 | true |
| s29_eval19:P015:metrics | P015 | P015:c0083 | PARTIAL | 1.00 | 0.500 | 0.631 | 0 | 0 | true |
| s29_eval19:P016:datasets | P016 | P016:c0062 | PARTIAL | 1.00 | 0.500 | 0.631 | 0 | 0 | true |
| s29_eval19:P016:metrics | P016 | P016:c0065 | SUPPORTED | 1.00 | 1.000 | 1.000 | 0 | 0 | true |
| s29_eval19:P017:datasets | P017 | P017:c0264 | SUPPORTED | 1.00 | 0.333 | 0.500 | 0 | 0 | true |
| s29_eval19:P017:metrics | P017 | P017:c0271 | PARTIAL | 1.00 | 1.000 | 1.000 | 0 | 0 | true |
| s29_eval19:P019:datasets | P019 | P019:c0062 | SUPPORTED | 1.00 | 0.500 | 0.631 | 0 | 0 | true |
| s29_eval19:P019:metrics | P019 | P019:c0071 | PARTIAL | 1.00 | 0.500 | 0.631 | 0 | 0 | true |

- 解读边界：heldout 自然题全为 datasets/metrics 两类，6/14 的 AI 复核提示 gold 可能不足以直接回答问题（尤其指标定义）；Recall@5=1 只说明代理 gold chunk 被检索到，**不等于回答正确**。

---

## 7. 引用扩展正例与负例（真实运行）

引用正例 10 题、期望关系合计 **76 条**（P005 2、P006 3、P007 2、P010 3、P016 4+4、P017 24+24、P018 5+5）；候选级召回未测（`unmeasured`）；P017 每道 24 条期望关系受 `top_k=5` 理论上限 5/24=20.83%。

| 策略 | n 正例 | 命中/期望 | 宏召回 | 微召回 | 宏精确率 | 整体精确率 | 题级命中 | 平均图数 | 替换文本槽位合计/均值 | 平均耗时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B（hybrid_kg S0） | 10 | 0/76 | 0.00% | 0.00% | 0.00 | —（无图结果） | 0/10 | 0.0 | 0 / 0.0 | 24.09 s |
| S（严格路由，配额0） | 10 | 10/76 | 23.17% | 13.16% | 0.50 | 1.00 | 5/10（50%） | 1.0 | 0 / 0.0 | 23.95 s |
| **S3（严格路由，配额3）** | **10** | **28/76** | **69.50%** | **36.84%** | **1.00** | **1.00** | **10/10（100%）** | **2.8** | **18 / 1.8** | **23.93 s** |

逐题：

| 题目 ID | 期望 | top5 上限 | B 命中 | S 命中 | S 召回 | S3 命中 | S3 召回 | S3 精确率 | S3 替换槽位 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cite:P005:title_intent | 2 | 2 | 0 | 0 | 0.0000 | 2 | 1.0000 | 1.00 | 2 |
| cite:P006:scope_nl | 3 | 3 | 0 | 2 | 0.6667 | 3 | 1.0000 | 1.00 | 1 |
| cite:P007:title_intent | 2 | 2 | 0 | 0 | 0.0000 | 2 | 1.0000 | 1.00 | 2 |
| cite:P010:scope_nl | 3 | 3 | 0 | 2 | 0.6667 | 3 | 1.0000 | 1.00 | 1 |
| cite:P016:title_intent | 4 | 4 | 0 | 0 | 0.0000 | 3 | 0.7500 | 1.00 | 3 |
| cite:P016:scope_nl | 4 | 4 | 0 | 2 | 0.5000 | 3 | 0.7500 | 1.00 | 1 |
| cite:P017:title_intent | 24 | 5 | 0 | 0 | 0.0000 | 3 | 0.1250 | 1.00 | 3 |
| cite:P017:scope_nl | 24 | 5 | 0 | 2 | 0.0833 | 3 | 0.1250 | 1.00 | 1 |
| cite:P018:title_intent | 5 | 5 | 0 | 0 | 0.0000 | 3 | 0.6000 | 1.00 | 3 |
| cite:P018:scope_nl | 5 | 5 | 0 | 2 | 0.4000 | 3 | 0.6000 | 1.00 | 1 |

- S3 返回的 28 条图关系全部命中期望（无假图）；S 返回的 10 条也全部命中，但仅覆盖 5 道 `scope_nl`（每题 2 条），5 道 `title_intent` 为 0。
- **B 失败机制**：S0 字面实体匹配对 5 道 `scope_nl`（“这篇论文引用了哪些工作？”）无字面匹配（`no_literal_match`）→ 不查图；另外 5 道 `title_intent` 虽匹配并查到图（如 P005 的 2 条），但重排后位于第 21–22 名之外，最终 top-5 图数为 0。S 的严格路由以显式论文范围解析到来源 Paper 实体后 10/10 查到图并进入最终结果；S3 配额再保证最低 3 个图槽（受可用关系数与 `top_k=5` 限制，P005/P007 只能补满 2 条）。

**引用负例（8 条，J 仅跑 B）**：B 最终图关系 0/8、误触发率 0/8；8 条均因 S0 `no_literal_match` 未查图。历史 I_FINAL 的 S（S1 严格路由）负例误触发 0/8（D 为 5/8，5 条分别来自反向/否定/格式/歧义）。**J 未重跑 S/S3 负例**（冻结任务清单仅含 B 负例）：严格路由对负例的拦截效果本轮无新增真实运行证据，只能引用 I_FINAL，登记为限制。

---

## 8. 离线配额消融（S 快照）与 S3 真实一致性

在 10 道引用正例的 S 计划截断前完整有序快照上，调用正式 `src/retrieval/graph_quota.py` 的 `recompute_quota_from_snapshot` 复算，不重跑向量/BM25/重排；离线复算耗时不代表生产延迟，负例无 S 快照故不能从 J 快照复算误触发。

| 配额 | 宏召回 | 微召回 | 命中/期望 | 题级命中 | 宏精确率 | 整体精确率 | 替换槽位合计 | 平均替换槽位 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 23.17% | 13.16% | 10/76 | 5/10 | 0.50 | 1.00 | 0 | 0.0 |
| 1 | 38.08% | 19.74% | 15/76 | 10/10 | 1.00 | 1.00 | 5 | 0.5 |
| 2 | 53.00% | 26.32% | 20/76 | 10/10 | 1.00 | 1.00 | 10 | 1.0 |
| 3 | 69.50% | 36.84% | 28/76 | 10/10 | 1.00 | 1.00 | 18 | 1.8 |
| 5 | 84.17% | 50.00% | 38/76 | 10/10 | 1.00 | 1.00 | 28 | 2.8 |

- 配额 5 的命中 38/76 正好等于 `top_k=5` 与各论文可用关系数的理论上限（各题上限 2,3,2,3,4,4,5,5,5,5 合计 38；宏上限 84.17%）；继续提高配额无法在当前 `top_k=5` 下超过此上限，除非改 `top_k`（本轮不通过增大 top_k 抬高指标）。
- **与 S3 真实运行一致性（10/10 全部通过，`analysis/tables/table07b_quota3_equivalence.csv`）**：每题 S 快照与 S3 快照结果 ID 列表完全相同；离线配额 3 的最终结果 ID、chunk ID、替换文本 ID、启用状态、目标图数均与 S3 真实记录一致。原因标签不同（真实 `quota_gates_passed`，离线 `offline_quota_ablation`），仅作标识，不影响排序；逐题明细见 CSV。该一致说明离线消融可代表 S3 在本轮 10 题上的真实配额效果，但结果仍是所选探针上的证据。

---

## 9. 配额 3 替换约 1.8 个文本槽位对主证据的实际影响

- **Heldout 自然题（14 道 S3）**：替换文本槽位 0，14/14 最终结果 ID 与 A 相同，gold 被替换 0，Recall/MRR/nDCG 变化 0；S3 配额在自然题上无文本代价也无增益。text-budget Recall@5 同为 1.0。
- **引用扩展正例（10 道 S3）**：替换 18 个文本槽位（平均 1.8），全部替换发生在达到最低 3 个图槽时：5 道 `scope_nl` 各替换 1 个（P006 `c0116`、P010 `c0130`、P016 `c0032`、P017 `c0035`、P018 `c0112`）；5 道 `title_intent` 替换 2/2/3/3/3 个（P005 `c0127,c0015`；P007 `c0006,c0017`；P016 `c0015,c0023,c0013`；P017 `c0023,c0010,c0321`；P018 `c0034,c0002,c0018`）。
- 与 S 相比，S3 用 18 个文本槽位换取 +18 条命中（10→28/76，题级命中 5/10→10/10，宏召回 +46.33 个百分点），且新增图关系精确率 1.0（全部为期望关系）。**被替换文本对回答主证据/正确性的实际价值未测**：无授权生成模型；已纳入待执行回答任务（`answer/j_answer_tasks.json` 中 4 道引用正例的 S3 legacy/structured 与 A 对照）在授权后评估。引用扩展探针无 gold chunk，因此无法以 gold 文本重叠直接判断被替换文本是否关键；本报告只给出证据集合变化，不把它包装成回答质量结论。
- 逐题明细与替换 ID：`analysis/tables/table08_quota3_text_slot_impact.csv`、`analysis/j_final_analysis.json → quota3_text_slot_impact`。

---

## 10. 典型与失败案例（真实运行）

| 类型 | 题目/策略 | 现象 | 证据位置 |
| --- | --- | --- | --- |
| 原始图基线零命中 | 引用正例 B，10/10 题 | 5 道 scope 无字面匹配不查图；5 道 title 查到图但被重排挤出 top-5（如 P005 图排第 21/22） | `table10a_cases.csv`、`results.jsonl` |
| 严格路由配额 0 的 title 零命中 | 引用正例 S，5 道 title_intent | 图候选入池但 top-5 无图，仅靠文本最终 0 命中；S 在 5 道 scope 各命中 2 条 | `table05_extension_citation_positive.csv` |
| top-k 上限 | `P017:title_intent`/`P017:scope_nl`（S3） | 期望 24 条，top-5 理论上限 5/24；S3 各命中 3 条（召回 12.5%），精度 1.0，非检索错误而是评测上限 | `table10a_cases.csv`、Table 8 节 |
| Gold 代理不完整 | heldout 6/14 题（P013/P014/P015/P016/P017/P019） | AI 复核 PARTIAL：P014/P015 Hits@1 gold 为表题注；P017 metrics gold 仅列指标名；P016 datasets gold 仅列名称；P013 datasets 相邻块补充 | `gold_review_j.json`、`table10a_cases.csv` |
| 自然题排序非首位 | 7/14 题（P014 metrics 最差 MRR 0.200） | Recall@5=1 但 gold 不在第 1 位；代理指标不能证明答案可读性或正确性 | `table04_heldout_natural_per_question.csv` |
| 回答层未测 | 30 个待执行回答任务 | 真实模型调用 0；离线占位仅验证链路，不代表回答正确性 | `answer/j_answer_pending_summary.json`、`table10b_answer_layer_status.csv` |

---

## 11. 效率与耗时

- 主运行总耗时 2105.11 s（含启动/加载），80 任务逐题耗时合计 2070.2 s（其余为启动等开销）；无任务重试失败或错误记录。
- 按策略（逐任务真实耗时）：A 14 题均值 28.43 s（中位 27.44，范围 18.89–34.50）；B 32 题均值 24.90 s（中位 25.77，13.80–39.17）；S 10 题均值 23.95 s（中位 23.31，13.75–39.00）；S3 24 题均值 26.50 s（中位 26.78，13.58–38.67）。
- Heldout 自然题均值：A 28.43、B 28.37、S3 28.33 s；引用正例均值：B 24.09、S 23.95、S3 23.93 s。图查询/配额在总耗时中占比很小，重排仍是主要耗时；逐题耗时受机器负载影响，不作为生产延迟承诺。
- 实际执行 80 个真实检索任务（冻结计划 80；plan-only 预估 80 次重排调用，上限一致）；无额外矩阵运行。

---

## 12. 覆盖范围、历史参考与局限

| 来源 | 范围 | 计划 | n 题 | Recall@5 | MRR@5 | nDCG@5 | 与本轮等价性 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| **J 本轮** | heldout 自然 14 | A/B/S3 | 14 | 1.0000 | 0.7167 | 0.7887 | 本轮主结果（真实运行，代理 gold） |
| **J 本轮** | 引用扩展正例 10 | B/S/S3 | 10 | 宏召回 0/23.17/69.50%；微召回 0/13.16/36.84% | — | — | 本轮主结果；期望 76；候选级召回未测 |
| **J 本轮** | 引用负例 8 | B | 8 | 误触发 0/8 | — | — | 仅 B；S/S3 负例未跑 |
| I_FINAL 历史 | dev 自然 7 子集 | A,S3 | 7 | 0.8571 | 0.7143 | 0.7517 | **不等价**（历史阶段、dev 子集 7/34、旧记录参数） |
| H 历史 ALL48 | 自然 48（dev+heldout） | A,C,D | 48 | 0.8500 | 0.6722 | 0.7125（修正后） | **不等价**（旧代码、`graph_candidate_k` 非 30、无严格路由、无 B、无阶段快照；H 已看全量汇总） |
| J 覆盖缺口 | dev 34 / all-48 全组合 | — | 0 | — | — | — | **本轮未重跑**（冻结 80 任务预算；未证明可复用，故不混报） |

**局限与未测项（均不另拆验收轮）**

1. **人工 gold 确认 0/48**：AI 建议仅辅助；13 条 PARTIAL（10 指标定义 + 3 数据集）可能高估或低估可回答性；所有指标仍为代理评测（`verified=false`）。heldout 6/14 为 PARTIAL，Recall@5=1 不等于回答正确。
2. **真实回答层未测**：30 个答案任务未执行（无授权在线 API/本地生成模型）；正确性、证据支持、引用准确性、拒答率与回答延迟均未测；缓存 0 严格匹配；离线替身不等于回答质量。
3. **dev 34 / all-48 完整对照缺口**：本轮仅按冻结计划覆盖 heldout 自然 14 + 引用扩展 10 + 负例 8；H/I 历史结果参数与记录不可证明等价，仅作独立参考，不能与本轮直接合并。
4. **负例覆盖**：J 仅实测 B 8 条且全部因 S0 无字面匹配未查图；S/S3 严格路由负例只有 I_FINAL 历史证据（S 0/8）；S3 负例真实运行未开展。
5. **引用扩展探针**：来自 I 轮未使用探针，非独立人工确认金标；候选级召回未测；P017 两条 24 关系题受 `top_k=5` 理论上限 5/24 限制；B 正例 0 命中部分源于基线 S0 解析限制而非“图谱无用”的普遍结论。
6. **文本代价**：S3 在引用正例上平均替换 1.8 个文本槽位；被替换文本对回答的实际价值未测，需授权后回答层同题对照；自然题无替换但全为 datasets/metrics 类。
7. 仅 `scope=paper`、`top_k=5`、既定 BGE 模型与索引；未测 global、其他 k、生产延迟；离线配额消融耗时不是生产耗时；默认配置未切换；`KG_READY` 每次实验需重新确认。

---

## 13. 论文主表与结论

论文可直接使用的 CSV/Markdown 表位于：

- 总览：`analysis/J_FINAL_TABLES.md`（10 个主题；每张表标注真实分母、来源、配置、真实运行/离线复算、人工核验状态）
- CSV：`analysis/tables/table01_design_scope.csv` 至 `table10b_answer_layer_status.csv`（13 个文件，含 `table07b_quota3_equivalence.csv` 等）
- 机器可读汇总：`analysis/j_final_analysis.json`

**可用于论文的结论（检索/代理指标，真实运行）**

1. S3（严格出向路由 + 最低图配额 3）在引用扩展正例上把宏召回从 S 的 23.17% 提升到 69.50%、微召回从 13.16% 到 36.84%、题级命中从 5/10 提升到 10/10、图关系整体精确率保持 1.0；代价是平均替换 1.8 个文本槽位（18/18 新增图关系均为期望关系）。
2. 在 heldout 自然题上 S3 与文本基线 A 的 14/14 最终结果 ID 完全一致（Recall@5=1.0、MRR=0.7167、nDCG=0.7887），无误触发和文本损失；自然题增益为 0，但安全。
3. 原始图谱基线 B 在引用正例上最终图命中 0/76（S0 解析与重排排序双重限制）；配额消融显示配额 5 达到 `top_k=5` 可达上限 38/76（宏 84.17%、微 50.00%），S3 已取得该上限下 73.7% 的命中（28/38）。
4. 离线配额复算与真实 S3 在 10/10 个正例上逐题一致，支持把快照消融作为低成本的配额敏感性分析工具。
5. **不可写入论文作为已证实结论的内容**：回答正确性/引用落地率/拒答改善、人工 gold 正确性、dev 34/all-48 统一对照、S3 负例严格拦截的 J 轮新证据；这些均未测或不等价。

---

## 14. 测试与保护核对

- 开发阶段定向测试（含新增 `tests/test_j_answer_experimental.py` 及缓存/管线/引用路由/引用校验相关套件）：90 项通过。
- 最终完整离线回归：`E:/anaconda/python.exe -B -m pytest tests -q --tb=short --junitxml=.../full_pytest/junit.xml`；wrapper 记录实际 `returncode=0`（`subprocess.Popen.wait()/returncode`，PID 31564，144.84 s）；JUnit：**704 tests，0 failures，0 errors，0 skipped**；产物 `full_pytest/full_pytest_result.json`、`junit.xml`、`full_pytest_exit.json`、标准输出/错误日志。
- 受保护文件 **371/371 哈希前后不变**（见第 2 节）；`gold_review/gold_review_j.*`、`answer/*`、`prompt_check/*`、`analysis/*`、`run/*` 均只写入新实验目录。
- 无数据库写入/重新导入（仅只读查询）；无在线回答模型请求；未改 `config.yaml`；未 commit/push/reset。

---

## 15. 复现命令

```bash
# 0) 只读核对 Neo4j curated_v1（需已启动）
E:/anaconda/python.exe -B scripts/check_neo4j_connection.py

# 1) plan-only（不加载模型；使用绝对路径，指纹须与下列运行一致）
E:/anaconda/python.exe -B scripts/evaluate_kg_retrieval.py \
  --items-file "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/plan/j_final_items.json" \
  --task-spec "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/plan/j_final_task_spec.json" \
  --modes A,B,S,S3 --scope paper --top-k 5 --rerank true --graph-candidate-k 30 --record-stages \
  --root "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800" --run-id run --plan-only

# 2) 真实检索主运行（80 任务；缓存关闭；wrapper 记录实际退出码）
RUN_PREFIX=real_run E:/anaconda/python.exe -B \
  "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/plan/run_with_exitcode.py" \
  "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800" \
  E:/anaconda/python.exe -B scripts/evaluate_kg_retrieval.py \
  --items-file "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/plan/j_final_items.json" \
  --task-spec "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/plan/j_final_task_spec.json" \
  --modes A,B,S,S3 --scope paper --top-k 5 --rerank true --graph-candidate-k 30 --record-stages \
  --root "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800" \
  --run-id run --heartbeat-interval 30 --max-retries 1 --no-warmup

# 3) 离线回答链路核验（不联网替身；5 代表任务）
E:/anaconda/python.exe -B \
  "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/answer/offline_answer_check.py"

# 4) 批处理入口 dry-run（不联网占位；2 题）
E:/anaconda/python.exe -B scripts/run_j_answer_batch.py \
  --tasks "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/answer/j_answer_dry_run_subset_tasks.json" \
  --output "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/answer/j_answer_dry_run_subset.json" \
  --cache-path "storage/cache/k1_j_llm_responses.json" --dry-run

# 5) 分析与论文表（只读结果）
E:/anaconda/python.exe -B \
  "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/analysis/build_j_final_analysis.py"

# 6) 受保护哈希核对
E:/anaconda/python.exe -B \
  "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/analysis/verify_protected_hashes.py"

# 7) 完整离线 pytest（实际退出码由 wrapper 记录；JUnit 核对 704 项）
RUN_PREFIX=full_pytest E:/anaconda/python.exe -B \
  "storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/plan/run_with_exitcode.py" \
  "D:/毕设/Literature_QA_System/storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/full_pytest" \
  E:/anaconda/python.exe -B -m pytest tests -q --tb=short \
  --junitxml="storage/logs/k1_j_retrieval/J_FINAL_20261220_014800/full_pytest/junit.xml"
```

---

## 16. K 阶段建议与最终判断

- **建议保持正式默认配置不变**（`hybrid_kg`/`S0`/配额 0/legacy 提示词），S3 继续作为显式候选策略；是否切换默认留待 K1-K-FINAL 在以下前提满足后决策：真实回答层 30 任务获授权执行并完成同题对照（正确性、证据支持、引用落地、拒答与延迟），以及至少人工确认 heldout gold（特别是 6 条 PARTIAL）。本轮检索证据支持“S3 在引用题上显著提升图关系覆盖且精度 1.0”，但无法替代回答质量证据。
- **K1-K-FINAL 关闭项建议**：
  1. 获取授权后执行 `answer/j_answer_tasks.json`（30 次调用上限，输出 token 上限 240,000），单独评估 S3 替换 1.8 个文本槽位对回答主证据的影响；
  2. 人工复核 48 题（优先 heldout 6 条 PARTIAL 与全部 13 条 PARTIAL），保留原版与修改轨迹；
  3. 视需要补测 dev 34 / all-48 或严格路由 S/S3 负例（注明预算与不可混报历史结果）；
  4. 按授权决定是否切换默认配置、完成问答入口/引用追溯/无图降级验收、归档代码版本、命令、论文表与证据索引，明确 71 条引用边覆盖范围与 154 条未实际应用的 FIX；提交/推送另行授权。
- 可选 K2（实体消歧、结构化修正、方法节点、USES/PROPOSES）另立计划，不计入三轮，不自动启动。
- **最终判断：`PASS_J_WITH_OPEN_ITEMS`**。检索主结果真实、可复现且指纹/退出码/保护核对通过；以下影响结论的缺口尚未关闭：回答层未测、人工 gold 0/48、dev 34/all-48 未重跑且历史不可证明等价、J 负例仅 B。普通限制已登记，不另拆验收轮次；不自动启动 K1-K-FINAL 或 K2。
