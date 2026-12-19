# 项目现状与历史基线

## 2026-12-20 交付版

**PASS_K1_ENGINEERING_WITH_OPEN_ITEMS**。复现命令及阶段证据见 [K1 综合报告](K1_K_FINAL_REPORT.md)，环境要求见 [Neo4j 部署说明](NEO4J_SETUP.md)，其余限制见 [未实现清单](UNIMPLEMENTED.md)。

- **图谱**　19 篇语料，552 条复核记录均已处置。Curated v1 含 81 个 Paper、71 条 CITES，覆盖 10 篇来源论文的部分出边。154 条 FIX 仍是处置建议。正式默认配置不变，S3 供单篇、明确出向引用问题显式使用。
- **检索**　[留出集实验](K1_J_FINAL_REPORT.md)中 14 道自然题 A/B/S3 的原始 Recall@5 同为 1.0000。10 道引用正例 S 与 S3 按题累计命中 10/76 和 28/76，宏召回分别为 23.17% 和 69.50%。S3 平均替换 1.8 个文本槽位。该结论仅适用于本次检索设置。
- **回答**　10 道题、30 次请求，17 份实答、7 份拒答、5 次超时、1 次截断。按 `thesis/paired.csv` 仅 4 题三组均有实答，不能由分组均分推断回答质量提升。原预算已用完。
- **确认范围**　[决策表](../eval/k1_gold_decisions.csv)逐题保留 PDF 页码、两次判断、终判及建议。用户授权采纳两次独立 Agent 复核均为 SUPPORTED 且终判一致的 31 题，开发集 23/34、留出集 8/14。此版本的 `verified=true` 代表项目确认，真人专家标注数仍为 0。其余 16 题 PARTIAL 和 1 题 UNSUPPORTED 保留待复核。
- **版本边界**　K 报告及论文包保留实验时的 Gold 和哈希口径。随后仅更新题目确认字段、备注和划分元数据，原问题、证据块和集合归属未变。旧版可从本次 Gold 提交的父提交读取。仓库分发代码、测试、评测数据与报告。模型、原始 PDF、数据库、实验日志、密钥和论文压缩包均留在本地。

### 后续优先级

1. 离线回放 P012 的 Hit@1 定义和 P006 的英文句末年份，修复引用校验误拒，同时验证无依据数字仍被拦截。
2. 优先补齐 6 道留出集 PARTIAL，随后处理开发集 10 道 PARTIAL 和 P018 数据集题。将修订证据另存版本，使用同一排名复算敏感性，保留原始成绩。
3. 新预算获批后只补缺失的 6 次回答，区分拒答、失败和实答，按同题配对报告。方法子图和 FIX 结构化实施另行规划。

---

以下为历史记录。图谱待审数、数据库连接和验证口径均对应当时版本。

更新日期：2026-12-16。依据本地 `main` / GitHub `main` 的 README、当前源码与 S29/S30 优化报告。

## 2026-12-16 的项目基线

| 范围 | 已有能力 | 当前边界 |
|---|---|---|
| 语料 | 19 篇 P001–P019 元数据、正文及结构化抽取；全部 `PASS_WITH_REVIEW` | B 级复核项仍待人工处理；原始数据与运行产物按 `.gitignore` 不一定随仓库分发 |
| 切块 | v3 父子块、章节/表格/图注/参考文献分型，S30 正文短句索引策略 | `data/chunks` 是忽略目录，需按报告版本重建或从受控数据源恢复 |
| 检索 | BM25、向量接口、RRF、多路来源保留、父块上下文、可选重排 | 哈希 embedding 只适合确定性测试；本机权重保留在 `models/`，不入 Git |
| 评测 | S29/S30 有离线检索诊断与 19 篇 38 题结果；S30 记录 R@5 33/38、R@30 36/38 | 小规模、以检索为主；不是大规模独立测试集，也不代表答案质量总体指标；部分自动 gold 有瑕疵 |
| 图谱 | 抽取 schema、证据校验、种子/自动抽取通道、Neo4j 适配器和 mock | 本机 19 篇 shadow 自动抽取结果通过 R1–R13（2059 entities、1916 relations、0 errors、0 validator warnings）；仍有 479 个待人工复核项，不能作为生产图谱；本地未配置 Neo4j |
| 生成 | GLM-4.7-Flash OpenAI 兼容客户端、缓存、批处理、引用合法性校验 | 需要有效 `LLM_API_KEY` 与可用服务配额；合法引用 ID 不等于语义支持，答案质量仍须独立评测 |
| UI / 交付 | 有 Streamlit 问答页 | Streamlit 是可选依赖；当前 UI 为原型 |

本机只读就绪检查（`python scripts/check_readiness.py --json`，2026-12-16）：语料 19 篇、chunks `v3_s30` 为 6423 子块/1372 父块、向量索引存在；BGE-M3 与 reranker 权重目录存在；LLM key 已配置（仅检查布尔值，不读取或输出 key）；Neo4j 未配置。权重实际 revision 尚未从模型仓库元数据确认，README 记录的是模型标识/版本名；建议本机另存下载 commit SHA。

图谱 shadow 生成报告 `data/graph/v2/_shadow/shadow_report.json`（本机忽略文件）有 479 个 review item；抽取阶段 252 是生成时 warning 数，均不是当前逐篇 validator warning。新增 `scripts/validate_shadow_graphs.py` 已逐篇运行 auto profile：19/19、0 error、0 validator warning。逐文件哈希与问题明细留在忽略文件 `storage/logs/phase123_shadow_validation.json`。P001 CITES IoU=1.0。抽取结果仍属待审 shadow 数据，不得切为生产图谱。

新增 `src/knowledge_graph/graph_artifact_adapter.py` 与 `scripts/import_shadow_graph_mock.py` 进行 schema 转换和内存导入演练：2059 entities 导入成功；1916 relations 中 1307 成功、609 被现有关系处理器拒绝（证据不足/无法定位或 CITES 证据约束），重复导入后 2059 entities 与 1307 relations 均 unchanged。原始逐条错误在本机 `storage/logs/phase123_shadow_mock_import.json`。这揭示出“R1–R13 通过”不等于运行时关系处理器接受，需审查/修复后才能导入真实 Neo4j。

## 评测基线的正确解释

- `docs/S30_OPTIMIZATION_REPORT.md` 是当前最新的切块/索引实验记录：S30 在既定小样本上与 S29 基本持平，修复 P002:c0028 的索引准入问题，但没有把该块提升到 top5，也没有解决 c0055。
- S29 报告记录 19 篇 38 题 hybrid+rerank gold 检索 top5 命中 33/38、top30 命中 36/38。其 gold 由结构化抽取 quote 自动定位，需人工检查题目、文献和 gold 块是否语义一致。
- `scripts/run_evaluation.py` 仅演示指标纯函数，不是系统评测。不得把它的输出当成检索效果。
- 真实 BGE、LLM 和 Neo4j 评测必须记录模型/权重标识、配置、语料与索引版本、采样参数、数据集版本、逐题结果和运行时间。
- 阶段 2 已新增可续跑的 `scripts/evaluate_retrieval_modes.py` 并在本机真实权重上跑过 dev/held-out 共 10 题的 BM25、vector、Hybrid、Hybrid+reranker 对照；结果与限制见 [PHASE123_BASELINE_REPORT.md](PHASE123_BASELINE_REPORT.md)。gold 与向量索引均记录 SHA-256。该小样本不支持显著性或总体优劣结论。

## 阶段 1：现状和可复现基线

1. 本文件作为现状入口；README 链接至此，避免多处重复维护易过期的能力声明。
2. 评测集固定版本及哈希；题目、gold 文献、证据块、必需事实分别存字段，人工复核后标记 `verified`。
3. 重跑 `scripts/probe_s30_index_eval.py` 前恢复对应版本数据和模型；保留逐题明细与环境元数据。
4. 扩题时先分开发集与留出集；调参只看开发集，最终报告只在留出集报告一次。

## 阶段 2：真实检索对比

基线比较入口已实现；后续应在人工核验 gold 后扩充样本。每条记录 top-30 排名、分数、来源、首个 gold rank、R@5、R@10、MRR、nDCG、检索延迟；对漏题标注为未入索引、候选召回失败、重排降级或 gold 问题。哈希 embedding 结果只做管线回归，不纳入效果比较。

S30 当前显示小样本总体指标不变，下一轮优化需提出可证伪假设，在开发集调试，并在留出集确认没有回归。

## 阶段 3：知识图谱接入闭环

1. 自动抽取的 P001–P019 shadow 文件已存在于本机忽略目录，使用 `scripts/validate_shadow_graphs.py` 可逐篇执行 R1–R13；不覆盖人工数据。
2. 自动结构校验已完成，但 479 个 review item 尚未人工审定；mock 导入演练还拒绝 609 条关系。需审查拒绝原因并抽样标注实体/关系 precision、证据准确率、PROPOSES/USES 混淆率和 Wilson 95% 区间。
3. 通过人工复核后，形成可追溯版本快照并检查节点/关系数、孤立端点、未决 review 项及引用定位。
4. 配置真实 Neo4j 后验证连接、事务导入、参数化读查询和故障关闭；保留 mock 仅作单测替身。本地未配置 Neo4j，因此本轮未执行导入。
5. 当前 Hybrid+KG runtime 的图谱仍为空；待导入经过复核的关系后，在同一问题集对比 Hybrid 与 Hybrid+KG，逐题记录 KG 增益和错误证据。

## 验收门槛

- 文档与当前代码/依赖/模型配置无矛盾；环境说明指出所需但未入库的大文件。
- 评测报告可从冻结输入重建，逐题结果与汇总指标同时提供，gold 经人工复核。
- 真实组件缺失时标记 `NOT_RUN`，不回退成伪装的生产效果结果。
- 图谱导入具备可追溯证据、重复运行稳定、校验报告和 mock/Neo4j 能力状态。
