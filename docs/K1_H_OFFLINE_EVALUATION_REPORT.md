# K1 H 离线评测报告（K1-G3-H-OFFLINE-FINAL）

- **状态**：`PASS_WITH_OPEN_ITEMS`
- **本机时间**：2026-12-19 约 18:30（Asia/Shanghai）
- **分支**：`opt/phase-k1`
- **HEAD**：`73239997e82b63232aeea961956dba3b1af5ee8c`
- **范围**：G3.0→H0→G3.1→G3.2→H1–H4 离线对照；未改 `config.yaml` 默认模式；未在线 LLM；未写 Neo4j；未 commit/push

---

## 1. 结论摘要

自然问题（gold 48 题）上，`hybrid` 与 `hybrid_kg`（含 S0/S1/S1+意图）在 **paper 范围、top_k=5、同重排** 下的主指标 **Recall@5 完全持平**（全量均值 0.85），图结果未进入最终 top_k=5（`final_graph_nonzero_rate=0`）。S0 在自然问题上实体命中为 0；S1 在有 Curated 覆盖的 paper 上可命中实体（ALL48-C：`matched_entity_ids` 非空 30/48，`entity_hit_rate` 汇总口径 0.625），但重排后图证据排名约 18+，被 top_k=5 截断。

引用专项（独立探针）上，全文候选召回可达 1.0；`top_k` 截断与 `global` 禁止隐含 `paper_id` 行为符合设计。默认模式建议保持 **`hybrid`**；`hybrid_kg` 仅建议用于显式引用意图 + paper 范围场景（见第 18 节）。未改配置。

---

## 2. 环境与代码版本

| 项 | 值 |
| --- | --- |
| OS | Windows 本机（machineId `9aacbb40-e99d-4259-89cd-73251119a36d`） |
| 项目 | `D:\毕设\Literature_QA_System` |
| Python | `E:\anaconda\python.exe` |
| 分支 / HEAD | `opt/phase-k1` / `73239997e82b63232aeea961956dba3b1af5ee8c` |
| 关键未提交实现 | `neo4j_client.py`、`qa_pipeline.py`、`entity_strategy.py`、`evaluate_kg_retrieval.py`、相关测试等（见 git status；本轮未提交） |
| 结果根目录 | `storage/logs/k1_h_offline/` |

---

## 3. 受保护输入指纹（SHA-256）

与 H2 `run_meta.json` 及 E/F 报告核对：

| 对象 | 路径 | SHA-256 | 结果 |
| --- | --- | --- | --- |
| curated entities | `data/graph/curated/v1/entities.json` | `e6ec592d10c7efe2e63623ee2955fd69cb64ee2dc58bb865c05c789f165aa58b` | 与 run_meta 一致 |
| curated relations | `data/graph/curated/v1/relations.json` | `15be76235765388bbbb475a213c3b38ae1cca62e9a30dcc727c5379c5e3706e8` | 一致 |
| curated manifest | `data/graph/curated/v1/manifest.json` | `7bbe5086ae8a2f9c86a2bc79e3b2e35fee2a8fc77b2097c3c692f9a121412bab` | 一致 |
| resolutions | `data/graph/curated/v1/review_item_resolutions.json` | `f3069a0adc1dcaa40446a59aa22239617717fbc24499143d6fb8beffa518caff` | 已记录 |
| gold | `eval/gold.json` | `ecec1ba06ffa31771cbc9b43a5f12a70c7c5be3903a0be83260b34ef45f49194` | 一致 |
| splits | `eval/splits.json` | `a6f823eaa0f5b304d6ef46884fc34edd2fc62bf2dc088196d8f6e815fe697adb` | 一致 |
| config.yaml | `config.yaml` | `6d11dc7ae41ad94f3d4f990edd659e339e6c2196390ecb8ce0f69564d8a330db` | 一致（默认模式未改） |
| decisions | `storage/logs/review_decisions_v1.json` | `ddf06f7ff41d39ddbe9dfbd32eac3e03fc3640667114cfb596afb0b6cbceeab2` | 与 `docs/REVIEW_K1_REPORT.md` 一致 |
| shadow | `data/graph/v2/_shadow/` 下 P001–P019 共 20 项 | 已逐文件重算只读（例 P002=`d6d15ef261f9c8f4cfbcb3f421c2a6d37fd141b30950d4ece87a5a65399f04c2`） | 本轮未修改 |

---

## 4. Neo4j 只读状态

| 项 | 实测 |
| --- | --- |
| 连接 | 真实 bolt 本机，`is_mock=false`，`connected=true` |
| dataset | `curated_v1` |
| entity_count / relation_count | **81 / 71** |
| `verify_dataset_detail` | `ok=true`；物理端点/证据/manifest 错配均为 0 |
| P002 出边抽检 | `neighbors(["P002_PAPER"], outgoing)` → **7** 条 CITES |
| 本轮操作 | 只读；无导入、无写库 |

---

## 5. G3.0 评测仪器

- 独立入口：`scripts/evaluate_kg_retrieval.py`（拒绝覆盖已存在输出目录；落盘 `per_question.jsonl` / `summary.json` / `run_meta.json`）。
- 主口径：混合排名 Recall@k（图占槽）；辅口径：text-budget。
- 图检测：以 `result_id` 前缀 `graph:` 识别；修复 parent expand 丢 metadata 导致的假阴性。
- 探针集：`eval/kg_citation_probe_v1.json`（与自然题分离）。

---

## 6. G3.1 启动降级（独立核对）

代码：`src/pipeline/qa_pipeline.py` `_bootstrap_graph`：

- 真实 URI 且缺凭证 → 拒绝静默 mock。
- `connect()` 失败 → 保留真实客户端身份、记录 `startup_connect_failed`，返回实体供文本通道，不报 `KG_READY`。
- Curated / integrity 失败 → 区分 `curated_load_failed` / `integrity_check_failed`。
- 测试：`test_bootstrap_startup_failure_allows_text_runtime`；方向 `outgoing/incoming/both`。

结论：冷启动失败不再拖垮纯文本检索；本轮实验运行时均为 `KG_READY` + `is_mock=false`。

---

## 7. G3.2 实体策略与引用意图（独立核对）

代码：`src/retrieval/entity_strategy.py`

| 策略 | 行为（实测/测试） |
| --- | --- |
| S0 | 查询串匹配；自然题 48 题命中 0 |
| S1 | paper 范围可定位 `Pxxx_PAPER`；global 不得用隐含 paper_id |
| S2 | 更强消歧路径（探针含同名异 ID 等） |
| `require_citation_intent` | 无引用意图时不走图谱增强（模式 D） |

测试：`test_entity_strategy_s0_s1_s2_and_global_guard` 等。

---

## 8. H0 冻结基线

- 目录：`storage/logs/k1_h_offline/H0_raw_20261219_142800/`（未覆盖）
- 规模：48 题 × {hybrid, hybrid_kg} = 96 行
- 全量：mean_recall_at_5=0.85，entity_hit_rate=0，final_graph_nonzero_rate=0
- **A0≡B0 逐题**：48/48
- 分组：dev 34 题 0.788；heldout 14 题 1.0；P002 12 题 0.817

---

## 9. H2 对照矩阵定义

| 字母 | mode | strategy | require_citation_intent |
| --- | --- | --- | --- |
| A | hybrid | S0 | false |
| B | hybrid_kg | S0 | false |
| C | hybrid_kg | S1 | false |
| D | hybrid_kg | S1 | true |

控制变量：同索引、同重排（rerank=true）、同 top_k；paper vs global 分开跑。

---

## 10. H2 P002 paper（topk5 / topk10）ABCD

### topk5（`H2_P002_paper_topk5_ABCD`，n=12）

| 模式 | Recall@5 | MRR | entity_hit_rate | final_graph_nz | 耗时均值 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 0.8167 | 0.8083 | 0.0 | 0.0 | 26.17 |
| B | 0.8167 | 0.8083 | 0.0 | 0.0 | 26.99 |
| C | 0.8167 | 0.8083 | 1.0 | 0.0 | 26.71 |
| D | 0.8167 | 0.8083 | 0.0 | 0.0 | 26.63 |

配对 B−A / C−A / D−A：improved=0, tied=12, degraded=0。

**B≡A 逐题（topk5）**：12/12；B 的 matched_entity_ids 皆空（S0）。

### topk10（`H2_P002_paper_topk10_ABCD`，n=12）

A/B/C/D：Recall@5=0.8167，Recall@10=0.9167；C 的 entity_hit_rate=1.0，其余 0；图槽全 0。A≡B 的 R@5/R@10 均为 12/12；A≡D R@5：12/12。

---

## 11. H2 ALL48 paper topk5（A/C/D）与 B 证明

### 已跑

| 运行 | 模式 | n | Recall@5 | MRR | entity_hit_rate | final_graph_nz |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `H2_ALL48_paper_topk5_AC` | A | 48 | **0.85** | 0.6722 | 0.0 | 0.0 |
| 同上 | C | 48 | **0.85** | 0.6722 | 0.625 | 0.0 |
| `H2_ALL48_paper_topk5_D` | D | 48 | **0.85** | 0.6722 | 0.0 | 0.0 |

- 逐题：A≡C 48/48；A≡D 48/48；C−A paired tied 48。
- C：matched_entity_ids 非空 30/48，但 final_graph_ranks 全空。
- D：自然题无引用意图 → 匹配 0，回落同 A。

分组（A/C 同值）：dev 0.788；heldout 1.0；covered 0.827；uncovered 0.889。

### B 未单独跑 ALL48 的证明（非省略）

1. H0：A0≡B0 **48/48**。
2. P002 topk5：A≡B **12/12**。
3. P002 topk10：A≡B **12/12**（含 R@10）。
4. 机制：S0 在自然题上 matched_entity_ids=[]，图谱无候选，与 hybrid 一致。

未再启动第二份 48×B 长跑。若需目录级 B 产物，另授权新 run_id 补跑。

---

## 12. H2 global 与 top_k=10 全量对照

| 项 | 状态 | 结果 |
| --- | --- | --- |
| P002 global topk5 A/C | 已完成 `H2_P002_global_topk5_AC` | A=C：Recall@5 **0.6125**；tied 12/12 |
| ALL48 global | **未跑** | 开放项 |
| 非 P002 的 top_k=10 全量 | **未跑** | 仅有 P002 paper topk10 ABCD |
| 探针 global_no_hidden | 已完成 | 10 条 recall/entity 均为 0 |

---

## 13. H3 消融与排名口径差异

早期 `final_graph_count=0` 假阴性：parent expand 丢 metadata；评测改为识别 `graph:` result_id。修复目录：`H3_graph_detect_fix_20261219_161331`。

P002 标题+S1+rerank（本轮 dissection，cand≈30）：融合/重排图排名 **18–24**；top_k=20 保留 **3**；top_k=5 保留 0；关重排 top_k=20 排名 12–18 保留 7。

与 G1/G2「14/16/18/19/22/24/26、保留 4」的差异：归因于 **候选深度/S1 混合/重排集合** 与 **检测口径**，不是图通道变空。自然题 top_k=5 下图仍不进最终列表。

消融：`H3_ablation_P002_20261219_160618`。

---

## 14. H3 引用专项探针

- 目录：`H3_citation_probe_20261219_171502`（PID 7076 自行结束 exit 0；未启动第二进程、未覆盖）
- `n_rows=80`

| 组别 | n | recall_full | recall_final | entity_hit |
| --- | ---: | ---: | ---: | ---: |
| title+S0 topk20 | 10 | 1.0 | 0.812 | 1.0 |
| title+S1 cand50 | 10 | 1.0 | 0.971 | 1.0 |
| title+S1 topk5 | 10 | 1.0 | **0.0** | 1.0 |
| title+S1 topk20 | 3 | 1.0 | 0.345 | 1.0 |
| paper NL 引用+S1 cand50 | 10 | 1.0 | 1.0 | 1.0 |
| paper NL 引用+S1 topk5 | 10 | 1.0 | 0.499 | 1.0 |
| global_no_hidden | 10 | 0.0 | 0.0 | 0.0 |

---

## 15. 离线回答缓存回放

- H0/H2 行无 answer 字段。
- `storage/cache` 下 llm_responses 等 9 个文件；43 道去重自然题题干子串匹配 → **完全匹配 0/43**。
- 结论：无完全匹配回放；未调用在线 LLM。

---

## 16. 回归测试

| 套件 | 数量 | 结果 | 证据 |
| --- | ---: | --- | --- |
| 聚焦历史日志 | 70 | FOCUSED_EXIT:0 | Temp\pytest_focused_out.txt |
| `test_kg_retrieval_evaluation.py` 本轮 | 11 | 11 passed | collect+run |
| 整包 pytest | **630** | FULL_EXIT:0（630 dots） | Temp\pytest_full_out.txt + collect-only 求和 |

不能只看退出码；已用点数与 collect-only 交叉核对。

---

## 17. 覆盖、补测与未测清单

**已完成**：H0；H2 P002 paper topk5/10 ABCD；H2 ALL48 paper topk5 A/C/D；H2 P002 global A/C；H3 消融/检测/探针；G3.1/G3.2 核对；保护哈希；Neo4j 81/71。

**未测**：ALL48-B 目录级产物（已有等价证明）；ALL48 global；非 P002 top_k=10；答案层；gold 人工核实；默认配置切换。

---

## 18. 默认模式建议（不改 config.yaml）

| 建议 | 理由 |
| --- | --- |
| **生产默认保持 `hybrid`** | 自然题无 Recall@5 增益；图未进 top_k=5 |
| **`hybrid_kg` 用于显式引用意图 + paper 范围** | 探针在足够候选下引用边可高召回；global 禁止偷用 paper_id |
| 不要因标题诊断改默认 hybrid_kg | 探针分布 ≠ 自然题；topk 截断仍显著 |
| 配置变更 | **另行授权**；本轮 config 哈希未变 |

---

## 19. 开放项与最终状态

### 开放项

1. gold 全部 verified=false。
2. 无在线回答、无缓存命中 → 答案层未评。
3. Curated 仅 10/19 篇有出边；自然题 S0 触发为 0。
4. ALL48 global / 全量 top_k=10 未跑；ALL48-B 仅等价证明。
5. 默认 top_k=5 下自然题无图槽。
6. G3/H 实现未提交（需用户授权 git bot）。

### 最终状态

**`PASS_WITH_OPEN_ITEMS`**

---

## 附录 A — 结果目录

H0_raw_20261219_142800；H2_P002_paper_topk5_ABCD；H2_P002_paper_topk10_ABCD；H2_ALL48_paper_topk5_AC；H2_ALL48_paper_topk5_D；H2_P002_global_topk5_AC；H3_ablation_P002_20261219_160618；H3_graph_detect_fix_20261219_161331；H3_citation_probe_20261219_171502。

## 附录 B — 复现注意

评测脚本拒绝覆盖已存在目录；禁止并行第二 probe；完成以 PID + 终端 exit + summary 确认；比较历史排名先分清检测口径与检索行为。
