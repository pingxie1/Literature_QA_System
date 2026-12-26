# 优化历史

本文合并此前分散的设计稿、阶段报告和验收日志，只保留各轮做了什么、留下什么结论。当前能力与限制见 [PROJECT_STATUS.md](PROJECT_STATUS.md) 和 [UNIMPLEMENTED.md](UNIMPLEMENTED.md)。K1 交付时的综合验收原文见 [K1_K_FINAL_REPORT.md](K1_K_FINAL_REPORT.md)；552 条图谱复核的逐条记录见 [REVIEW_K1_REPORT.md](REVIEW_K1_REPORT.md)。被合并的原文仍可从 Git 历史读取。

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

## 6. 图谱检索、路由与回答（K1 H–K，12-19 至 12-20）

H 阶段在 48 道自然题、限定论文、取前 5 条时，文本与图谱策略的 Recall@5 同为 0.8500。图结果即使召回，也常被重排挤出前五。审计后把 nDCG 口径改为按完整去重 Gold 计算，三组 nDCG@5 从 0.7231 修正为 0.7125。

H5 修复评测执行器：任务清单先冻结，成功键唯一，中断可恢复，Windows 下改用唯一临时文件写入。正式实验继续禁用结果缓存。

I 阶段收紧路由：只有论文范围能唯一定位、且问题明确询问该文出向引用时，才启用严格策略 S。开发集比较图配额后冻结 S3（严格路由、至少保留 3 个图槽）。原 D 策略在 8 条负例上误触发 5 条，S 为 0。

J 阶段 80 次真实检索：14 道留出自然题上 A/B/S3 的 Recall@5 同为 1.0000。10 道引用正例、76 条按题累计期望关系中，B 命中 0/76，S 命中 10/76（宏召回 23.17%），S3 命中 28/76（宏召回 69.50%），平均替换 1.8 个文本槽。S3 作为单篇出向引用的显式选项，不改正式默认配置。

K 阶段 10 道题、每题三组，共 30 次真实请求：17 份实答、7 份拒答、5 次超时、1 次截断。三组都得到实答的只有 4 题，不能据此推断回答质量提升。校验器会误拒 P012 的 Hit@1 定义，也会把 P006 英文句末年份误判。交付结论为 `PASS_K1_ENGINEERING_WITH_OPEN_ITEMS`。完整离线测试 721 项通过。

48 道评测题随后由双 Agent 对照 PDF 复核。用户授权将两次均为 SUPPORTED 且终判一致的 31 题标为项目确认。这不是真人专家标注。其余 16 题部分支持、1 题缺乏支持。

## 7. 页码映射（12-22）

清理模块为每篇正文交付同名 `.pages.json`。活动切块版本推进到 `v3_s30_pages`：19 篇、462 页，6423 个子块和 1372 个父块都有 PDF 页码。引用支持多页和印刷页。可索引块的编号、索引文本和向量与 `v3_s30` 相同。说明见 [PAGE_MAPPING.md](PAGE_MAPPING.md)。

## 8. 图谱抽取 V2 与 V3（12-23）

按 [KG_EXTRACTION_V2_PLAN.md](KG_EXTRACTION_V2_PLAN.md) 与 [KG_EXTRACTION_V3_PLAN.md](KG_EXTRACTION_V3_PLAN.md) 分两轮完成 20 篇语料（含安全增量切块 `v3_s30_pages_p020`）的全量图谱重建：

- **V2 验收**（见 [KG_EXTRACTION_V2_REPORT.md](KG_EXTRACTION_V2_REPORT.md)）：建立 20 篇逐篇核验表，扩展 6 类实体与 7 类关系，回填 PDF 页码并逐条对照 73 条历史 K1 裁决。
- **V3 质量收口、全局实体与 Curated v2**（见 [KG_EXTRACTION_V3_REPORT.md](KG_EXTRACTION_V3_REPORT.md)）：支持显式 `applied_to` 裁决、孤立节点清理（R14）、置信度分级与分层抽查回写；实现全局实体归并（R15）及被引论文题名出版年清洗，跨 ≥2 篇共享的方法/数据集/指标规范实体由 33/268 升至 38/247。隔离构建并同步导入 `curated_v2`（20 篇、2,441 实体、2,454 关系，实库回读 0 冲突），新增五类关系查询路由；36 道开发集关系探针（BM25 基线 + Neo4j RRF）Hit@5 为 35/36、Hit@10 为 36/36。测试通过 834 项。注：关系抽查 364 行为同 Agent 自审，独立留出集问答正确率与 `ACTIVE` 切换保留待验。

## 9. 语料复核自动化 V2 与 P021 质量专项（12-23 至 12-24）

按 [CORPUS_REVIEW_AUTOMATION_V2_PLAN.md](CORPUS_REVIEW_AUTOMATION_V2_PLAN.md) 与 [CORPUS_QUALITY_P021_PLAN.md](CORPUS_QUALITY_P021_PLAN.md) 推进跨仓治理与 P021 离线回放（见 [CORPUS_QUALITY_P021_REPORT.md](CORPUS_QUALITY_P021_REPORT.md)）：

- 下游落地正式目录写保护（`isolation.py`）、复核元数据校验（`review_metadata.py`）、T1 书目逻辑映射消费、T3 附录用途检索/引用作用域隔离、T4 复合贡献多实体候选及 P021 显式论文清单隔离与围栏页码回归。
- P021 离线回放中 4 张问题表全部在预审前检出，16 个未定位行完成处置（11 个内容行补定位、5 个纯围栏保留空值）；旧 19/20 篇回归零差异，全量测试通过 849 项。P021 仅隔离验证，待真实新论文试运行采样（Q8）。

## 10. 定义与术语专用通道及 Curated v3 上线配置（12-24）

针对 S26/S30 遗留的短定义句重排压制瓶颈，按 [DEFINITION_CHANNEL_PLAN.md](DEFINITION_CHANNEL_PLAN.md) 完成 M1–M4 并验收（见 [DEFINITION_CHANNEL_REPORT.md](DEFINITION_CHANNEL_REPORT.md)）：

- 离线构建单一事实源定义索引（`v3_s30_pages` 121 条、`v3_s30_pages_p020` 132 条，100% 原文与页码核验通过）；在线落地严格意图门禁、轻量 `DefinitionSearcher` 与 Reranker 绕行插槽（`SourceType.DEFINITION`），不覆盖原子块正文。
- 图谱扩展 `RelationType.DEFINED_AS` 与隔离投影 `curated_v3`（20 篇、2,443 实体、2,456 关系、278 全局概念、370 `INSTANCE_OF`，实库回读 0 冲突），支持 `hybrid_kg` 图证据回指原子块与断库回退。
- 真实 BGE-M3 + bge-reranker-v2-m3 评测：开发集 34 题 `Recall@5` `0.7882 → 0.8544`、`nDCG@5` `0.6812 → 0.7303`（非定义题零退化）；留出集 14 题保持 `1.0000 / 0.7887` 无退化；3 题在线问答小样本复核全部通过且引用落点 PDF 第 3 页。全量测试通过 859 项。随后将 `config.yaml` 默认图谱与定义通道更新至 `curated_v3` + `definition_channel.enabled=true`。

## 11. V1–V4 实库联调、P020 上线切换与质量债收口（12-25）

详见 [V1_V4_VERIFICATION_REPORT.md](V1_V4_VERIFICATION_REPORT.md)：

- **V1 实库联调与三路 RRF 修复**：`litqa-local` 三套投影（`curated_v1`/`v2`/`v3`）只读复验全通；联调发现三路 RRF `[vector, bm25, graph]` 导致双路重叠文本压制单路关系图命中的问题，在 `qa_pipeline.py` 增加受控关系图槽位保护，修复后 `"哪些论文用了 WebQSP？"` 实库完整覆盖 4 篇论文；P002 定义/组件在线问答与断库降级均验证通过。
- **V2 P020 上线切换**：`build_vector_index.py` 新增 `--incremental-from`，复用前 19 篇 3,622 条逐位一致向量并增量编码 P020 513 块（总 4,135 条）；`ACTIVE` 切换至 `v3_s30_pages_p020`，14 道留出集回归维持 `1.0000 / 0.7887` 零退化，P020 实测命中正文与图谱且无 E.4 示例污染。
- **V3 独立留出关系评测与抽检准备**：新增 24 题零重叠留出集 `eval/kg_relation_heldout_v1.json` 与 `evaluate_kg_heldout.py`，同 BGE-M3 + 重排口径下 `none`/`v1`/`v3` 均达 21/21 Hit@5，`v3` 在 19/21 题注入 45 条关系图边；在线配对 LLM 回答因接口时段连续超时暂缓；生成 175 行分层人工抽检待签字表 `storage/logs/kg_v3_human_spot_check.csv`。
- **V4 质量债收口**：修复 `citation_validator.py` 的 P012 `Hit@1`/`Hit@k` 定义误拒与 P006 英文句末年份误拒（51 项引用边界测试全通）；生成修订版 `eval/gold_v2.json`（保留原 `eval/gold.json` 不变）并完成同排名敏感性复算。

## 12. 云端重排 API 接入与持久化分数缓存（12-26）

详见 [CLOUD_RERANK_OPTIMIZATION_REPORT.md](CLOUD_RERANK_OPTIMIZATION_REPORT.md)：

- 针对本机纯 CPU 运行 `bge-reranker-v2-m3` FP32 导致单题平均重排 67.58s 的瓶颈，新增标准 `/rerank` 云端适配器 `ApiReranker`（兼容 SiliconFlow / Jina / 智谱 / 百炼 / Cohere / vLLM，支持有限退避重试与严格索引/密钥安全校验）及统一工厂 `build_reranker()`，默认配置保持 `provider: local` 可通过 `.env` 一键切换。
- 将 `RerankScoreCache` 升级为可验证 JSON 持久化缓存（默认落盘 `storage/cache/rerank_scores.json`，键覆含完整文本、模型、后端与 `endpoint_digest`，原子写盘、损坏容错、零敏感信息落盘），并接入 `build_runtime()` 与 `scripts/evaluate_kg_heldout.py`。
- 硅基流动 `BAAI/bge-reranker-v2-m3` 实测冷重排 0.96–1.18s、跨进程磁盘缓存命中 0.0042s（`49/49` 全命中）、全新冷启动端到端问答 5.53s；全量测试通过 933 项。
