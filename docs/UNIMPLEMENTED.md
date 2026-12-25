# 当前限制与尚未完成项

当前交付口径与最新进展见 [PROJECT_STATUS.md](PROJECT_STATUS.md)，各轮优化经过见 [OPTIMIZATION_HISTORY.md](OPTIMIZATION_HISTORY.md)，专项验收详见 [KG_EXTRACTION_V3_REPORT.md](KG_EXTRACTION_V3_REPORT.md)、[DEFINITION_CHANNEL_REPORT.md](DEFINITION_CHANNEL_REPORT.md) 与 [CORPUS_QUALITY_P021_REPORT.md](CORPUS_QUALITY_P021_REPORT.md)。

## 真实组件与数据边界

- 本仓库不包含 BGE-M3、reranker 模型权重；配置指向本地路径，运行前需自行提供权重。
- `hash` embedding 是确定性测试替身，不是语义向量；不得用其检索结果宣称语义检索效果。
- 正式 Neo4j 已在本机 `litqa-local`（2026.10.2 enterprise）隔离导入 `curated_v1`、`curated_v2` 与 `curated_v3`，线上默认配置指向 `curated_v3`（20 篇、8 类关系）。连接检查见 [NEO4J_SETUP.md](NEO4J_SETUP.md)。默认配置仍不等于任意环境已连接。
- 文本活动切块 `ACTIVE` 已切换至 20 篇 `v3_s30_pages_p020`（与 `curated_v3` 同为 P001–P020）；P021（SciRAG）仍仅完成语料质量专项离线回放，尚未合入正式语料库、切块或知识图谱。
- `curated_v3` 中 `DEFINED_AS` 关系目前仅含 2 条高置信组件架构边（P002 的 DPR 与 BART-large），其余 119/130 条定义条目由本地定义索引承接，尚未全部沉淀为图谱关系或逐条人工签字。
- 数据、切块、定义索引、图谱与运行索引目录受 `.gitignore` 管理；干净克隆不一定带有所需语料/产物，须确认数据源及版本。
- 在线 LLM 调用需要有效 `LLM_API_KEY`；限流/超时会使评测未完成，不应记作回答质量结果。

## 评测与质量边界

- V3 独立留出关系集（[kg_relation_heldout_v1.json](../eval/kg_relation_heldout_v1.json)，24 题）已完成 BGE-M3 + 重排三组实测检索对比（均达 21/21 Hit@5），但在线配对 LLM 回答因 `glm-4.7-flashx` 时段连续 120s 超时已熔断暂缓，待低峰时段补跑。
- 图谱 V3 的 175 行分层抽检表（`storage/logs/kg_v3_human_spot_check.csv`，7 类 × 25）已经用户授权由代理逐条对照原文与页码核验签字并回写至 `data/graph/aliases/v2/P*.json`（7 类 95% Wilson 下界均为 `0.8668`，全表 370 行累计签字 181 行），但仍属**用户授权代理原文核验签字、非真人专家独立标注**；定义索引定位验证也不等同于语义人工复核。
- `eval/gold_v2.json` 已按双 Agent PDF 复核证据修订 17 道 K1 PENDING 题（1 replace / 13 supplement / 3 mark_abstain_expected，原 `eval/gold.json` 不变），仍无真人专家标注。引用校验器对 P012 `Hit@1` 定义与 P006 英文句末年份的误拒已在 V4.1 修复并通过离线回放测试。
- 语料质量 P021 专项尚缺真实新论文试运行样本（Q8），当前不报告通用误报率、漏报率或人工工时节省比例。
- `scripts/run_evaluation.py` 仍是纯函数演示样例，不是检索对比实验。
- 引用 ID 可定位与数字校验只证明表面可追溯，尚未实现事实级自动自然语言蕴含（NLI）校验。

## 应用与运维

- Streamlit 页面面向演示与单次检索核验，缺少文献库管理、批量评测看板与完善的可观测性界面；关系查询的高级跨篇聚合/入向引用交互仍有待丰富。
- 尚未形成自动化持续集成、生产部署、运行监控和备份恢复流程。

H、I、J、K、V3 关系探针与定义通道评测覆盖范围不同，不应拼接为统一全量评测。
