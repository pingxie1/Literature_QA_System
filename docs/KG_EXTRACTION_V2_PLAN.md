# 知识图谱抽取 V2 优化计划（核验修订版）

编写日期：2026-12-23。状态：已实施，见 [V2 验收报告](KG_EXTRACTION_V2_REPORT.md)。基线提交 `30f1a90`，加上实施前的页码映射改动。

## 1. 目标

1. 覆盖全部 20 篇正式语料（P001–P020）。P020（OpenScholar）已在上游交付，本仓库尚未入库。
2. 补齐 6 类实体（Paper、Author、Method、Task、Dataset、Metric）和 7 类关系（AUTHORED_BY、PROPOSES、USES、APPLIED_TO、USES_DATASET、EVALUATES_WITH、CITES）。
3. 严格区分“提出”和“使用”，杜绝把已有方法、被综述对象、流程步骤或本文基准误判为另一种关系。
4. 补全 CITES，提高参考文献解析和正文引用匹配的覆盖率。
5. 抽取管道完全离线、确定性可复现，不调用外部模型 API（API 额度只留给问答）。语义判断由 Agent 在实施阶段逐篇完成，沉淀为版本化核验表。
6. 交付边界：抽取管道、20 篇 v2 图谱产物、质量报告和离线测试。本次不改 Neo4j 导入和问答检索路由。
7. 基于当前工作区新建分支 `feat/kg-extraction-v2` 并推送到 `origin`，不改 `main` 和历史分支。

## 2. 已定决策

| 议题 | 决定 |
|---|---|
| 抽取路线 | 确定性规则 + Agent 逐篇核验表，不调用外部 LLM API |
| 语料范围 | 20 篇，含 P020 |
| 分支基线 | 当前工作区（保留页码映射改动），新分支 `feat/kg-extraction-v2` |
| 论文提出的数据集和指标 | 放宽 PROPOSES 端点：允许 Paper→Method、Paper→Dataset、Paper→Metric。关系类型仍为 7 类，校验器类型矩阵同步修改 |
| 子组件的提出判定 | 原文明确是本文新提出的方法或组件都判 PROPOSES，可以多条，每条必须有贡献证据。已有方法判 USES。公式和流程步骤不单独建实体 |
| 入库范围 | 只提交代码、20 份核验表、测试和报告。图谱产物不入库，用一条命令在本地重新生成 |

## 3. 现状核验结论

### 3.1 当前图谱

- Curated v1：10 篇来源论文、81 个 Paper 节点、71 条 CITES，只含人工复核过的引用候选。
- `data/graph/v2/_shadow`：19 篇，2,059 个实体、1,916 条关系，只有 A 通道（方法）和 C 通道（引用）。没有作者、数据集、指标、任务，也没有 P020。
- 19 篇共 1,810 条参考文献，匹配 1,654 条（91.4%）：解析失败 32 条，正文未找到引用 124 条，正文引用找不到条目 87 条。覆盖率最低的是 P010（71.7%）、P006（73.8%）、P019（81.0%）、P017（82.4%）、P003（83.5%）。阶段 C 的解析修复在内存复跑中已达到 1,691 条，但没有落盘。
- 上游 20 篇结构化 JSON 都带 authors、method.proposed、method.used_not_proposed、task、datasets、metrics 及字段级原文证据，原料已齐。

### 3.2 现行 PROPOSES 规则的失真样例

现行规则是 `proposed[0]` → PROPOSES，其余全部 → USES。抽查发现：

| 论文 | 问题 |
|---|---|
| P003 GraphRAG | `proposed` 是“阶段 1 … 阶段 6”的流程步骤，真正提出的 GraphRAG 不在列表里 |
| P008、P017 综述 | `proposed` 是分类体系和综述框架。数据集 role 为 `surveyed_benchmark`，只是被综述，并未使用 |
| P012 STARK、P018 CRAG | `proposed[0]` 是本文构建的基准数据集，不是方法 |
| P013、P015、P016 | `proposed[0]` 是中文流程或问题拆解描述 |
| P020 OpenScholar | 8 个 `proposed` 中多数是本文新设计的组件，按现行规则会被记成 USES |

抽取规范对应条款：第 136、395 行（PROPOSES 必须有“本文提出、设计或作为主要技术贡献引入”的证据）；第 134、330 行（USES_DATASET 必须证明实际使用，背景或综述中提及的不建边）；第 426–429 行（按贡献描述判断，不按“是否包含已有方法”机械判断）。

### 3.3 不能破坏的既有产物

- `data/graph/curated/v1/manifest.json` 记录了 19 个 shadow 文件的 SHA-256。`scripts/build_curated_graph.py` 要求 `_shadow` 下正好 19 个文件。71 条已确认引用的 `shadow_path` 和关系编号（如 `P002_R025`）指向这些文件。**v2 产物不得写入或覆盖 `_shadow`。**
- 人工基线 `P001_graph.json` 字节不变（现有测试已约束）。
- 当前生效的切块版本是 `v3_s30_pages`，问答运行时和向量索引依赖它。**新切块版本不得改动 `data/chunks/ACTIVE`。**
- K1 复核记录 `storage/logs/review_decisions_v1.json` 共 552 项：引用候选确认 71、驳回 2（`P017_R026`、`P017_R034`）；告警确认 271（KEEP 117、FIX 154）、驳回 208。

### 3.4 P020 入库条件

- `scripts/ingest_reviewed_corpus.py` 的来源目录（`Literature Question Answering System Integrating RAG and Knowledge Graph/data/literature`）已不存在，需要改为读取上游 `语料清理与复核系统/02_语料库/正式语料`。
- 上游 `run.py status`：P020 在批次 `B20261221-5b80b8` 已交付，复核项 46 个，待裁决 0。登记为 `PASS_WITH_REVIEW`。
- 上游正式语料目录里没有 `P020_clean.pages.json`，需要运行上游 `04_清理程序/export_page_maps.py` 生成。

## 4. 架构

```mermaid
flowchart TD
    Upstream["上游正式语料 P001-P020"] --> Ingest["入库：只新增 P020，核对前 19 篇正文哈希不变"]
    Ingest --> Chunks["新切块版本 v3_s30_pages_p020，不改 ACTIVE"]
    Draft["核验表草稿生成脚本"] --> Tables["Agent 逐篇核验表 aliases/P001-P020.json"]
    K1["K1 复核记录 552 项"] --> Tables
    Chunks --> SeedA["A 通道：6 类实体、6 类非引用关系"]
    Tables --> SeedA
    Chunks --> CitesC["C 通道：增强解析与匹配"]
    Tables --> CitesC
    SeedA --> Applied["证据耦合 APPLIED_TO"]
    Applied --> Merge["合并与重编号"]
    CitesC --> Merge
    Merge --> Validate["R1-R13 + PROPOSES/USES 守卫 + 页码回填"]
    Validate --> Out["data/graph/v2/full/ 产物 + 报告"]
    Validate --> Crosswalk["K1 对照：71 条找回、2 条驳回不复现"]
```

## 5. 实施步骤

每一步的代码改动与对应测试一起完成，不留到最后补。

### 步骤 1：建分支并整理已有改动

1. 先运行 `tests/test_page_mapping.py` 和全量 pytest，确认工作区现有页码映射改动可用。
2. 基于当前工作区创建分支 `feat/kg-extraction-v2`。
3. 单独提交现有页码映射改动，与本次图谱改动分开，便于审阅和回退。

### 步骤 2：P020 入库与新切块版本

1. 改写 `scripts/ingest_reviewed_corpus.py`：来源改为上游正式语料；复核状态取自上游交付状态；写入 `data/raw/P020_clean.md`、`data/extraction/P020_paper.json`、`data/metadata/papers/P020.json`。对已存在的 19 篇先比对 SHA-256，一致则跳过；不一致时停止并报告，不静默覆盖。
2. 运行上游 `export_page_maps.py` 生成 `P020_clean.pages.json`。
3. 运行 `build_chunks.py --version v3_s30_pages_p020 --no-activate`。核对前 19 篇的块编号、正文和 `chunk_uid` 与 `v3_s30_pages` 完全一致，保证问答评测题和 Curated v1 的证据定位不受影响。
4. `scripts/extract_graph.py` 增加 `--chunks-version` 参数，显式读取新版本，不依赖 ACTIVE。

### 步骤 3：核验表契约与 PROPOSES/USES 判定

扩展 `src/extraction/alias.py`，核验表从“方法名映射表”升级为“单篇语义核验表”：

- **方法条目**：显式写 `relation_type`（PROPOSES / USES / 不建边）、`role`、`method_category`、`canonical_name`、`aliases`，以及 `basis`（原文依据和判定理由）。删除“`proposed[0]` 必为 PROPOSES”的硬编码，`only_first_as_proposes` 配置项改为由核验表决定。
- **补建实体**：允许 Agent 补建结构化 JSON 未列出的实体（如 P003 的 GraphRAG）。证据只能取自白名单字段或原文正文，并且必须通过 R1 原文定位。
- **数据集、指标、任务段落**：规范名、别名、`origin`（`proposed_by_this_paper` / `used` / `surveyed_only`）、指标分类、证据覆盖。
- **引用修正段落**：目标名修正、K1 已确认的 `resolved_target`、语料内互引标注 `cited_corpus_paper_id`。
- **溯源字段**：每条裁决记录 `decided_by: Agent`，与上游“Agent 代裁决单独标记”的约定一致，不冒充人工核验。

PROPOSES/USES 判定标准（写进核验表说明和报告）：

| 情形 | 判定 |
|---|---|
| 原文明确是本文新提出、设计的方法、模型、框架或组件，且有贡献句证据 | PROPOSES（可多条） |
| 本文构建的基准数据集或新评测指标 | PROPOSES（Paper→Dataset / Paper→Metric） |
| 沿用、引用或作为基线的已有方法 | USES，并填写 role |
| 本文实验实际使用的已有数据集、指标 | USES_DATASET / EVALUATES_WITH |
| 综述中仅被介绍的方法、数据集、指标 | 不建边；分类体系不作为 Method |
| 公式、相似度函数、流程步骤 | 不单独建实体，可作为所属方法的证据 |
| 无法判定 | 不建边，记 `review_items(proposes_or_uses)` |

### 步骤 4：扩展 A 种子通道

改造 `src/extraction/seed_channel.py`，`build_for_paper` 保持签名兼容：

- **Author + AUTHORED_BY**：读取 `authors[]` 和 `authors_evidence[]`，证据取署名行原句。
- **Dataset + USES_DATASET / PROPOSES**：按核验表 `origin` 决定关系类型；`surveyed_only` 不建边。表格行证据走 R1b 单元格定位，定位不到时由核验表补正文原句。
- **Metric + EVALUATES_WITH / PROPOSES**：映射到 `METRIC_CATEGORIES`。
- **Task + APPLIED_TO**：只建 Task 实体。APPLIED_TO 按设计文档的 `coupled_applied_to` 实现：在正文段落里找同时独立提及方法和任务的完整原句，找不到不建边，记 `uncertain_relation`。禁止同篇笛卡尔积。
- **守卫**：同一实体同时出现 PROPOSES 和 USES 时阻断建边；PROPOSES 证据只有借用句式（following、we adopt、we use）而没有提出句式时告警，要求核验表显式确认。

### 步骤 5：增强 C 引用通道

改进 `src/extraction/references_parser.py` 和 `src/extraction/cites_channel.py`：

1. 先把阶段 C 已验证的解析修复落进主流程（目标：19 篇匹配数不低于 1,691 条）。
2. 逐类处理剩余失败：机构作者、年份位置异常、LaTeX 和跨行噪声、出版信息被误取为标题；正文侧补齐 `Author 2020`、`Author et al., (2020)`、所有格、方括号作者年、多词姓氏、数字上标与区间变体、表格和题注中的引用。
3. 优先处理覆盖率最低的 P010、P006、P019、P017、P003，以及新增的 P020。
4. 删除未生效的 `MAX_REFERENCES = 200` 常量（`max_references` 参数实际未被使用，P008 的 573 条已全部处理），避免误导。
5. 实体编号保持篇内格式 `Pxxx_CITEDnnn`；指向语料内论文时只加 `cited_corpus_paper_id` 属性，不跨篇合并。

### 步骤 6：Agent 逐篇核验

1. 新增 `scripts/draft_review_tables.py`：从结构化 JSON 生成 20 份核验表草稿，P001 的人工表原样保留。
2. 把 K1 复核结论导入草稿：154 条 FIX 的命名和分类意见、52 条目标名修正、2 条已驳回引用。
3. Agent 逐篇对照原文填写裁决，约 500 个方法、数据集、指标、任务条目，以及剩余疑难引用。所有证据必须是原文逐字片段，由 R1 机械校验，Agent 不能引入改写证据。
4. 导出抽查清单 `storage/logs/kg_v2_spot_check.csv`，覆盖全部 PROPOSES 和随机抽样的 USES、USES_DATASET、EVALUATES_WITH、APPLIED_TO，供人工复核。
5. 在 `.gitignore` 放行 `data/graph/aliases/`，让 20 份核验表入库。

### 步骤 7：合并、校验与产物

1. `src/extraction/merge.py` 支持 6 类实体合并与重编号。`src/extraction/validators.py`：PROPOSES 签名扩展为 Paper→Method / Dataset / Metric；R4 改为“综述和纯基准论文允许 0 条 PROPOSES；PROPOSES 多于 1 条时检查每条是否有贡献证据”。
2. 证据定位成功后，按块的页码映射回填 `page` 和 `pdf_pages`（来源是已核对的逐页映射，符合规范十二.4；定位不到的仍为空）。
3. 为 Dataset、Metric、Method 增加 `normalized_key` 属性（大小写和标点归一后的英文规范名），只用于后续跨论文聚合，本次不合并实体编号。
4. 产物写入 `data/graph/v2/full/{paper_id}_graph.json` 和 `data/graph/v2/full/extraction_report.json`，`_shadow` 不动。
5. 新增 K1 对照报告：按“论文 + 参考文献序号”把 71 条已确认引用映射到 v2 关系编号。

### 步骤 8：报告、测试与推送

1. 编写 `docs/KG_EXTRACTION_V2_REPORT.md`：前后对比、逐篇统计、PROPOSES 全清单和依据、K1 对照结果、抽查方法、未解决项。
2. 测试：
   - 新增：6 类实体和 7 类关系抽取、PROPOSES 守卫、`coupled_applied_to`、引用解析新格式、核验表自检、20 篇产物结构。
   - 修改：`test_alias.py`、`test_seed_channel.py`、`test_seed_self_named.py`、`test_validators.py` 中默认“第一个方法即提出”的用例，逐条注明修改理由（约束 C5）。
   - 不动：Curated v1、Neo4j 导入相关测试应原样通过。
3. 全量 pytest 通过后分提交推送 `origin/feat/kg-extraction-v2`。不创建 PR，除非另行要求。

## 6. 验收标准

| 项 | 标准 |
|---|---|
| 覆盖 | 20/20 篇生成产物 |
| 结构校验 | 20 篇 R1–R13 error = 0 |
| P001 对照人工基线 | CITES 重合度 ≥ 0.8；PROPOSES 集合一致；Author 8/8；Dataset ≥ 5/6；Metric ≥ 3/4；APPLIED_TO ≥ 3/5 |
| 引用覆盖 | 19 篇匹配数 ≥ 1,691；P020 单列 |
| K1 一致性 | 71/71 条已确认引用找回；`P017_R026`、`P017_R034` 不复现为 CITES；52 条目标名修正已应用 |
| 提出/使用 | 每条 PROPOSES 都有贡献句证据和 `basis`；同一实体不同时有 PROPOSES 和 USES；综述论文无 `surveyed_only` 的 USES_DATASET |
| 不破坏既有产物 | `_shadow`、`curated/v1`、`P001_graph.json`、`data/chunks/ACTIVE` 哈希不变；前 19 篇块编号不变 |
| 可复现 | 同一输入重复运行两次，产物逐字节一致 |
| 回归 | 全量 pytest 通过，真实退出码为 0 |

## 7. 风险与对策

| 风险 | 对策 |
|---|---|
| Agent 核验量大（约 500 项 + 疑难引用） | 草稿脚本先填机械字段，Agent 只做语义裁决；先做 P001–P003 校准尺度，再分批推进 |
| Agent 判断偏差 | 每条带原文依据；全部 PROPOSES 进抽查清单；报告标明“Agent 核验，非人工” |
| 表格行证据无法定位 | 走 R1b 单元格坐标；仍失败时由核验表补正文原句 |
| 放宽 PROPOSES 签名影响下游 | 下游 Curated 导入只接受 CITES，本次不接入；在报告中注明 Neo4j 适配是后续工作 |
| 改写入库脚本误覆盖前 19 篇 | 哈希比对，不一致即停止 |
