# K1-I1 引用路由与图关系最低配额验收报告

## 1. 基线、环境与代码版本

- 时间（Asia/Shanghai）：2026-12-19 夜～2026-12-20 凌晨
- 机器：方舟（Windows）
- 项目：`D:\毕设\Literature_QA_System`
- Git：branch `opt/phase-k1`，HEAD `73239997e82b63232aeea961956dba3b1af5ee8c`（本轮未 commit/push/切分支）
- Python：`E:\anaconda\python.exe`
- 继承基线：`PASS_H5_READY_FOR_I_CACHE_DISABLED`
- H5 正式报告 SHA-256：`e5662ae8f0fc4eeade98355dd60d6f2d30e3290d7069718cfa2f835712fc0f6f`
- 实验结果目录：`storage/logs/k1_i_retrieval/I1_20261219_235119/`
- 正式评测落盘（执行器默认根）：`storage/logs/k1_h_offline/I1_20261219_235119/`（已归档复制到上述 I1 目录 `run_official/`）

## 2. H5 继承状态和保护范围

- 完整离线 pytest 本轮：**688** 项，真实退出码 **0**（原 673 + I1 新增 15）
- 缓存：继续 `CACHE_DISABLED`（未启用正式结果缓存 / rerank cache）
- 未修改：`config.yaml`、`eval/gold.json`、`eval/splits.json`、`eval/kg_citation_probe_v1.json`、Curated v1、正式 decisions、工作表、shadow、历史 H 报告
- 未做：48 题全矩阵、80 条引用专项、在线模型回答、Neo4j 写入/重导入、K1-I2 启动

## 3. 原图谱检索问题分析

1. **图关系易被 top_k 截断**：`rerank_results` 只重排有 `chunk_id` 的文本槽；图结果融合去重后位置通常保持，但若 RRF 后落在 top_k 外即被截断。**不能**归因于 BGE 给图关系低分（图结果未送入 BGE）。
2. **D 组在 title 型引用问法上可能最终 0 条图证据**：本轮 `cite:P002:title_intent` / `cite:P008:title_intent` 的 D 均为最终图数 0，但图候选实际存在（Q3 可补入）。
3. **提示词完整性**：`build_prompt` 使用 `evidence or content`。当 `evidence` 非空时，`content` 中的 `A -[CITES]-> B` 描述被掩盖；若 `evidence` 仅是正文标记，则更严重。
4. **实验记录 hops**：生产 `graph_search` 使用 `config.graph_max_hops`（2），旧评测任务指纹曾写死 `graph_hops=1`。本轮改为记录配置跳数与实际传入跳数。

## 4. 实际检索链路

原始问题 → 查询扩展 → 实体匹配/引用意图 → Vector/BM25/Graph → RRF → paper 范围过滤 → 去重 → 文本重排 → **（I1 新增）图最低配额** → top_k 截断 → 父块扩展 → `build_prompt` → 引用校验。

主要参数（本轮实验）：`scope=paper`，`top_k=5`，`rerank=true`，`graph_candidate_k=30`，`rrf_k=60`，`graph_max_hops` 配置=2，实际传入=2，CACHE_DISABLED。

## 5. A/B/C/D/Q3 定义与控制变量

| 组 | mode | entity | require_citation_intent | graph_min_slots |
|---|---|---|---|---|
| A | hybrid | S0 | false | 0 |
| B | hybrid_kg | S0 | false | 0 |
| C | hybrid_kg | S1 | false | 0 |
| D | hybrid_kg | S1 | true | 0 |
| E | 与 C 等价（禁止并列为独立消融） | | | |
| **Q3** | hybrid_kg | S1 | true | **3** |

控制变量：D 与 Q3 的主要差异仅为最低图配额。正式 `config.yaml` 未改默认策略。

## 6. 最低图配额算法和边界处理

实现：`src/retrieval/graph_quota.py` + `QAPipeline.retrieve(..., graph_min_slots=0)`。

启用门禁（同时满足）：出向引用意图（`classify_citation_intent==outbound`）、显式 paper_id、S1 唯一定位来源 Paper、`KG_READY`、存在合法出向图候选。

算法：在重排之后、截断之前；目标数=`min(graph_min_slots, top_k, 可用唯一图关系数)`；不足则按既有排序从 top_k 外补图，优先替换原 top_k 末尾文本；不扩大 top_k、不复制 relation_id、不虚构未召回边。`graph_min_slots=0` 完全保持原序。

## 7. 图证据提示词完整性检查

- 新增可选 `structured_graph_evidence`（默认 false，不影响 D/Q3 检索对比）。
- 结构化版本：`PROMPT_VERSION_STRUCTURED_GRAPH=qa-answer-v7-structured-graph`。
- 直播核验（P002 真实 `graph_search`）：metadata 含 source/target 名称；结构化提示词含 CITES 方向与目标标题；legacy 路径优先 `evidence`，会丢掉 `content` 中的关系箭头句式。
- **结论**：结构化呈现作为独立实验选项有效；不得把提示词检查表述为在线答案质量提升。

## 8. 自然问题配对结果

题目：`s29_eval19:P002:metrics`、`s29_eval19:P008:datasets` × A/D/Q3。

| 题 | A Recall@5 | D | Q3 | 最终图数 |
|---|---|---|---|---|
| P002:metrics | 1.0 | 1.0 | 1.0 | 全 0 |
| P008:datasets | 1.0 | 1.0 | 1.0 | 全 0 |

Q3 因无出向引用意图未启用配额（`no_outbound_citation_intent`）。小样本自然题未见文本指标下降。

## 9. 引用专项配对结果

| 题 | D 图数/正确 | Q3 图数/正确 | 关系召回 D→Q3 | 说明 |
|---|---|---|---|---|
| cite:P002:scope_nl | 2/2 | 3/3 | 2/7 → 3/7 | 配额补 1 |
| cite:P002:title_intent | 0/0 | 3/3 | 0/7 → 3/7 | D 被截断，Q3 拉回 |
| cite:P005:scope_nl | 2/2 | 2/2 | 2/2 → 2/2 | 仅 2 条出边，目标被 min 限制为 2 |
| cite:P008:title_intent | 0/0 | 3/3 | 0/12 → 3/12 | D 被截断，Q3 拉回 |

配额保证覆盖目标（min_slots=3）≠ top_k 理论召回上限 `min(5,|E|)/|E|`。P002 上限 5/7；配额 3 只保证至少争取 3 个槽位。

## 10. 负例与降级结果

| 题 | C | D | Q3 |
|---|---|---|---|
| cite:neg:no_intent_body | 最终图 2（误触发） | 0 | 0（`no_outbound_citation_intent`） |
| cite:neg:uncovered_P001 | — | 0 | 0（`source_paper_not_uniquely_resolved`） |

说明：C 无 `require_citation_intent`，正文题仍可能因 S1+paper_id 出图——这是原 C 语义，不是 Q3 引入。Q3 未对无意图/无覆盖伪造关系。

反向/否定/格式意图：新增 `classify_citation_intent`；正式图检索仍只作出向。D 基线 `detect_citation_intent` 未收紧，避免冒充原基线。

## 11. 图证据进入上下文的阶段变化

典型 title_intent（P002/P008）：配额前 top_k 全文本；配额后替换末尾 3 个文本为图关系，最终图数=3。scope_nl（P002）：D 已有 2 图，Q3 再补 1。P005：候选仅 2，前后均为 2。

## 12. 文本结果损失及潜在副作用

- Q3 在补图时会替换原 top_k 末尾文本（title_intent 各替换 3 条）。
- 本轮自然题无替换（未启用配额）。
- 引用正例关系精确率：进入最终的图关系均为期望集合内正确边（未见错误边混入）。
- 小样本不得外推总体显著性。

## 13. 耗时和运行可靠性

- Neo4j：本机 `E:\neo4j\litqa-local` 以 `neo4j console` 后台拉起（Windows 服务未安装，`neo4j start` 失败）；只读核验 paper_label=81、CITES=71、source_papers=10、`is_mock=false`；运行时 `KG_READY`。
- 真实 19 任务：PID 28736；`build_runtime` 约 30.1s；单题约 14–34s；全部成功落盘。
- plan-only：19 唯一任务，指纹 `67606881...`。
- 注：执行器默认把 run 写到 `storage/logs/k1_h_offline/<run_id>`；已归档到 I1 目录。

## 14. 自动化及完整回归测试

- 新增 `tests/test_i1_citation_routing.py`（15）
- 相关回归：通过
- 完整离线 pytest：PID 25864，2026-12-20 00:16:18–00:18:25（Asia/Shanghai）
  - 真实退出码：**0**（`subprocess.Popen.wait()/returncode`）
  - JUnit：tests=688，failures=0，errors=0，skipped=0
  - 证据：`storage/logs/k1_i_retrieval/I1_20261219_235119/full_pytest/`

## 15. 受保护哈希（本轮后复读）

- config.yaml：`6d11dc7ae41ad94f3d4f990edd659e339e6c2196390ecb8ce0f69564d8a330db`
- gold.json：`ecec1ba06ffa31771cbc9b43a5f12a70c7c5be3903a0be83260b34ef45f49194`
- splits.json：`a6f823eaa0f5b304d6ef46884fc34edd2fc62bf2dc088196d8f6e815fe697adb`
- kg_citation_probe_v1.json：`39e3af1b2aafefaf14616489192fc764d9c4b4c22cffa1a055ea7ea6fb9f4b64`
- K1_H5_FINAL_ACCEPTANCE_REPORT.md：`e5662ae8f0fc4eeade98355dd60d6f2d30e3290d7069718cfa2f835712fc0f6f`

## 16. 论文可用实验表和结论边界

**可写**：开发集诊断表明，在 paper 范围 + 出向引用意图下，最低图配额 3 能提高被 top_k 截断的正确 CITES 进入率；自然题未观察到 Recall@5 下降；无意图时配额不启用。

**不可写**：总体显著、生产默认应开启、答案质量已提升、误触发率已被单负例标定。

## 17. K1-I2 扩展实验设计及预计成本

建议 I2（需另行授权）：
1. 扩大引用正例/负例与更多来源论文；
2. 对比 `graph_min_slots∈{1,2,3,5}` 与 top_k∈{5,10}`；
3. 结构化提示词 A/B（仍离线为主，在线回答另开）；
4. 评估文本槽被替换对自然题的影响（更大样本）；
5. 预计真实检索 40–80 任务，约 20–40 分钟（含模型加载）。

门禁：I1 工程验收通过；正式默认策略仍保持关闭配额，直至 I2/J 证据充分。

---

## 最终结论

**PASS_I1_READY_FOR_I2**

工程实现与门禁通过；小规模开发集显示 Q3 对引用正例有可观察收益，支持进入扩展验证。不自动启动 I2。
