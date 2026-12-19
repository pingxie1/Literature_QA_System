# K1-I-FINAL 策略选择与复现报告

## 1. 结论摘要

**最终结论：`PASS_I_READY_FOR_J`。**

- 严格路由 `S` 修复了原 `D` 的负例误触发：在 8 条负例上，最终图证据误触发率由 **62.5%（5/8）降为 0%（0/8）**；在 10 条引用正例上，`S` 与 `D` 的最终结果 ID **10/10 完全一致**，正例收益不变、无额外文本槽位损失。
- 在 `S` 的完整有序候选快照上，用正式配额算法离线比较最低配额 0、1、2、3、5：引用正例宏平均召回率依次为 **26.75%、36.79%、46.83%、60.24%、73.73%**，题级命中率在配额 ≥1 后均为 **100%**，图关系整体精确率均为 **100%**；代价是每个正例平均替换文本槽位依次为 **0、0.5、1.0、1.8、3.0**（共 5 个槽位）。
- 冻结 **严格出向路由 S + 最低图配额 3（即 `S3`）** 作为 J 阶段配对评测的候选策略；保留 `S`（严格路由、配额 0）作为低文本代价回退与敏感性对照。这是开发集候选策略，**正式默认配置不变**。
- 自然题上 `A` 与 `S3` 的 7/7 最终结果 ID 和文本槽位完全一致（Recall@5 0.8571、MRR@5 0.7143、nDCG@5 0.7517，图证据 0 条，文本损失 0），严格路由未误伤自然问题。
- `S3` 的真实运行与离线快照复算在 3/3 个实测任务上最终结果 ID、chunk ID 与替换文本完全一致。
- 完整离线回归 pytest **696 项通过，0 失败、0 错误、0 跳过，实际退出码 0**。
- 未修改正式配置、gold、splits、引用探针、Curated v1、历史 H/I 报告与历史实验目录；未联网调用回答模型，未写数据库，未提交或推送。

---

## 2. 基线、环境与保护范围

- 时间（Asia/Shanghai）：2026-12-20 凌晨
- 项目：`D:\毕设\Literature_QA_System`
- Python：`E:\anaconda\python.exe`
- Git：branch `opt/phase-k1`，HEAD `73239997e82b63232aeea961956dba3b1af5ee8c`（本轮未 commit/push/reset/切分支；仓库保留原有未提交修改）
- 继承基线：`PASS_H5_READY_FOR_I_CACHE_DISABLED`（H5 报告 SHA-256 `e5662ae8f0fc4eeade98355dd60d6f2d30e3290d7069718cfa2f835712fc0f6f`）与 I1 历史结果
- 本轮实验目录：`storage/logs/k1_i_retrieval/I_FINAL_20261220_010332/`
- 缓存：保持 `CACHE_DISABLED`（`enable_rerank_cache=false`）
- 正式 `config.yaml`：仍为 `hybrid_kg`、`S0`、图最低配额默认 0、结构化图证据默认关闭

**受保护文件前后哈希核对 13/13 未变**：`config.yaml`、`eval/gold.json`、`eval/splits.json`、`eval/kg_citation_probe_v1.json`、Curated v1 三个 JSON、`docs/K1_H5_FINAL_ACCEPTANCE_REPORT.md`、`docs/K1_I1_CITATION_ROUTING_REPORT.md`、历史 I1 目录下 `results.jsonl`/`tasks.jsonl`/`summary.json`/`DONE.json`。记录位于实验目录 `protected_hashes_before.json` 与 `protected_hashes_after.json`。

---

## 3. I1.1 修正内容

| 问题 | 本轮实现 |
| --- | --- |
| 任务类型混淆 | 任务记录分离 `data_source`（原始题集来源）与 `task_type` / `task_case`；`citation_probe` 区分 `citation_positive` / `citation_negative`，自然题为 `natural`。评测汇总按任务组分别给出真实分母、自然题指标块与引用专项指标块 |
| 候选深度和指纹 | 任务记录实际 `vector_candidate_k`/`bm25_candidate_k`/`rerank_candidate_k`（重排开启时为 30）与请求 `top_k=5`；`last_candidate_depth` 记录请求上限、各通道实际返回、RRF/范围过滤/去重/配额/截断前后数量。指纹补入 `graph_quota.py` 哈希、解析后的策略计划、有效任务清单摘要、有效严格意图与配额参数、候选深度、`record_stages`、任务清单 SHA-256 |
| 中间排名缺失 | `last_retrieval_stages` 保存截断前完整有序候选快照（含各阶段排名与配额前列表）；离线配额复算直接复用正式 `apply_graph_min_slots` |
| 结构化提示词 | 新增 `PROMPT_VERSION_STRUCTURED_GRAPH="qa-answer-v8-structured-graph-unique-id"`；图证据正文不再重复 `[graph:relation_id]`，正式编号只在 EVIDENCE 头出现一次；缺失值回退真实 `source_id`/`target_id`，不填 `UNKNOWN` 占位；`review_key` 仅后台保留、不进入模型可见正文；旧版 `qa-answer-v6-direct-citations` 仍为默认路径，结构化呈现为实验选项 |
| 意图路由与续跑 | 新增严格策略 `S`/`S3`：在访问出向图前要求明确出向意图、显式有效论文范围、唯一来源 Paper、图谱可用；反向、否定、格式、歧义、无意图均以 `strict_blocked_*` 拦截；global 不使用标签中的 `paper_id`；未覆盖论文或图谱故障保留文本检索；严格拦截时不调用 `graph_search`，不触发 Neo4j。补齐 Q3/S3 已完成任务续跑不重新推理的回归 |

严格路由解析结果示例：`cite:inbound:*` → `strict_blocked_inbound`；`cite:negated:*` → `strict_blocked_negated`；`cite:format:*` → `strict_blocked_format`；`cite:ambiguous:*` → `strict_blocked_ambiguous_query`；`cite:neg:no_intent_body` → `strict_blocked_none`；`cite:neg:uncovered_P001` → `strict_paper_scope_unmapped_or_ambiguous`；合法出向且唯一来源实体 → `strict_outbound_paper_scope_source_entity`。

---

## 4. I1 历史结果复算（不重新推理）

- 命令：`scripts/evaluate_kg_retrieval.py --root storage/logs/k1_h_offline --run-id I1_20261219_235119 --summary-only --summary-out-root <实验目录>/i1_recompute`
- 输出：`i1_recompute/I1_20261219_235119__recompute_h5_metric_v2_full_gold_idcg_20261220_010339/summary_recompute_h5_metric_v2_full_gold_idcg.json`
- 关键参照核对全部为真：
  - `D`：正例 4、负例 2；宏平均召回 32.14%、微平均 14.29%、命中 4/28、题级命中率 0.5、宏平均精确率 0.5、微平均精确率 1.0
  - `Q3`：正例 4、负例 2；宏平均召回 52.68%、微平均 39.29%、命中 11/28、题级命中率 1.0、替换文本槽位合计 7
  - `A`：自然题 2 条，召回 1.0；`C`：负例 1 条（误触发 1）
- 原 I1 目录与报告未回写、未修改。

---

## 5. 真实图谱与提示词核验

- 核验文件：`prompt_check/prompt_graph_check.json`
- Neo4j 只读连接可用：`KG_READY`，`is_mock=false`；Curated v1 共 81 个节点、71 条 CITES、10 个 `_PAPER` 实体。
- 通过真实 `graph_search` 与 `build_prompt` 检查两组图证据：
  - P002：`P002_R025`、`P002_R034`、`P002_R042`、`P002_R043`、`P002_R050`
  - P008：`P008_R018`、`P008_R023`、`P008_R040`、`P008_R055`、`P008_R138`
- 结果：每条 `[graph:...]` 在结构化提示词中**恰好出现一次**；`review_key` 未泄漏；无 `UNKNOWN` 占位；来源/目标名称、方向与原始证据均存在；`all_checks_passed=true`。
- 说明：该核验只验证提示词证据呈现完整性与可追溯字段，不等价于在线回答质量提升。

---

## 6. 真实检索运行记录

### 6.1 预冻结题单与任务规模

- 主运行题单：`plan/i_final_items.json`，19 个问题（7 道自然开发题 + 6 条 I1 引用题 + 6 条新增补充负例）；补充题单 `plan/i_final_supplement_items.json` 读取冻结的引用探针原文件（只读）中的 6 条引用正例：`cite:P004:title_intent`、`cite:P004:scope_nl`、`cite:P006:title_intent`、`cite:P007:scope_nl`、`cite:P008:scope_nl`、`cite:P010:title_intent`。
- 新增负例独立保存于 `plan/i_final_supplement.json`（结构/类型/问题/空期望/未人工核验说明），原始 `eval/kg_citation_probe_v1.json` 未改。负例覆盖：无意图正文、无覆盖论文、反向中英文、否定指令、格式问句、歧义（指代与多论文 ID）。
- 配置：`scope=paper`、`top_k=5`、`rerank=true`、`graph_candidate_k=30`、文本候选实际 30、`record_stages=true`、缓存关闭。
- 有效计划：`A=(hybrid,S0,false,0)`、`D=(hybrid_kg,S1,true,0)`、`S=(hybrid_kg,S,true,0)`、`S3=(hybrid_kg,S3,true,3)`。
- 总真实检索 **53 个任务**（预算 40–55）：主运行 41（D 12、S 12、S3 10、A 7），补充运行 12（D 6、S 6）。合并后引用题含 10 条正例 + 8 条负例，自然题 7 道（A 与 S3）。

### 6.2 运行、指纹与退出码

| 运行 | 任务数 | PID | 起止时间 | 耗时 | 实际退出码 | 指纹 |
| --- | ---: | ---: | --- | ---: | ---: | --- |
| 主运行 `run` | 41 | 28816 | 01:08:21–01:24:09 | 947.78 s | 0 | `0acde53398267f77a27af46a33b9f541ea900a4ed378e72fdfda48aa4ea7e638` |
| 补充运行 `run_supplement` | 12 | 32264 | 01:24:15–01:29:24 | 309.06 s | 0 | `63b06dc506d62b3076cbbb4dc9c6b0a71b172f3b242d43072c13f8cacff12c68` |

- 退出码来源均为 `subprocess.Popen.wait()/returncode`，记录于 `real_run_exit.json`、`real_run_supplement_exit.json`。
- 绝对路径 `--plan-only` 指纹与运行元数据一致：`plan/plan_only_abs.stdout.json`、`plan/plan_only_supplement_abs.stdout.json`。相对路径与绝对路径会因指纹包含任务清单路径字符串而不同，续跑请使用同一绝对路径。
- 模型加载约 25.5 s（主运行）与 24.73 s（补充运行）；缓存关闭，`KG_READY`。
- 每个任务 `vector_candidate_k=bm25_candidate_k=rerank_candidate_k=30`、`graph_candidate_k=30`、`requested_top_k=5`，均已归档到任务记录与 `last_candidate_depth`。
- 续跑核验：对已完成主运行以原绝对路径命令执行 `--resume`，`resume_fingerprint_gate {"ok": true}`，`resume_unique_success=41`、`pending=0`，输出 `ALREADY_DONE_NO_REWRITE`，退出码 0；核对的 7 个结果/任务/汇总文件字节哈希未变。证据：`analysis/resume_check.stdout.log`、`analysis/run_pre_resume_hashes.json`。

---

## 7. D 与 S 引用题对照

合并主运行与补充运行，D/S 各 18 个引用任务（10 正例 + 8 负例）：

| 指标 | D（S1，配额 0） | S（严格出向，配额 0） |
| --- | ---: | ---: |
| 正例题数 | 10 | 10 |
| 宏平均召回率 | 26.75% | 26.75% |
| 微平均召回率 | 15.15% | 15.15% |
| 图关系命中 / 期望（按题累计） | 10 / 66 | 10 / 66 |
| 题级命中率 | 50%（5/10） | 50%（5/10） |
| 宏平均精确率 / 微平均精确率 | 0.5 / 1.0 | 0.5 / 1.0 |
| 负例误触发率 | **62.5%（5/8）** | **0%（0/8）** |
| 替换文本槽位合计（正例均值） | 0（0） | 0（0） |
| 平均耗时（每任务） | 21.19 s | 21.08 s |

- 正例逐项：`D` 与 `S` 的最终结果 ID **10/10 完全一致**；5 条 `scope_nl` 各命中 2 条（P002/P004/P005/P007/P008），5 条 `title_intent` 各命中 0 条（P002/P004/P006/P008/P010）；差异仅来自路由，非配额。
- 负例逐项：`D` 在 `cite:inbound:P002:who_cites`、`cite:negated:P002:no_refs`、`cite:format:P002:ref_format`、`cite:ambiguous:P002:two_papers`、`cite:ambiguous:P002:multi_ids` 上各出 2 条图结果；`S` 全部 0 条并给出对应 `strict_blocked_*` 原因。英文反向问句、无意图正文、无覆盖论文在 `D` 上已为 0，`S` 继续保守拦截。
- 真实耗时（逐任务均值）：A 26.44 s、D 21.19 s、S 21.08 s、S3 25.11 s；各计划耗时为逐题记录统计，不构成生产延迟对比。

---

## 8. 离线最低图配额消融（基于 S 快照）

在上游路由、范围和候选深度固定的 `S` 截断前完整有序快照上，用正式 `apply_graph_min_slots` 离线复算，**不重新检索**。负例误触发在全部配额下均为 0。

| 配额 | 宏平均召回 | 微平均召回 | 命中 / 期望 | 题级命中率 | 宏精确率 | 微精确率 | 正例平均替换文本槽位 | 替换总槽位 | 正例剩余文本槽位 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 26.75% | 15.15% | 10/66 | 50% | 0.5 | 1.0 | 0 | 0 | 5.0 |
| 1 | 36.79% | 22.73% | 15/66 | 100% | 1.0 | 1.0 | 0.5 | 5 | 4.5 |
| 2 | 46.83% | 30.30% | 20/66 | 100% | 1.0 | 1.0 | 1.0 | 10 | 4.0 |
| 3 | 60.24% | 42.42% | 28/66 | 100% | 1.0 | 1.0 | 1.8 | 18 | 3.2 |
| 5 | 73.73% | 60.61% | 40/66 | 100% | 1.0 | 1.0 | 3.0 | 30 | 2.0 |

- 配额 3 逐项：P002 scope 3 条（替换 1）、P002 title 3 条（替换 3）、P005 scope 2 条（仅 2 条可用，替换 0）、P008 title 3 条（替换 3）、P004 title 3 条（替换 3）、P004 scope 3 条（替换 1）、P006 title 3 条（替换 3）、P007 scope 2 条（替换 0）、P008 scope 3 条（替换 1）、P010 title 3 条（替换 3）。
- 上限受 `top_k=5` 与各论文可用出向关系数限制，例如 P005/P007 只有 2 条合法关系，配额 3/5 无法补满；P002 理论上限为 5/7。配额提高的召回收益伴随文本槽位被替换，被替换文本对回答的价值尚未衡量。
- **快照一致性**：真实 `S3` 的 3 个引用任务（P002 scope_nl、P002 title_intent、P008 title_intent）与离线快照复算的最终结果 ID、chunk ID、替换文本 ID **3/3 完全一致**，配额原因均为 `quota_gates_passed`。其余配额为离线快照复算，不声称端到端延迟或线上等价性。
- 耗时说明：配额复算只做列表重排，不测量检索耗时，不能作为生产加速或开销结论。

---

## 9. 自然题 A 与 S3 对照

7 道开发自然题（`s29_eval19:P001:metrics`、`P003:datasets`、`P002:metrics`、`P005:datasets`、`P008:datasets`、`P010:metrics`、`P018:metrics`；覆盖论文 P002/P005/P008/P010/P018，无覆盖 P001/P003）：

| 指标 | A（hybrid 文本） | S3（严格路由+配额 3） |
| --- | ---: | ---: |
| Recall@5 | 0.8571 | 0.8571 |
| MRR@5 | 0.7143 | 0.7143 |
| nDCG@5 | 0.7517 | 0.7517 |
| 平均图证据数 | 0 | 0 |
| 平均文本槽位数 | 5.0 | 5.0 |
| 最终结果 ID 一致 | 7/7 | 7/7 |
| 文本槽位一致 | 7/7 | 7/7 |
| 误触发 / 文本损失 | 0 / 0 | 0 / 0 |

- 7 道自然题均被严格路由判为无出向引用意图（`strict_blocked_none`）或 `strict_paper_scope_unmapped_or_ambiguous`，不进入图检索，因此 A 与 S3 结果完全相同。
- 逐题缺口：P018:metrics 召回 0；P005:datasets 与 P010:metrics 的 MRR@5 为 0.5。属既有文本检索表现，与本轮严格路由无关。

---

## 10. 限制与未测项

1. **开发诊断样本**：引用正例 10 条来自 `eval/kg_citation_probe_v1.json`（`verified=false`，非人工金标），负例 8 条含 6 条本轮补充且同样未人工核验；不能据此声称总体统计显著或生产最优。
2. **仅检索层**：未调用在线回答模型，未测回答正确性、引用在答案中的准确率与拒答；文本槽位被图证据替换后的回答收益/损失未知。
3. **配置范围**：只测 `scope=paper`、`top_k=5`、重排开启、`graph_candidate_k=30`、既有模型与索引；其他 k、scope、模型或候选深度需重新检索，不能外推。
4. **默认策略未变**：`config.yaml` 仍为 `hybrid_kg`/`S0`/配额 0/旧提示词；`S`/`S3`、结构化图提示词均为显式实验选项，是否改变默认配置留待 J 结果与 K 阶段决策。
5. **图谱覆盖与可用性**：Curated v1 只有 71 条 CITES、10 篇来源论文；P001/P003 等无覆盖论文无法提供图证据。本轮 `KG_READY` 依赖当前运行中的 Neo4j 实例，J 阶段每次实验前必须重新确认。
6. **提示词检查范围**：仅离线核验 P002/P008 两组真实图证据，不代表在线生成质量或全部关系覆盖。
7. **指纹路径**：指纹包含任务清单路径字符串，相对/绝对路径命令指纹不同；续跑须复用同一绝对路径与任务清单。
8. **运行环境**：耗时含模型调用与单任务开销，仅作开发集成本参考；快照复算耗时不是生产延迟。

---

## 11. 测试与保护核对

- 完整离线回归：`E:/anaconda/python.exe -B -m pytest tests -q --tb=short --junitxml=<实验目录>/full_pytest/junit.xml`
  - 时间：2026-12-20 01:30:58–01:33:15，耗时 137.4 s
  - 结果：**696 passed，0 failed，0 error，0 skipped，实际退出码 0**（JUnit 读取 tests=696）
  - 记录：`full_pytest/full_pytest_result.json`、`stdout.log`、`stderr.log`、`junit.xml`
- 本轮新增 8 项回归（`tests/test_i1_citation_routing.py` 共 23 项）：严格解析与拦截、严格管线不调用图谱/global 不使用 paper_id/图谱降级、结构化提示词单编号且不泄漏 review_key、快照复算与正式配额一致、任务生成深度与类型分离、混合汇总真实分母、指纹包含 `graph_quota.py` 与有效配置、Q3/S3 已完成任务续跑不重新推理。
- 相关子集（`test_i1_citation_routing.py`、`test_h5_eval_reliability.py`、`test_kg_retrieval_evaluation.py`、`test_pipeline_retrieve.py`、`test_pipeline_runtime.py`、`test_pipeline.py`）在新增测试前 86 项通过，新增测试后 `test_i1_citation_routing.py` 23 项通过。
- 受保护文件 13 项前后哈希一致；`docs/K1_I_FINAL_REPORT.md` 为本轮唯一新增报告；历史 I1 报告与实验目录保留。

---

## 12. 复现命令

工作目录 `D:\毕设\Literature_QA_System`，以下命令使用本轮实验目录绝对路径：

```bash
# 1) I1 历史复算（不重新推理）
E:/anaconda/python.exe -B scripts/evaluate_kg_retrieval.py \
  --root storage/logs/k1_h_offline \
  --run-id I1_20261219_235119 \
  --summary-only \
  --summary-out-root "D:/毕设/Literature_QA_System/storage/logs/k1_i_retrieval/I_FINAL_20261220_010332/i1_recompute"

# 2) 主运行（41 任务；退出码由 wrapper Popen.wait() 记录）
E:/anaconda/python.exe -B scripts/evaluate_kg_retrieval.py \
  --items-file "D:/毕设/Literature_QA_System/storage/logs/k1_i_retrieval/I_FINAL_20261220_010332/plan/i_final_items.json" \
  --task-spec "D:/毕设/Literature_QA_System/storage/logs/k1_i_retrieval/I_FINAL_20261220_010332/plan/i_final_task_spec.json" \
  --modes A,D,S,S3 --scope paper --top-k 5 --rerank true --graph-candidate-k 30 \
  --record-stages \
  --root "D:/毕设/Literature_QA_System/storage/logs/k1_i_retrieval/I_FINAL_20261220_010332" \
  --run-id run --heartbeat-interval 30 --max-retries 1 --no-warmup

# 3) 补充运行（12 任务）
E:/anaconda/python.exe -B scripts/evaluate_kg_retrieval.py \
  --items-file "D:/毕设/Literature_QA_System/storage/logs/k1_i_retrieval/I_FINAL_20261220_010332/plan/i_final_supplement_items.json" \
  --task-spec "D:/毕设/Literature_QA_System/storage/logs/k1_i_retrieval/I_FINAL_20261220_010332/plan/i_final_supplement_task_spec.json" \
  --modes D,S --scope paper --top-k 5 --rerank true --graph-candidate-k 30 \
  --record-stages \
  --root "D:/毕设/Literature_QA_System/storage/logs/k1_i_retrieval/I_FINAL_20261220_010332" \
  --run-id run_supplement --heartbeat-interval 30 --max-retries 1 --no-warmup

# 4) 完整离线回归
E:/anaconda/python.exe -B -m pytest tests -q --tb=short \
  --junitxml="storage/logs/k1_i_retrieval/I_FINAL_20261220_010332/full_pytest/junit.xml"
```

- 计划的 `--plan-only` 指纹核验文件：`plan/plan_only_abs.stdout.json`、`plan/plan_only_supplement_abs.stdout.json`（需与真实运行相同的绝对路径参数）。
- 离线和汇总分析脚本与输出：`analysis/analyze_i_final.py`、`analysis/i_final_analysis.json`、`analysis/analyze_stdout.log`。
- 真实运行的进程封装与退出码记录：`plan/run_with_exitcode.py`、`real_run_launch.json`、`real_run_exit.json`、`real_run_supplement_launch.json`、`real_run_supplement_exit.json`。

---

## 13. J 阶段建议

1. **冻结候选策略用于 J 配对评测**：`S3`（严格出向路由 + 最低图配额 3），并保留 `S`（配额 0）作为低文本代价敏感性对照；与 `A` 文本基线及 `B` 原始图谱基线按计划做配对对照，优先 `paper / top_k=5`、分报 dev 34 与 heldout 14。
2. **先人工复核 gold 与题意**：现有 10 条引用正例为未人工核验探针，J 阶段按计划复核 48 题原文、gold chunk 与依据，区分人工确认与待核；heldout 不用于继续调参，并披露 H/I 阶段已查看全量汇总的暴露范围。
3. **回答层评测单独报告**：在授权与预算具备时，同题对照回答正确性、证据支持、引用准确性与拒答；未具备条件则交付检索结果并明确答案层未测。特别关注配额 3 替换 1.8 个文本槽位对回答的实际影响，以及被替换文本是否影响问题主证据。
4. **保留正式默认配置**：J 与 K 阶段再依据结果决定是否切换默认策略；本轮不修改 `config.yaml`。
5. **运行前置检查**：每次真实检索前确认 Neo4j `KG_READY` 与 `is_mock=false`；复用相同模型、索引、候选深度与绝对路径任务清单；保持缓存禁用与单写入者、心跳和逐题持久化；不执行 K2。

---

## 14. 最终判断

- 结论：**`PASS_I_READY_FOR_J`**
- 依据：I1.1 五项统计/追溯/意图问题均已修复并有回归覆盖；真实检索 53 任务全部退出码 0；严格路由消除 62.5% 负例误触发且不改变正例与自然题结果；离线配额消融与 3/3 真实 `S3` 结果一致；完整离线回归 696 项通过、退出码 0；受保护文件未变；候选策略 `S3` 与回退 `S` 已明确冻结。
- 登记限制（不影响进入 J）：开发集探针非人工金标、未测在线回答质量、仅覆盖 `paper/top_k=5`、默认配置未切换、图谱覆盖与 Neo4j 可用性需在 J 重新确认。本轮到此停止，不自动启动 K1-J-FINAL、K1-K-FINAL 或 K2。
