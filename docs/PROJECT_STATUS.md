# 项目现状

## 2026-12-25 当前状态（20 篇 P020 上线 + Curated v3 + 定义通道默认启用 + V1–V4 验证）

各轮演进见 [优化历史](OPTIMIZATION_HISTORY.md)，V1–V4 综合验证细节见 [V1–V4 验收记录](V1_V4_VERIFICATION_REPORT.md)，当前限制与未验证边界见 [未实现清单](UNIMPLEMENTED.md)，Neo4j 多版本投影与连接检查见 [Neo4j 部署说明](NEO4J_SETUP.md)。

- **线上默认配置**　[config.yaml](../config.yaml) 默认指向 `neo4j.dataset_id=curated_v3`、`neo4j.curated_dir=data/graph/curated/v3`，并启用定义与术语专用通道（`retrieval.definition_channel.enabled=true`、`use_kg_defined_as=true`）。三路 RRF 下对 `curated_v2`/`curated_v3` 结构化关系查询已启用受控关系图槽位保护。可通过 `.env` 覆盖 `NEO4J_DATASET_ID` / `NEO4J_CURATED_DIR` 回退至 `curated_v2` 或 `curated_v1`。
- **文本语料与活动切块**　当前活动切块 `ACTIVE` 已切换至 **`v3_s30_pages_p020`**（20 篇 P001–P020，7,182 子块、1,555 父块、4,135 可索引，全部带 PDF 物理页码）及配套 BGE-M3 增量向量索引（前 19 篇 3,622 条向量与 `v3_s30_pages` 逐位一致；留出集 14 题回归保持 `Recall@5=1.0000 / nDCG@5=0.7887` 零退化）。原 `v3_s30_pages` 产物与索引保留可秒级回退。P021 仅完成离线专项回放，未纳入正式语料或图谱。
- **知识图谱（本机 `litqa-local` 三套投影隔离共存）**：
  - `curated_v3`（当前默认）：20 篇、**2,443 个逐篇实体、2,456 条业务关系**（8 类关系：7 类 V2 关系 + 2 条 `DEFINED_AS`）、278 个全局概念节点、370 条 `INSTANCE_OF`，总计 2,721 节点 / 2,826 边，实库回读 0 冲突。
  - `curated_v2`（冻结）：20 篇、2,441 实体、2,454 关系（7 类关系）、276 全局概念、368 `INSTANCE_OF`，实库回读 0 冲突。
  - `curated_v1`（冻结基线）：81 个 Paper、71 条 CITES（10 篇来源论文出边），哈希与实库回读均未变动。
- **定义与术语专用通道**　详见 [DEFINITION_CHANNEL_REPORT.md](DEFINITION_CHANNEL_REPORT.md)。离线构建产出 `v3_s30_pages`（19 篇 121 条）与 `v3_s30_pages_p020`（20 篇 132 条），100% 通过原文与页码核验。真实 BGE-M3 + bge-reranker-v2-m3 评测：开发集 34 题 `Recall@5` 由 `0.7882` 升至 **`0.8544`**、`nDCG@5` 由 `0.6812` 升至 **`0.7303`**（20 道非定义题前五名零变化，34 题零退化）；留出集 14 题保持 `Recall@5=1.0000`、`nDCG@5=0.7887` 无退化；3 题在线问答小样本复核全部通过且引用精准落点 PDF 第 3 页。
- **图谱 V3 关系检索与复核口径**　详见 [KG_EXTRACTION_V3_REPORT.md](KG_EXTRACTION_V3_REPORT.md) 与 [V1_V4_VERIFICATION_REPORT.md](V1_V4_VERIFICATION_REPORT.md)。20 篇全量 0 错误 0 警告，P001 外部基线 8 类全项 100% 召回，跨篇共享规范实体（方法/数据集/指标）由 33/268 升至 38/247；24 题零重叠独立留出关系集（`eval/kg_relation_heldout_v1.json`，真实 BGE-M3 + 重排）三组均达 21/21 Hit@5，`curated_v3` 无检索退化且为 19/21 题注入 45 条结构化关系边；175 行 7 类分层抽检表（每类 25 条，固定种子 `20261225`）已经用户授权由代理逐条对照原文与页码核验签字并幂等回写至 `data/graph/aliases/v2/P*.json`（7 类 95% Wilson 下界均为 `0.8668`；全表 370 行累计签字 181 行；须声明为用户授权代理原文核验签字，非真人专家独立标注）。
- **语料复核自动化 V2 与 P021 专项**　详见 [CORPUS_QUALITY_P021_REPORT.md](CORPUS_QUALITY_P021_REPORT.md)。下游已落地正式目录写保护、复核元数据校验、T1 书目映射、T3 附录作用域隔离、T4 复合贡献拆解与 P021 显式清单隔离回归，待真实新论文试运行采样。

### 当前后续优先级

1. **V3-B 低峰在线配对问答补跑**：在接口低峰时段（或放宽超时至 240–300s）运行 `scripts/evaluate_kg_heldout.py --top-k 5 --with-answers`，补齐 `none` vs `v3` 同题配对回答准确率。
2. **P021 Q8 真实新论文试运行**：在下一篇真实新文献（P022）上独立采样误报、漏报与有效人工耗时，并评估是否按勘误建议重制 P021 正式稿。
3. **（可选）独立第三方专家抽检**：如后续论文答辩要求独立真人专家复核，可直接复用 `storage/logs/kg_v3_human_spot_check.csv`（175 行）开展独立双盲标注。

---

## 2026-12-20 K1 交付版（历史基线留档）

**PASS_K1_ENGINEERING_WITH_OPEN_ITEMS**。复现命令及阶段证据见 [K1 综合报告](K1_K_FINAL_REPORT.md)。

- **图谱**　19 篇语料，552 条复核记录均已处置。Curated v1 含 81 个 Paper、71 条 CITES，覆盖 10 篇来源论文的部分出边。154 条 FIX 为历史处置建议（后续方法/数据集/指标/任务及引用已在 V2/V3 核验体系重建）。S3 供单篇、明确出向引用问题显式使用。
- **检索**　K1 留出集实验中，14 道自然题 A/B/S3 的原始 Recall@5 同为 1.0000。10 道引用正例 S 与 S3 按题累计命中 10/76 和 28/76，宏召回分别为 23.17% 和 69.50%。S3 平均替换 1.8 个文本槽位。该结论仅适用于本次检索设置。
- **回答**　10 道题、30 次请求，17 份实答、7 份拒答、5 次超时、1 次截断。按当时论文材料中的配对表，仅 4 题三组均有实答，不能由分组均分推断回答质量提升。原预算已用完。
- **确认范围**　[决策表](../eval/k1_gold_decisions.csv)逐题保留 PDF 页码、两次判断、终判及建议。用户授权采纳两次独立 Agent 复核均为 SUPPORTED 且终判一致的 31 题，开发集 23/34、留出集 8/14。此版本的 `verified=true` 代表项目确认，真人专家标注数仍为 0。其余 16 题 PARTIAL 和 1 题 UNSUPPORTED 保留待复核。
- **页码**　12-22 起活动切块推进至 `v3_s30_pages`，引用使用 PDF 物理页，说明见 [PAGE_MAPPING.md](PAGE_MAPPING.md)。
- **版本边界**　K 报告及论文包保留实验时的 Gold 和哈希口径。仓库分发代码、测试、评测数据与报告；模型、原始 PDF、数据库、实验日志、密钥和论文压缩包均留在本地。

## 评测口径

- `scripts/run_evaluation.py` 只演示指标纯函数，不能当作检索效果。
- 真实 BGE、LLM 和 Neo4j 评测必须记录模型与权重标识、配置、语料与索引版本、采样参数、数据集版本、逐题结果和运行时间。
- 调参只看开发集。留出集只在最终报告使用一次。S30 诊断曾点名部分 19 篇评测题，这些题已按泄漏规则留在开发集，明细见 `eval/splits.json`。
- 哈希 embedding 结果只做管线回归，不纳入效果比较。
- H、I、J、K、V3 关系探针与定义通道评测的题目范围和口径不同，不能拼成一次全量盲测。
