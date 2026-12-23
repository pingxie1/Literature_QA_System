# 当前限制与尚未完成项

K1 综合收口状态与复现路径见 [K1 综合报告](K1_K_FINAL_REPORT.md)。当前交付结论见 [PROJECT_STATUS.md](PROJECT_STATUS.md)，各轮优化经过见 [OPTIMIZATION_HISTORY.md](OPTIMIZATION_HISTORY.md)。

## 真实组件与数据

- 本仓库不包含 BGE-M3、reranker 模型权重；配置指向本地路径，运行前需自行提供权重。
- `hash` embedding 是确定性测试替身，不是语义向量；不得用其检索结果宣称语义检索效果。
- 正式 Neo4j 已在本机 litqa-local（2026.10.2 enterprise）以 dataset_id=curated_v1 导入 Curated v1（81 Paper / 71 CITES）。连接检查见 [NEO4J_SETUP.md](NEO4J_SETUP.md)。默认配置仍不等于任意环境已连接。
- Curated v1 仅为已确认 CITES 引用子图；Method/USES/PROPOSES 与 154 条 FIX 自动应用仍未完成，不能宣称全量知识图谱问答已完成。
- 数据、切块、评测与运行索引目录受 `.gitignore` 管理；干净克隆不一定带有所需语料/产物，须确认数据源及版本。
- 在线 LLM 调用需要有效 `LLM_API_KEY`；限流/超时会使评测未完成，不应记作回答质量结果。

## 评测与质量

- 早期 S29/S30 是 19 篇、38 题级别的离线检索诊断，题量有限且自动 gold 仍需人工审定，不是大规模独立基准。经过见 [OPTIMIZATION_HISTORY.md](OPTIMIZATION_HISTORY.md)。
- `scripts/run_evaluation.py` 是纯函数演示样例，不是检索对比实验。
- 尚未建立覆盖跨文献综合、拒答和引用支持度的人工复核留出集，K1 的 48 道题已由 Agent 直接核对 PDF。项目确认 31 题，其余 17 题见[决策表](../eval/k1_gold_decisions.csv)，尚无真人专家复核。10 道独立问题的回答实验不支持总体显著性结论。
- 引用 ID 可定位只证明引用可追溯；还需验证每条事实是否被引用原文支持。

## 应用与运维

- Streamlit 是可选依赖；当前页面面向演示，缺少文献库管理和完善的可观测性界面。
- 尚未形成自动化持续集成、生产部署、运行监控和备份恢复流程。

网页已提供单篇范围、显式 A/B/S/S3、结构化提示词和关系追溯。仍缺入向关系检索、跨论文推理、完整方法图谱和事实级自动蕴含校验。H、I、J 覆盖范围不同，不应拼接为统一全量评测。K2 保留为可选方向。
