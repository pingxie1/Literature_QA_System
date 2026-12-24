# 当前限制与尚未完成项

当前交付口径与最新进展见 [PROJECT_STATUS.md](PROJECT_STATUS.md)，各轮优化经过见 [OPTIMIZATION_HISTORY.md](OPTIMIZATION_HISTORY.md)，专项验收详见 [KG_EXTRACTION_V3_REPORT.md](KG_EXTRACTION_V3_REPORT.md)、[DEFINITION_CHANNEL_REPORT.md](DEFINITION_CHANNEL_REPORT.md) 与 [CORPUS_QUALITY_P021_REPORT.md](CORPUS_QUALITY_P021_REPORT.md)。

## 真实组件与数据边界

- 本仓库不包含 BGE-M3、reranker 模型权重；配置指向本地路径，运行前需自行提供权重。
- `hash` embedding 是确定性测试替身，不是语义向量；不得用其检索结果宣称语义检索效果。
- 正式 Neo4j 已在本机 `litqa-local`（2026.10.2 enterprise）隔离导入 `curated_v1`、`curated_v2` 与 `curated_v3`，线上默认配置指向 `curated_v3`（20 篇、8 类关系）。连接检查见 [NEO4J_SETUP.md](NEO4J_SETUP.md)。默认配置仍不等于任意环境已连接。
- 文本活动切块 `ACTIVE` 仍停留在 19 篇 `v3_s30_pages`；P020 尚未重建 20 篇 BGE-M3 向量索引并切换 `ACTIVE`，故当前在线文本检索不含 P020（仅图谱 `curated_v3` 与离线产物覆盖 P020）。
- P021（SciRAG）仅完成语料质量专项离线回放，尚未合入正式语料库、切块或知识图谱。
- `curated_v3` 中 `DEFINED_AS` 关系目前仅含 2 条高置信组件架构边（P002 的 DPR 与 BART-large），其余 119/130 条定义条目由本地定义索引承接，尚未全部沉淀为图谱关系或逐条人工签字。
- 数据、切块、定义索引、图谱与运行索引目录受 `.gitignore` 管理；干净克隆不一定带有所需语料/产物，须确认数据源及版本。
- 在线 LLM 调用需要有效 `LLM_API_KEY`；限流/超时会使评测未完成，不应记作回答质量结果。

## 评测与质量边界

- 图谱 V3 的 36 道关系探针为开发集 BM25 基线候选证据覆盖率，尚缺独立于图谱构建的留出集、在完整 BGE-M3 + rerank + 在线 LLM 条件下的端到端回答正确率对比。
- 图谱 V3 的 364 行关系抽查及 35 行原文复查均由同一 Agent 完成，尚缺独立人工抽检以替代自审口径；定义索引的原文定位验证也不等同于定义语义的人工复核。
- K1 的 48 道 Gold 题中项目确认 31 题，其余 17 题（16 PARTIAL + 1 UNSUPPORTED，见 [决策表](../eval/k1_gold_decisions.csv)）待复核，尚无真人专家标注；引用校验器对 P012 Hit@1 定义和 P006 句末年份的误拒仍待离线回放修复。
- 语料质量 P021 专项尚缺真实新论文试运行样本（Q8），当前不报告通用误报率、漏报率或人工工时节省比例。
- `scripts/run_evaluation.py` 仍是纯函数演示样例，不是检索对比实验。
- 引用 ID 可定位与数字校验只证明表面可追溯，尚未实现事实级自动自然语言蕴含（NLI）校验。

## 应用与运维

- Streamlit 页面面向演示与单次检索核验，缺少文献库管理、批量评测看板与完善的可观测性界面；关系查询的高级跨篇聚合/入向引用交互仍有待丰富。
- 尚未形成自动化持续集成、生产部署、运行监控和备份恢复流程。

H、I、J、K、V3 关系探针与定义通道评测覆盖范围不同，不应拼接为统一全量评测。
