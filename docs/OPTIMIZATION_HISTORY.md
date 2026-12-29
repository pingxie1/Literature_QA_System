# 优化历史

本文合并此前分散的设计稿、实施计划、阶段报告与验收记录，保留各轮优化做了什么、关键实测指标、核心配置/复现方式与结论边界。当前能力、限制与测试口径见 [PROJECT_STATUS.md](PROJECT_STATUS.md)；552 条 K1 图谱复核的逐条裁决原件见 [REVIEW_K1_REPORT.md](REVIEW_K1_REPORT.md)（同时为 `build_curated_graph.py` 默认输入）。已提交的旧报告可从 Git 历史读取。工作区独立计划的归档位置与任务对照见第 15 节。

日期均为 2026 年。数字来自当时本机实测，口径不同的结果不能直接横比。

## 1. 切块与抽取基线（12-13 至 12-14）

实施前工程只有早期切块和演示图谱。设计稿确定了 v3 父子块、表格/图注/公式/参考文献分型、证据可引用性门禁，以及 PROPOSES 与 USES 不得混用。实施计划按 P-1、M0–M6 推进。

当时基线约为 31 项测试、19 篇可入库、7902 个旧切块。随后落地证据字段黑名单、父块接入检索但不覆盖子块正文、版本化产物目录。切块契约稳定为：子块是检索单元，父块只提供位置上下文。

## 2. 检索、引用与切块专项（S23–S30，12-14 至 12-16）

| 轮次 | 做了什么 | 结论 |
|---|---|---|
| S23 | 数字/指标必须落在所引子块；按 `paper_id` 过滤；接入本地 BGE-M3 与 reranker 代码路径；短残渣默认不进索引 | 代码完成。当时本机尚未实跑真实 BGE。测试约 365 项通过 |
| S26 | 诊断 P002 Q4：FEVER 的 label accuracy 定义句 `c0055` 能进候选池，但重排后落到第 30 | 瓶颈在重排，不在召回 |
| S27 | 日志不可写时降到 stderr；模型相对路径锚定工程根。对照通道保底补位 | 运行时修复保留。保底方案会挤掉其他题的 gold，未采用 |
| S28 | 不改权重，试验融合补位、分数混合、子查询、句级重排；改为逐句内联引用 | 检索侧方案均未采用。提示词升到内联引用，校验按句核对证据 |
| S29 | 离线检索 A/B、过引用剥离、429 熔断与可恢复批处理；扩展到 19 篇 38 题 | 检索方案无净增益。19 篇 hybrid+rerank 的 gold 检索 top5 为 33/38、top30 为 36/38。自动 gold 仍需人工看 |
| S30 | 正文实质短句低于 180 字也可入索引（`substantive_short_min_chars=90`） | 与 S29 总体持平。`P002:c0028` 重新可索引，但未进 top5。`c0055` 的切块变体全部失败。切块版本定为 `v3_s30`：6423 子块、1372 父块、3622 可索引 |

S30 诊断点名了若干 19 篇评测题未进 top5。这些题后来在泄漏扫描中从留出集移入开发集，记录在 `eval/splits.json`。

## 3. 阶段 1–3 基线（12-16）

在真实 BGE 权重上，用 P002 开发 5 题、留出 5 题做了 BM25 / vector / hybrid / hybrid+rerank 对照。这是小样本，不能外推总体优劣。shadow 图谱 19 篇通过 R1–R13（2059 实体、1916 关系），但仍有 479 条待复核。当时 mock 导入拒绝 609 条关系，且本机尚未配置 Neo4j。

## 4. 检索、评测与问答收口（阶段 A–G，12-16 至 12-17）

| 阶段 | 做了什么 | 结论 |
|---|---|---|
| A | 冻结模型清单；把评测迁到 `eval/gold.json`（48 题，dev 34 / heldout 14）；公开 `retrieve`；评测脚本支持 global/paper、区间和续跑 | 泄漏扫描确认留出集已被部分看过。当时 gold 全部 `verified=false` |
| B | 串行延迟基线；修复 RRF 合并 `entity_ids` 的缺陷；向量检索约 90 倍加速 | 默认 RRF 保持不变。测试 445 项通过 |
| C | 离线修参考文献解析与规范化；登记名称红旗和重复目标 | 内存复跑匹配数 1654→1691。shadow 原文不回写。人工结论仍全部为空 |
| D | P002 固定 12 道开发题做真实问答诊断 | 12 题跑完。模型改为 glm-4.7-flashx 后无限流。结果只作诊断，不是正式准确率 |
| E | 容忍声明引用外层空白或一对方括号；裁剪后同步正文与引用列表 | 阶段 D 缓存离线回放后 12 题均可作答。未改检索默认值 |
| F | 受控比较 rerank `batch_size`；LLM 默认超时 60s→120s | `batch_size=8` 使固定 12 题平均重排约降 30%，top5 与 gold 命中不变 |
| G | 检索召回分层诊断；等价日期归一；指标定义不足则拒答 | 无候选同时满足召回门槛，保留阶段 F 默认检索配置。测试 528 项通过 |

阶段 A–G 的默认检索后来仍被 K1 沿用为文本基线。正式问答默认模式在 K1 交付时为 `hybrid_kg`。

## 5. 从 shadow 图谱到 Curated v1（12-16 至 12-19）

模拟入库拒绝的 609 条全部是 CITES。适配器原先把正文里的短引用标记填进主证据字段，完整参考文献条目没有进入校验。改为优先选用参考文献原文后，1916 条关系全部写入 mock，重复导入新增数为 0。

P001–P003 试点后，把“引用是否成立”和“目标名称是否要改”拆开。全库筛出 73 条引用候选，加上 479 条抽取告警，共 552 个复核键。正式裁决为 342 条确认、210 条驳回。73 条候选中确认 71 条、驳回 2 条。479 条告警中确认 271、驳回 208；确认项里 117 条 KEEP、154 条 FIX。FIX 仍只是处置建议，没有自动改图。

Curated v1 按确认关系回查 shadow，得到 81 个 Paper、71 条 CITES，覆盖 10 篇来源论文的部分出边。本机 Neo4j 实例 `litqa-local`（2026.10.2）按 `dataset_id=curated_v1` 导入。重复导入后节点、关系和属性快照一致。当前查询最有把握的范围是单篇论文的已确认出向引用。

## 6. 图谱检索、路由与回答（K1 H–K 交付基线，12-19 至 12-20）

H 阶段在 48 道自然题、限定论文、取前 5 条时，文本与图谱策略的 Recall@5 同为 0.8500。图结果即使召回，也常被重排挤出前五。审计后把 nDCG 口径改为按完整去重 Gold 计算，三组 nDCG@5 从 0.7231 修正为 0.7125。

H5 修复评测执行器：任务清单先冻结，成功键唯一，中断可恢复，Windows 下改用唯一临时文件写入。正式实验继续禁用结果缓存。

I 阶段收紧路由：只有论文范围能唯一定位、且问题明确询问该文出向引用时，才启用严格策略 S。开发集比较图配额后冻结 S3（严格路由、至少保留 3 个图槽）。原 D 策略在 8 条负例上误触发 5 条，S 为 0/8。

J 阶段 80 次真实检索（BGE-M3 + bge-reranker-v2-m3）：14 道留出自然题上 A/B/S3 的 Recall@5 同为 `1.0000`、MRR@5 `0.7167`、nDCG@5 `0.7887`（图进入与替换均为 0）。10 道引用正例（76 条按题累计期望关系）对比：

| J 10 道引用正例 | 按题累计命中 | 宏召回 | 微召回 | 题级命中 | 整体精确率 | 平均替换槽位 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B（原始图谱） | 0/76 | 0% | 0% | 0/10 | — | 0 |
| S（严格路由） | 10/76 | 23.17% | 13.16% | 5/10 | 1.0 | 0 |
| S3（严格路由 + 最低 3 图槽） | **28/76** | **69.50%** | 36.84% | **10/10** | **1.0** | 1.8 |

K 阶段 10 道冻结题 × 3 组（A+legacy、S3+legacy、S3+structured_graph，glm-4.7-flashx，温度 0，max_tokens 8,000）共 30 次唯一 HTTP 请求（本机交付根目录 `storage/logs/k1_k_final/K_FINAL_20261220_030200/`，可单独交付 `K1_thesis.zip`）：24 次有效（17 份实答、7 份拒答）、5 次超时、1 次截断。盲评结果：

| 组别 | 有效 | 实答 | 2/1/0 分 | 实答均分 | 合理拒答/拒答 | 超时/截断 | ID 合规/实答 |
| --- | ---: | ---: | --- | ---: | ---: | --- | ---: |
| A + legacy | 8 | 7 | 6 / 1 / 0 | 1.86 | 1/1 | 2/0 | 7/7 |
| S3 + legacy | 8 | 5 | 5 / 0 / 0 | 2.00 | 1/3 | 2/0 | 3/5 |
| S3 + structured_graph | 8 | 5 | 3 / 2 / 0 | 1.60 | 2/3 | 1/1 | 5/5 |

三组均得实答仅 4 题，不能据此推断回答质量显著提升；当时暴露 P012 `Hit@1` 定义误拒与 P006 英文句末年份误判两项校验缺口（后续于 V4 修复）。交付结论为 **`PASS_K1_ENGINEERING_WITH_OPEN_ITEMS`**，完整离线测试 721 项通过。

48 道评测题随后由双 Agent 对照原始 PDF 复核（31 SUPPORTED / 16 PARTIAL / 1 UNSUPPORTED，开发 23/10/1、留出 8/6/0），用户授权将两次均为 SUPPORTED 且终判一致的 31 题标为项目确认（非真人专家标注）。离线表图复现脚本：`scripts/k_final_tables.py` 与 `scripts/run_j_answer_batch.py --dry-run`。

## 7. 页码映射（12-22）

清理模块为每篇正文交付同名 `.pages.json`。活动切块版本推进到 `v3_s30_pages`：19 篇、462 页，6423 个子块和 1372 个父块都有 PDF 页码。引用支持多页和印刷页。可索引块的编号、索引文本和向量与 `v3_s30` 相同。协议与复现见 [CORPUS_INGEST.md](CORPUS_INGEST.md)。

## 8. 图谱抽取 V2 与 V3（12-23 至 12-25）

分两轮离线完成 20 篇语料（含新增 P020 OpenScholar 与安全增量切块 `v3_s30_pages_p020`）的全量图谱重建，抽取全程不调用外部 LLM API，语义核验沉淀为版本化核验表 `data/graph/aliases/v2/P*.json`。

### 8.1 V2 抽取与 K1 对照（12-23）

- **范围与结构**：覆盖 20 篇正式语料，扩展 6 类实体（Paper、Author、Method、Task、Dataset、Metric）与 7 类关系（AUTHORED_BY、PROPOSES、USES、APPLIED_TO、USES_DATASET、EVALUATES_WITH、CITES），放宽 `PROPOSES` 允许指向论文新提出的数据集与指标，所有关系证据回填 PDF 物理页码。
- **验收数据**：旧 shadow 为 19 篇 2,059 实体 / 1,916 关系；V2 增至 **2,452 实体、2,411 关系**（1,893 Paper、182 Author、160 Method、83 Dataset、88 Metric、46 Task；56 条 PROPOSES 含 37 方法 / 14 数据集 / 5 指标），20/20 篇通过 R1–R13 且 0 错误 0 警告。
- **引用与 K1 一致性**：旧 19 篇 `CITES` 由 1,654 增至 1,784（按 1,810 书目块计覆盖率 `91.4% → 98.6%`），P020 为 72/75 条；73 条历史 K1 裁决全部一致（71/71 确认引用找回、52/52 改名生效、2/2 驳回未复现）。重复执行 SHA-256 一致，全量测试 735 项通过。

### 8.2 V3 质量收口、全局实体与 Curated v2（12-23 至 12-25）

- **阶段 A（质量收口与基线召回）**：支持核验表显式 `applied_to` 裁决、孤立节点清理（R14，非论文孤立节点清零，综述外部任务记入 `scope_excluded`，6 条引用争议获确认暂不连边）及来源×复核置信度分级（结构化种子 508、正文及显式任务裁决 75、引用匹配 1,871、未裁决共现 0；高置信 699、中置信 1,755、低置信 0）。P001 外部人工基线 8 类（Method 10/10、AUTHORED_BY 8/8、PROPOSES 1/1、USES 8/8、USES_DATASET 6/6、EVALUATES_WITH 4/4、APPLIED_TO 5/5、CITES 48/48 IoU=1.0）全部 **100% 召回**。
- **阶段 B（全局实体归并与被引题名清洗）**：落地“逐篇原名保真 + 全局概念 `INSTANCE_OF` 投影”双层拓扑及 R15 校验，显式区分 `alias`（同义别名）与 `variant`（子集/规模/升级版，如 `WebQSP → WebQuestions`、`open Natural Questions`、`Llama 3.1 → Llama 3`、`GPT-4 Turbo → GPT-4`）并维护禁止归并黑名单。跨 ≥2 篇共享的方法/数据集/指标规范实体由 **33/268 升至 38/247**（方法 20/128、数据集 11/51、指标 7/68；含任务共 39/276）。清洗被引题名末尾出版年份后，全局 Paper 由 1,426 归并至 1,374，跨 ≥2 篇共享 Paper 由 233 增至 260（保留不同作者版本的 MS MARCO）。
- **阶段 C（`curated_v2` 导入与 36 题开发探针）**：本机 `litqa-local` 隔离导入 `curated_v2`（20 篇、2,441 实体、2,454 关系、276 全局概念、368 `INSTANCE_OF`，总计 2,717 节点 / 2,822 边，实库回读 0 冲突，v1 81/71 复验不变）。新增五类关系查询路由；36 道开发集关系探针（`v3_s30_pages_p020`，BM25 + Neo4j RRF）：不用图谱与 `curated_v1` 均为 `Hit@5 = 17/36`、`Hit@10 = 18/36`，`curated_v2` 达 **`Hit@5 = 35/36`、`Hit@10 = 36/36`**（前 10 覆盖全部目标论文 `36/36`）。全量测试通过 834 项。
- **抽检与原文核验签字**：初轮 370 行工作表含 6 行引用人工确认与 364 行同 Agent 自审（另附 35 条原文复查）。2026-12-25 在此基础上按 7 类关系固定种子（`seed=20261225`）每类抽 25 条组成 175 行抽检表 `storage/logs/kg_v3_human_spot_check.csv`，经用户授权由代理逐条对照原文与 PDF 页码完成核验签字（7 类全部 `25/25`、0 翻转、0 `PROPOSES/USES` 混淆，95% Wilson 下界均为 **`0.8668`**；全表 370 行累计签字 181 行）。同时修复 `scripts/apply_review_decisions.py` 对同篇重复书目题名（P008、P012）按 `quotes` 消歧，幂等回写至 `data/graph/aliases/v2/P*.json`。**口径边界**：属用户授权代理原文核验签字，非真人专家独立标注。
- **核心复现命令**：
  ```powershell
  python -X utf8 scripts/extract_graph.py --all --chunks-version v3_s30_pages_p020
  python -X utf8 scripts/build_curated_graph.py --version v2 --validate-only
  python -X utf8 scripts/import_curated_graph.py --version v2 --verify-only
  python -X utf8 scripts/evaluate_kg_retrieval.py --relation-probe --top-k 10
  ```

## 9. 语料复核自动化 V2 与 P021 质量专项（12-23 至 12-24）

针对 P020 与 P021（SciRAG）实战暴露的书目续块/目录边界、附录示例污染、HTML 表格粘连与修订后页码丢失问题，推进上游（`../语料清理与复核系统/`）与本仓库联动的治理闭环与 P021 离线回放：

- **下游落地（T0–T7 / R1–R3）**：实现正式目录写保护（`src/corpus/isolation.py`）、复核元数据校验（`review_metadata.py`）、T1 书目逻辑映射消费（含旧 ID 可追踪关联）、T3 附录用途检索/引用作用域隔离（隔离 P020 E.4 示例区，数字标记展开事件由 89 降至 4）、T4 复合贡献多实体候选、以及交付完整性校验与 P021 显式论文清单隔离回归（`tests/test_p021_ingest.py`）。
- **P021 离线回放验收（Q1–Q8 离线回归）**：
  - 审计报告往返解析与截断/重复块阻断全部通过；历史由 `EXTRA-7–10` 补录的 4 张问题表（Table 1/2/4/7）均在预审前检出，已修复正式稿不重复报错；`EXTRA-14` 引文残留 `(Lewis et al., (2020)` 检出并生成勘误建议（历史正式稿保持原状，建议后续重制时对照 PDF 物理第 1 页/印刷页 6440 修正为 `(Lewis et al., 2020)`）；
  - P021 原 16 个未定位行逐行处置：原 420 行零退化，11 个含内容行（行 38、92–94、179、184–187、732、848）经 PDF 文本补定位，5 个纯代码围栏（行 64、80、714、796、836）保留空页码（原始口径 `431/436`、内容口径 `431/431`），下游 348 块均有可定位内容；
  - P001–P020 回归 20/20 通过，旧 19 篇 6,423 子块与 1,372 父块整对象相等，全量测试通过 849 项。P021 仅完成隔离验证，未合入正式语料与图谱；后续基于 P021/P022 实战新发现的 7 类共性缺口已于 V2.1 完成治理（见第 14 节）。

## 10. 定义与术语专用通道及 Curated v3 上线配置（12-24）

针对 S26/S30 遗留的短定义句重排压制瓶颈，落地 M1–M4 并更新默认上线配置：

- **单一事实源离线构建与 `curated_v3`**：离线生成结构化定义索引（`v3_s30_pages` 19 篇 121 条：42 方法 / 2 组件 / 77 指标；`v3_s30_pages_p020` 20 篇 132 条：44 方法 / 2 组件 / 86 指标），100% 通过原文与页码核验，20 篇产物连续重建 SHA-256 一致。扩展图谱 `RelationType.DEFINED_AS` 并隔离投影导入 `curated_v3`（20 篇、**2,443 逐篇实体、2,456 业务关系、278 全局概念、370 `INSTANCE_OF`**，实库回读 0 冲突），含 2 条高置信组件架构边（`P002_R118`: DPR → Bi-Encoder `P002:c0028` p.3；`P002_R119`: BART-large → seq2seq transformer `P002:c0032` p.3）。
- **在线门禁与绕行插槽**：新增负例熔断意图门禁（`definition_intent.py`）、轻量 `DefinitionSearcher` 与 Reranker 绕行插槽（`definition_quota.py`，`SourceType.DEFINITION`，ID 格式 `def:<chunk_id>`，默认 `max_slots=2`），坚持原子块物化原则（不以摘要覆写原文），支持 `hybrid_kg` 复用 `curated_v3` `DEFINED_AS` 并在断库时自动回退本地索引。
- **真实 BGE-M3 + `bge-reranker-v2-m3` 评测（`hybrid`，Top-5）**：

| 数据集与配置 | Recall@5 | nDCG@5 | 备注 |
| --- | ---: | ---: | --- |
| 开发集 34 题，关闭 | 0.7882 | 0.6812 | 基线 |
| 开发集，仅方法与组件 | 0.7956 | 0.6932 | — |
| 开发集，含指标 | **0.8544** | **0.7303** | 20 道非定义题 Top-5 零变化，34 题零退化；`P002:c0028` 由第 18 升至第 1 |
| 留出集 14 题，关闭 / 开启含指标 | **1.0000 / 1.0000** | **0.7887 / 0.7887** | 单次盲测零退化；探针 17 正例全中、14 负例 0 误触发 |

- **在线问答与默认启用**：3 道 P002 在线问答小样本复核（RAG 检索器/生成器、DPR 架构、BART-large 定义）全部通过，引用校验 0 错误 0 警告，全部精准落点 PDF 第 3 页。全量测试通过 859 项。随后将 `config.yaml` 默认配置切换至 `neo4j.dataset_id=curated_v3` 与 `retrieval.definition_channel.enabled=true`。
- **核心复现命令**：
  ```powershell
  python -X utf8 scripts/build_definitions.py --chunks-version v3_s30_pages_p020
  python -X utf8 scripts/extract_graph.py --version v3 --all --chunks-version v3_s30_pages_p020
  python -X utf8 scripts/build_curated_graph.py --version v3 --validate-only
  python -X utf8 scripts/import_curated_graph.py --version v3 --verify-only
  python -X utf8 scripts/evaluate_definition_channel.py --split dev --top-k 5
  ```

## 11. V1–V4 实库联调、P020 上线切换与质量债收口（12-25）

- **V1 实库联调与三路 RRF 图饥饿修复**：`litqa-local` 三套投影（`curated_v1` 81/71、`curated_v2` 2,441/2,454、`curated_v3` 2,443/2,456）只读复验全通。联调发现线上三路 RRF `[vector, bm25, graph]` 下双路重叠文本块得分（约 `2/61`）压制单路关系图命中（约 `1/61`），导致全库关系题图命中被截断；在 `src/pipeline/qa_pipeline.py` 中对 `curated_v2`/`curated_v3` 结构化关系路由启用受控关系图槽位保护，修复后 `"哪些论文用了 WebQSP？"` 实库完整返回 P011/P014/P015/P016 四篇，`FEVER` 返回 P002/P010；P002 定义/组件问答与断库降级均验证通过。
- **V2 P020 上线切换与留出回归**：`scripts/build_vector_index.py` 新增 `--incremental-from`，核对模型配置与索引文本一致后逐位复用前 19 篇 3,622 条向量并增量编码 P020 新增 513 块（总 4,135 条）；`data/chunks/ACTIVE` 切换至 `v3_s30_pages_p020`（7,182 子块、1,555 父块、4,135 可索引）。14 道留出集回归维持 `Recall@5=1.0000 / nDCG@5=0.7887`（原 `gold.json` 口径）零退化，P020 实测命中正文与图谱且无 E.4 示例污染。
- **V3 独立留出关系评测**：新增 24 题零重叠留出集 `eval/kg_relation_heldout_v1.json`（单篇 15 / 角色辨析 3 / 跨篇聚合 3 / 拒答对照 3）及 `scripts/evaluate_kg_heldout.py`。真实 BGE-M3 + BM25 + 重排同口径对比（Top-10）：`none`、`v1`、`v3` 三组正例均达 `Hit@5 = 21/21`、`Complete@5 = 19/21`、`Hit@10 = 21/21`、`Complete@10 = 20/21`（95% Wilson `[0.8454, 1.0000]`）；`v3` 零退化并在 `20/21` 道正例前十名中返回 51 条带明确关系类型的结构化图证据（旧日志复算为 19 题 47 条，12-26 复跑新增 HREL09 4 条）。12-25 旧模型 `glm-4.7-flashx` 配对问答因连续 120s 超时熔断，次日换新模型重跑完成（见第 12 节）。
- **V4 历史质量债收口**：
  - 修复 `src/generation/citation_validator.py` 两项 K1 遗留误拒：支持 `Hit@1`/`Hit@k` 参数化指标与通用定义句匹配；修正数字边界以放行英文句末年份（如 `Peters et al., 2018.`）同时仍拦截小数/千分位/编造年份，51 项引用边界测试全通。
  - 生成修订版 `eval/gold_v2.json`（原 `eval/gold.json` 保持不变），按双 Agent PDF 复核证据处置 17 道 PENDING 题（replace 1 / supplement 13 / mark_abstain_expected 3，仍属非真人专家标注）。同排名敏感性复算：H 开发集 34 题 `R@5/MRR@5/nDCG@5` 为 `0.7417 / 0.6868 / 0.6557`（原 `0.7882 / 0.6539 / 0.6812`），J 留出集 14 题为 `0.8976 / 0.8095 / 0.7878`（原 `1.0000 / 0.7167 / 0.7887`）。

## 12. 问答稳定性升级、两跳共享概念与 V3-B 配对问答（12-26）

默认生成模型升级为 `glm-5.3-flash`（`reasoning_effort=low`，不传 `thinking`），落地沿 `KGGlobal` 的两跳共享概念检索（保留双方关系与引文），并完成发布验证与 V3-B 配对补测：

- **24 题同模型配对问答（`v3_s30_pages_p020`，Top-5，跳过响应缓存）**：
  - **初跑（12-26 本地 CPU 重排）**：`none` 与 `curated_v3` 全部 48 次调用均成功，按预设规则均通过 **21/24（87.5%）**（同过 19、同错 1、各自独过 2）：角色辨析 `2/3 → 3/3`（`v3` 恢复 HREL16）；跨篇聚合 `1/3 → 2/3`（`v3` 恢复 HREL19，HREL20 两组均因题集误含 P006 判错）；单篇 `15/15 → 13/15`（`v3` 的 HREL04 改写“4500 万”、HREL08 增写“4 选 1”被校验裁剪）；拒答/明确否定均为 `3/3`。仅 `v3` 在 10 题最终引用了 14 条图证据。
  - **边界修复与勘误复跑（12-27 云端重排 + `glm-5.3-flash low`，日志 `storage/logs/kg_heldout_v3_paired_qa_v2.json`）**：在 `citation_validator.py` 补齐严格中英文大数量级等价（`45M` ↔ `4500 万`）与中文多选题型等价（`4-way` ↔ `4 选 1`），并勘误 `eval/kg_relation_heldout_v1.json` 中 `HREL20`（移除 `P006_clean.md` 明确声明 *"was not used in our experiments"* 的 P006，仅保留 `P001`/`P009`）。全量 24 题重跑 48/48 均成功（总耗时 3m46s）：`none` 通过 **22/24**（正例 `20/21`、`Complete@5=20/21`，漏跨篇 `HREL19`，端到端均值 `4.36s`）；`curated_v3` 通过 **23/24（95.8%）**（**正例 `21/21` 100%、单篇 `15/15`、角色 `3/3`、跨篇 `3/3`、`Complete@5=21/21`**，10 题最终引用 15 条图证据，端到端均值 **`4.00s`**；两组共同未过项为 `HREL23`，因否定句含问句中 `GPT-4` 数字被校验裁剪，余句仍正确指出生成器为 `BART-large`）。注：属规则自动判分，不代表人工语义准确率。
- **7 题示例与引用校验补充修复**：首轮 10 次（Q1–Q3 各 2 次、Q4–Q7 各 1 次）60s 超时 `0/10`，模型耗时均值 `3.477s`（2.12–4.69s），但暴露本机 CPU 重排均值 `67.58s`（端到端 `71.92s`，首问加载 `26.65s`、热查询中位 `75.97s` / P95 `93.29s`）的瓶颈。随后修复集合逗号、比较缩写 `vs.` 与章节号/标题元数据匹配，追加 Q2/Q3 共 4 次离线回放删句均降为 0。
- **K 阶段冻结回放与严格路由复验**：对 K 阶段 24 份原始响应只读重放，回答/拒答由 `17/7` 改善至 `20/4`（恢复 P012 S3 两模板与 P006 S3 legacy 等 5 份正文）；真实 `curated_v1` 上 S/S3 跑 8 道负例均为 `0/8` 误触发；3 次断开 Neo4j 客户端后下次检索均自动恢复 `KG_READY`。全量测试通过 925 项。

## 13. 云端重排 API 接入与持久化分数缓存（12-26）

针对第 12 节暴露的本机纯 CPU 运行 `bge-reranker-v2-m3` FP32 导致单题平均重排 67.58s（占端到端 94%）的性能瓶颈，落地云端标准 `/rerank` 接口与可验证持久化分数缓存：

- **云端重排适配器（`ApiReranker`）**：在 `src/retrieval/reranker.py` 新增 `ApiReranker`、`normalize_rerank_url()` 与统一工厂 `build_reranker()`，兼容 SiliconFlow / Jina / 智谱 / 百炼 / Cohere / vLLM 等标准 `POST /rerank`（支持 `results`、`output.results`、`data` 响应结构与 `relevance_score`/`score`）；严格校验返回 `index` 完整覆盖 `0..N-1` 且无重复；仅对 `429`/`408`/`5xx` 与瞬时网络异常执行有限指数退避重试，禁用重定向、零密钥回显、缺配置时启动期抛出 `DependencyError` 拒绝静默降级。接入 `build_runtime()` 与 `scripts/evaluate_kg_heldout.py`。
- **可验证持久化分数缓存（`RerankScoreCache`）**：升级 `src/retrieval/rerank_cache.py` 支持原子 JSON 落盘（默认 `storage/cache/rerank_scores.json`，FIFO 上限 5,000，损坏容错），SHA-256 缓存键完整覆盖查询、候选文本、模型、精度、后端及 `endpoint_digest`（切模型/后端/端点自动失效，不存密钥与明文 URL，图谱槽位不参与缓存）。
- **配置与一键回退**：`config.yaml` 默认保持 `provider: local` 与 `cache_enabled: true`（不破坏纯离线默认行为），在 `Settings.redacted()` 对 `api_key` 脱敏，`scripts/check_readiness.py` 区分展示本地与 API 状态。在 `.env` 配置即可启用云端重排，改回 `RERANK_PROVIDER=local` 秒级回退本地：
  ```dotenv
  RERANK_PROVIDER=api
  RERANK_BASE_URL=https://api.siliconflow.cn/v1
  RERANK_MODEL_NAME=BAAI/bge-reranker-v2-m3
  RERANK_API_KEY=<你的密钥>
  RERANK_TIMEOUT_SECONDS=30
  RERANK_CACHE_ENABLED=true
  RERANK_CACHE_PATH=storage/cache/rerank_scores.json
  ```
- **硅基流动 `BAAI/bge-reranker-v2-m3` 实测（单机小样本烟雾验证）**：

| 测试场景 | 重排耗时 | 检索/总耗时 | 结果核验 |
| --- | ---: | ---: | --- |
| 优化前参考：首轮 10 题 CPU 均值（含背景负载） | 67.58s | 71.92s（端到端） | 瓶颈集中在本地 FP32 CPU 重排 |
| 冷重排：P002 单篇（41 候选） | **1.176s** | 2.205s（检索） | Top-3：`def:P002:c0028`、`def:P002:c0032`、`vector:P002:c0057` |
| 热命中：同进程二次查询（P002） | **0.0018s** | 0.411s（检索） | 排序与冷跑 100% 一致 |
| 冷重排：跨篇 WebQSP（53 候选含 4 图边） | **1.122s** | 1.595s（检索） | 4 篇 WebQSP 图谱边全部保留 |
| 热命中：跨进程读磁盘缓存（跨篇 WebQSP） | **0.0042s** | 0.372s（检索） | `49/49` 全命中（`hit_rate=1.0`），排序与冷跑 100% 一致 |
| 全新冷启动端到端问答（P006，`bypass_cache=True`） | **0.963s** | **5.528s（端到端）** | 检索 `1.379s`，`status=answered`，4 条引用全过 |

- **安全与回归**：缓存文件扫描 `sk-`/`bearer`/`authorization`/`siliconflow`/`api_key` 为 0 命中；新增 `tests/test_api_reranker_and_cache.py`，全量回归 **`933 passed, 0 failed`**。

## 14. 语料清理与复核自动化 V2.1 治理（P021 / P022 共性缺陷，12-26）

针对 P021（批次 `B20261223-979c9c`）与 P022（批次 `B20261226-596a01`）实战暴露的 7 类共性缺口，在上游 `../语料清理与复核系统/` 完整实施 M0–M7 并审查同步 16 个代码与规则文件（`cleaner.py`、`crosscheck.py`、`damage.py`、`quality.py`、`page_mapping.py`、`flow.py`、`review_decisions.py`、`run.py`、`desk.py`、`desk.js`、`style.css`、`baseline_freeze.py`、`acceptance.py`、`audit_v2_regression.py`、`audit_v21.py` 及《执行与预审.md》），同时保持下游与 P001–P020 全量向后兼容：

- **七类缺陷治理（M0–M7）**：
  - **M1 三件套交叉守恒**：拆分 `MD↔MD 内容守恒` 与 `JSON↔MD 块级覆盖`，自动检出源 MD 缺句（B 级复核项 `SRC-MD-MISSING-*`，禁止自动静默回插）；
  - **M2 图抽伪表分离**：校验 `wrapped_table_image` 相邻题注，将 `Figure` 抽表伪表移出正式表并记录侧车与 `image_semantics` 复核项，真表 100% 保留；
  - **M3 断行拼接与首页链接保护**：引入高频功能词停用集与正向证据驱动的 `concat` 门禁，新增独立元数据/链接行识别，消除 `aimsto` 及首页链接粘连；
  - **M4 正文粘连与表格 OCR 扫描**：扩展标点缺空格、正文低频词粘连、表内下划线断空（`ranker _ large`）与模型名 `l/I/O` 混淆（`ol-mini`）只报警不自动改表；
  - **M5 页脚结构化比对与附录规则热同步**：剥离页码后缀独立比对 `venue`/`pages` 消除 `FOOTER-VENUE` 误报；支持 `precheck`、`sync-rules` 与工作台按钮热刷新未决附录建议（不覆盖已确认裁决）；
  - **M6 表格修订页码定位与人工页码回流**：新增 `table_anchors` 与 `edit_anchored` 定位方法，工作台结构化页码裁决绑定文件指纹回流至 `.pages.json`（`human_verified`）；
  - **M7 PDF 原页图对照与 gate2 统一计数**：新增 `/pdf-page` 原页图渲染与回退预览、限制 `pdftotext` 连字符自动修复，并统一 CLI/UI 拆分计数（`待裁决 = 问题项 + 附录策略`）。
- **审查修补**：同步时修复 `desk.js` 中 `poll()` 误删顶部 6 阶段进度条渲染的问题，以及 `cleaner.py` 清理报告第 10 节守恒统计改为整数计数输出。
- **全量验收结果**：
  - 上游语法与验收（`node --check desk.js` 与 `python -B 04_清理程序/tests/acceptance.py`）：**全部 14 组 PASS**；
  - 22 篇 V2.1 专项重放（`python -B 04_清理程序/audit_v21.py`）：**22/22 篇 PASS**——P001–P021 零缺句误报，P022 检出 `SRC-MD-MISSING-P0-B15`，P022 L368 经 `table_anchors` 定位至物理第 11 页（印刷页 523）实现未定位归零，P021 16 行未定位收敛至 5 行纯围栏；
  - 20 篇 V2 全量回归（`python -B 04_清理程序/audit_v2_regression.py`）：前 19 篇（6,423/1,372）与前 20 篇（7,182/1,555）均整对象相等，R1–R13 20/20 通过，K1 确认 71/71、修正 52/52、驳回复现 0，关系差异 0，两次构建哈希一致；
  - 下游全量回归（同步当时基准）：`925 passed, 0 failed, 0 skipped`（合并云端重排后当前为 933 passed）；受保护正式资产 SHA-256 变化数为 **0**，临时隔离目录已清理。

## 15. K1 建设计划与问答优化计划 V2.2 的实施结果（12-20 至 12-26）

[本机计划原稿](../storage/logs/项目计划原稿.zip)收录《kg建立计划》和《gpt毕设优化计划 V2.2》。前者记录 K1 的复核、评测与交付，后者延续至主线发布。压缩包和本机日志随工作区保存，Git 克隆不含这些本地材料。

| 计划任务 | 完成情况与依据 |
|---|---|
| K1 复核和子图建设 | 从 B0 试点、B1 关系候选到 B2 四波告警，最终 552 个唯一复核键全部完成，确认 342、驳回 210。以[逐条裁决](REVIEW_K1_REPORT.md)和 `curated_v1` 为准。W3 时仍有 122 项待处理，该阶段快照已淘汰。Git 里程碑 `c23b9f2` 保留当时的工具与技术文档 |
| H5 与 I、J、K | 冻结评测清单、逐题落盘、中断恢复，按开发集选定 S3 并保留回退策略 S。K1 交付提交 `30f1a90`，原 30 次请求的超时、截断和拒答原样保留，见第 6 节及[原始决策表](../eval/k1_gold_decisions.csv) |
| N1、N2 | 17 道待核题在 [Gold v2](../eval/gold_v2.json) 单独处理，保留[原版](../eval/gold.json)。修复 P012 指标定义、P006 句末年份等误拒，24 份冻结结果离线重放从 17 份实答增至 20 份，见第 11–12 节 |
| N3、N4 与多关系扩展 | 专用定义通道解决短定义句排序问题。方法角色、共享概念和多类关系由 V2/V3 承接。K1 的 154 条 FIX 未直接批量写入旧图。见第 8、10 节 |
| R1 与 V3-B | 24 题、48 次配对调用，两组均通过 21/24。分项和裁剪原因见第 12 节及[逐题对照](../storage/logs/kg_heldout_v3_pairs.csv) |
| R2 与 N5a、N6 | [冻结回放](../storage/logs/replay_diff.csv)、[严格路由](../storage/logs/strict_v1_routing.json)和[逐次延迟](../storage/logs/qa_glm53_latency.csv)分开记录。首轮在线结果与[追加样本离线回放](../storage/logs/qa_glm53_low_recheck_replay.json)分开统计 |
| R3 与后续重排 | 主线 `90927a5` 对应 925 项测试。后续云端重排及缓存位于 `feat/cloud-rerank-api-and-cache` 的 `60c7770`，对应 933 项。第 13 节的性能数字来自后者的小样本测试 |
| R4 与论文准备 | P022、P023 已在上游交付。独立专家抽检、更多文献的误报和耗时采样、现场演示截图仍分开跟进，见[项目现状](PROJECT_STATUS.md)和[答辩材料](THESIS_INNOVATIONS.md) |

## 16. 语料 V2.2 兼容性与项目间边界（12-26）

P023 触发的 N0–N7 属于上游语料工程。版式切分、表格和算法预警、修订后重新定位、引文错页诊断等改动见[语料优化历程](../../语料清理与复核系统/文档/优化历程.md)。下游仍通过[接入协议](CORPUS_INGEST.md)消费已交付文件。独立图谱模块另有 [P021 预演与审阅记录](../../知识图谱自动化更新模块/文档/优化历程.md)，没有切换本项目图谱。

本次在 Python 3.13.5、问答代码 `60c7770` 下核验。`scripts/check_corpus.py` 返回 20 篇准入、0 阻断。P021 在临时目录完成单篇导入，包含正文、页码、结构化 JSON、论文视图及三份复核元数据。上游 23 篇只读重放和 20 篇兼容性回归通过，历史切块逐对象一致，关系差异与受保护文件哈希变化均为 0。下游 `python -B -X utf8 -m pytest -p no:cacheprovider -o addopts= -q --tb=short` 通过 933 项。未重跑在线问答或正式数据库导入。

## 17. 否定回答复述问句实体的校验与配对复验（12-27）

正式语料仍为 P001–P020，切块 `v3_s30_pages_p020`。沿用云端 `BAAI/bge-reranker-v2-m3`、`glm-5.3-flash`、`reasoning_effort=low`、前五证据与原自动判分脚本。两组问答均跳过响应缓存。下表按各轮实际输出统计。

| 运行 | 纯文本 none | curated_v3 | HREL23 |
| --- | ---: | ---: | --- |
| 第二轮 24 题（第 12 节） | 22/24 | 23/24 | 两组均因问句中的 GPT-4 被当作无据数字，裁掉否定 |
| 第三轮 24 题（最后一次规则补充前） | 23/24 | 23/24 | 纯文本保留原句，图谱组裁剪后拒答，按规则计分 |
| 最终规则专项 HREL22–24 | 3/3 | 3/3 | 两组均保留明确否定和 BART-large 引文，六份输出零删句 |

- **修复范围**　只在数字与指标检查副本中遮蔽被否定的带数字标识。匹配原问句时核对大小写和完整边界，限定否定谓词与标识的相对位置。肯定使用、换成其他版本、同句无据百分比或年份均继续校验。保留原回答中的实体名称和证据编号。
- **完整复跑**　`storage/logs/kg_heldout_v3_paired_qa_v3.json` 含 48 份在线输出，调用错误 0 次。两组正例均 20/21，负例均 3/3。纯文本 HREL19 漏列 P010，图谱组 HREL20 的 P009 句因“4 节”缺少所引证据支持被裁掉。图谱组 HREL23 的“无法确定 P002 是否使用 GPT-4”在当时仍触发数字校验。该轮结果原样保留，自动判分不能替代语义复核。
- **专项复验**　调试期间四轮中间结果分别保存在 `kg_heldout_v3_refusal_recheck_{initial,contrast,subject,before_final}.json`。最后补充限定的否定从句规则后，运行 `python -X utf8 scripts/evaluate_kg_heldout.py --groups none v3 --with-answers --top-k 5 --interval-seconds 0 --only-selected --answer-ids HREL22,HREL23,HREL24 --output storage/logs/kg_heldout_v3_refusal_recheck.json`。HREL22、24 均拒答，HREL23 均实答并引用 P002:c0032。另从两轮配对及中间日志的裁剪警告取回 9 个 HREL23 句子，按原命中块逐句回放，全部保留。明细在本机 `storage/logs/hrel23_negated_sentence_replay.json`，该检查不计入线上判分。
- **回归**　Python 3.13.5，`python -X utf8 -m pytest -o addopts= -q --tb=short`，989 项通过，0 失败、0 错误，耗时 163.55 秒。三版冻结图谱只读校验通过，实库投影均 0 冲突。冻结图谱、影子目录和原 Gold 哈希未变。

## 18. V2.1 阶段 1–3、版本能力解耦与真实图谱验收（12-28）

本节记录开发分支 `feat/v2.1-stages-1-to-3`。答辩封版仍为 `v2.0-thesis-final`（`main@4d468ca`）。沿用 20 篇正式语料、`v3_s30_pages_p020` 和默认图谱 `curated_v3`。本轮未实施 O10、O11。

### 阶段 1 · 检索与校验（`825bd58`）

移除查询扩展中的单篇专名，按唯一 `PROPOSES` 归属定位方法主场。跨篇候选按论文轮转，限定任务时依据同篇任务证据中的数据集名称排序。默认 S0 新增入向引用与作者路由。S 和 S3 在冻结 v1 内存图的严格负例误触发均为 0/8。

| 检索评测 | 封版记录 | 开发分支复测 |
| --- | ---: | ---: |
| Dev 34 Recall@5 | 0.8544 | 0.8691 |
| Dev 34 nDCG@5 | 0.7303 | 0.7757 |
| Heldout 14 Recall@5 | 1.0000 | 1.0000 |
| Heldout 14 nDCG@5 | 0.7887 | 0.8150 |

复测使用本地 BGE-M3、云端重排和开启定义通道的 `hybrid`。整体 Recall 未下降。单题 `s24:Q4` 从 0.5 降至 0，`s29_heldout:H2` 从 0 升至 1。此为已有题集的回归，不能将差异单独归因于去偏。另用内存 v3、`hybrid_kg`、`top_k=5` 复测 24 题关系留出集，正例 Hit@5、Complete@5 均为 21/21。

HREL20 的图边 `P009_R012` 缺少章节。经同篇原文锚点 `P009:c0038` 核实后还原 `4 Experiments`，第三轮日志中被删除的 P009 原句离线回放完整保留。错误章节、裸数字、多级章节三个反例仍被拦截。第 17 节的历史配对问答分数保持原样。

### 阶段 2 · 共享资源、向量索引与回退（`6bcecbc`）

- 4,135 条向量零重算转换，保留旧 JSON。独立进程测得冷加载从 3.179 秒降至 0.217 秒，RSS 增量从 214.86 MiB 降至 35.00 MiB，磁盘大小从 94.60 MiB 降至 19.87 MiB。最大绝对误差 1.49e-8，14 题向量和混合检索的前五排序分别为 14/14 一致。
- 模拟断网并实际调用本地 BGE，验证惰性加载、显式降级及恢复。CPU 快档 K=15 的开发集 Recall@5 为 0.8691，与本轮云端重排逐题 Recall 相同，前五 ID 顺序相同的有 18/34。两个可选开关均默认关闭。

### 阶段 3 · 工作台与两阶段反馈（`b74d6fa`）

Streamlit AppTest 双会话复用本地嵌入模型和索引，第二个会话初始化 0.096 秒，RSS 增量 0.61 MiB。使用内存图、重排缓存与模拟生成器时，示例在 0.925 秒显示 5 条证据。该耗时只代表这次检索。校验完成前不展示回答草稿。P001、P002、P009 的 Markdown 原文高亮已核验，受本地 PDF 和渲染库缺失限制，未实测原页图。

### 版本能力与只读实库验证

统一解析 `curated_v<N>` 及隔离后缀。v2 起启用投影，v3 起支持定义边。临时样本覆盖 v4、v4_staging、v10 的清单版本匹配、哈希、内存投影、定义边与作者路由。新增版本与路由测试 19 项通过。工作台证据数可选 1–12，默认 5，UI 专项 10 项通过。

本机 `litqa-local` 的 `curated_v3` 使用 `CYPHER 25` 和只读会话执行 `relation_entities → graph_search`，`top_k=12`。6 项全部通过，含投影核对共执行 10 次查询，更新数为 0。

| 查询 | 命中 |
| --- | --- |
| GraphRAG 用了哪些数据集？ | 自动定位 P003，3 条 `USES_DATASET`，包括 Behind the Tech、MultiHop-RAG 和 HotpotQA |
| OpenScholar 用了哪些评价指标？ | 自动定位 P020，6 条 `EVALUATES_WITH`，包括 Correctness、Citation Accuracy 和 ROUGE-L |
| 哪些论文引用了 DPR？ | `CITES_INBOUND` 返回 8 条 `CITES`，覆盖 P002、P008、P009、P010、P012、P013、P020，P012 有两条 |
| P001 的作者有哪些？ | 8 条 `AUTHORED_BY`，含 Danqi Chen |
| Danqi Chen 参与了库中哪些论文？ | 1 条 `AUTHORED_BY`，命中 P001 的 `P001_R007` |
| 哪些论文用了 FEVER 数据集？ | 3 条边依次为 P002、P010、P002，前两个槽位覆盖不同论文 |

三版分别执行 `build_curated_graph.py --validate-only` 和 `import_curated_graph.py --verify-only`。v1、v2、v3 的实体数与关系数依次为 81/71、2,441/2,454、2,443/2,456。实库核对 0 冲突，三份 manifest 的 SHA-256 与本轮开始前一致。

完整回归使用 Python 3.13.5，执行 `python -X utf8 -m pytest -o addopts= -q --tb=short`，包含本机可访问的外部依赖测试。结果为 **1054 通过、0 跳过、0 失败、0 错误**，耗时 179.97 秒。

## 19. 云端 BAAI/bge-m3 向量化、查询缓存与隔离索引（12-29）

本节记录实验分支 `feat/cloud-embedding-api`（基于 `feat/v2.1-stages-1-to-3@158668d`）。答辩封版基线仍锁定 `v2.0-thesis-final`（`main@4d468ca`），`config.yaml` 默认保持 `embedding.provider=local`，云端配置通过本机 `.env` 覆盖启用。

### 核心改造与边界保护

- **云端适配器与缓存**：新增 `src/embedding/api_model.py`（`ApiEmbedding`、`FallbackEmbedding`）与 `src/embedding/query_cache.py`（`EmbeddingQueryCache`、`CachingEmbedding`），支持 OpenAI 兼容 `/embeddings` 分批编码、L2 归一化、维度一致性检查、有限指数退避与 `Retry-After` 重试、在线查询向量持久化缓存（批量建库关闭以免污染缓存）。
- **Manifest 白名单与密钥脱敏**：`embedding_manifest_identity()` 将 `local`/`hash` 保持为既有 6 字段完全兼容，将 `api` 收敛为 `provider`/`model_name`/`endpoint_digest` 三字段，绝不写入 `api_key` 或超时/重试/缓存参数；`Settings.redacted()` 与 `get_embedding_config()` 均脱敏 `embedding.api_key`。
- **独立路径隔离与禁止在线静默重编**：云端索引独立落盘至 `storage/vector_db/indexes/<version>/api_<model>_<digest8>/`，不覆盖本地 BGE-M3 快照；`build_shared_backbone` 在 `provider=api` 缺少匹配索引时直接抛 `CorpusNotReadyError`，禁止启动时静默全量在线重编码。
- **同空间回退门禁**：`embedding.fallback_to_local=true` 仅允许同向量空间模型（`bge-m3` / `BAAI/bge-m3` / `Pro/BAAI/bge-m3`）在云端瞬时故障时延迟加载本地 BGE-M3 接管，异构模型在配置校验与工厂层直接拒绝。

### 实测验收结果（硅基流动免费 `BAAI/bge-m3`）

- **向量空间一致性**：5 条中英文学术问句/段落实测，云端 `BAAI/bge-m3` 与本机 `models/embedding/bge-m3` 维度均为 1024，余弦相似度介于 **0.999923–0.999959**（均值 **0.999940**）。
- **全量隔离建库**：`v3_s30_pages_p020` 全部 **4,135** 条可索引块通过云端批量构建并落盘为 `NPZ` 双文件（总大小 **15.06 MiB**，耗时 2 分 47 秒）；本地原 BGE-M3 三份快照文件 SHA-256 零变化。
- **冷启动与内存对比**（独立进程）：

| 指标 | 本地 `BGE-M3` (`local`) | 云端 `BAAI/bge-m3` (`api`) | 变化 |
| --- | ---: | ---: | ---: |
| 检索骨干冷启动耗时 | 14.958 s | **2.091 s** | -86.0% |
| 进程常驻内存（RSS） | 844.83 MiB | **152.46 MiB** | -82.0% |
| 单次冷查询 vs 缓存命中 | — | 662.6 ms → **3.10 ms** | 213× 加速 |

- **同口径检索评测**（开启定义通道 + 硅基流动云端重排，20 篇 `v3_s30_pages_p020`）：
  - Dev 34：`Recall@5 = 0.8691`、`nDCG@5 = 0.7757`（与本地 BGE-M3 基线完全一致，零退化）；
  - Heldout 14：`Recall@5 = 1.0000`、`nDCG@5 = 0.8150`（与本地 BGE-M3 基线完全一致，零退化）。
- **安全与回归**：模拟断网验证 `fallback_to_local=true` 可正常降级本地 BGE-M3 并上报降级原因；索引 manifest、查询缓存、日志及配置脱敏视图均 0 密钥泄漏；三版冻结图谱 `--validate-only` 均为 0 冲突；全量 pytest 1,063 项（含新增 9 项云端向量专项测试）全部通过，0 失败、0 错误。

