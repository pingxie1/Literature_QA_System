# 知识图谱抽取 V3 实施计划（V2 验收后的后续优化）

> 状态：计划稿，未实施。起点为 `feat/kg-extraction-v2`（提交 `5b4aad0`）。
> 实施时从该分支切出 `feat/kg-v3`。工作区里未提交的文档整理需先由你单独提交，本计划不处理。

## 0. 不变的约束

- 抽取过程不调用外部 LLM API。语义判断由 Agent 读原文完成，外部 API 只在 C4 跑最终问答时使用。
- 以下内容不修改：`data/graph/v2/_shadow`、curated v1、`语料清理与复核系统/.../P001_graph.json` 基线、`main` 分支。
- `data/chunks/ACTIVE` 只在 C4 评测通过后才切换。
- Windows 环境：
  - git 路径 `E:\Git\cmd\git.exe`，Python 路径 `E:\anaconda\python.exe`。
  - PowerShell 不支持 `&&`，也不能在 `-c` 里嵌套双引号。临时分析脚本一律写成文件再执行。
- 每个阶段结束时都要满足：`python scripts/extract_graph.py --all --chunks-version v3_s30_pages_p020` 0 错误、全量 pytest 通过，然后单独提交。

## 1. 现状核验结论（实施依据）

| 项 | V2 实测 | V3 目标 |
| --- | --- | --- |
| P001 USES 对照基线 | 缺 `BM25 Hard Negatives`、`DPR + BERT Reader` | 8/8（基线 R013/R014 重复，只算一次） |
| P001 APPLIED_TO 对照基线 | 3/5，缺 Fusion→Passage Retrieval、Reader→ODQA | 5/5 |
| 置信度 | 2,411 条全部为 `high` | 按来源和复核状态分级 |
| 孤立节点 | 41 个（24 个 Task，17 个 CITED） | 非 Paper 类型为 0；CITED 全部有处置标记 |
| 跨论文共享规范名 | 33/268 | 明显提高，并有全局 ID |
| 下游 | 只支持 Paper/CITES | v2 全类型入库，问答可查方法/数据集/指标 |

### 1.1 APPLIED_TO 逐条初审（Agent 已读证据）

现有 APPLIED_TO 全部由共现规则生成。初审结论如下，实施时写入各篇核验表的 `applied_to` 字段。

- **P001**
  - 保留：R027、R028（BM25 是检索/问答的事实标准方法）、R029、R030。
  - 新增：BM25+DPR Linear Fusion → Passage Retrieval；DPR + BERT Reader → Open-Domain Extractive QA。
- **P002**
  - 保留：R041–R047。
  - 拒绝：R048 DPR→ODQA。引文讲的是“沿用 DPR 的数据划分”，不能证明 DPR 被应用于该任务。
  - 新增：RAG → Abstractive QA；RAG → Fact Verification。这两个任务目前是孤立节点。
- **P003**：R033 Vector RAG→Global Sensemaking 关系成立，但现有引文是否定句。改用 “root-level GraphRAG … iterative question answering that characterizes sensemaking activity … over vector RAG” 这一句。
- **P004**
  - T001 Multi-hop Retrieval 的别名 `multi-hop question answering` 挂错了，应移到 T002 Multi-hop QA。
  - 移动后 R032 重新判定，并由 R035 所在句补出 HippoRAG→Multi-hop Retrieval。
  - 其余 R033–R039 保留。
- **P005**
  - T002 “Retrieval Evaluation” 是评价维度而不是研究任务，改为 `excluded`。改后 R025 随之消失。
  - T001 Multi-hop QA 目前孤立。已核实：P005 正文中“multi-hop”只出现在参考文献里的 HotpotQA 标题中，正文从未使用这一说法。因此不能靠任务名做证据耦合，也不能引用参考文献区的文字（会被 R11 拒收）。
  - 处理办法：先在正文中查找作者对任务的实际称呼，例如结合 HotpotQA 设置描述的 question answering / response generation。找到后把规范名或别名改成原文说法，再建 KG²RAG → 该任务。仍找不到就改为 `excluded`，并在报告中说明原因。
- **P006**：R026–R029 保留。T003 Zero-shot Retrieval 需读原文确认：能找到证据就补 APPLIED_TO，找不到就改为 `excluded`。
- **P007**
  - R033、R034 保留。
  - 拒绝 R035 GTR-XXL→Open-Domain QA：GTR-XXL 只用于 ASQA，ASQA 属于长文本生成。
  - 拒绝 R036 Reflection Tokens→ODQA：引文讨论的是训练数据配比风险，不是应用关系。
  - 新增 Self-RAG → Closed-set Tasks、Self-RAG → Open-Domain QA。
- **P009–P011、P013**：现有边全部保留。
- **P012**：T001 Semi-structured Retrieval 孤立，补 BM25 / DPR / ada-002 等检索器 → 该任务。
- **P014**：补 GRAFT-Net → ODQA（T001 孤立）。
- **P015**：保留 R016；补 PullNet → ODQA。PullNet 是本文提出的方法，目前却没有任何 APPLIED_TO。
- **P016**：补 Virtual Global Node Augmentation / Reverse Edge Augmentation → KGQA、KGA。
- **P018**：三个 Task 是基准任务，被评测的是 LLM 或系统。按证据补齐 APPLIED_TO；找不到证据的改为 `excluded`。
- **P019**：补 QA-GNN → Science QA。R021 的任务别名 `question answering` 过泛，改用含 commonsense 的引文，并删除该别名。
- **P020**：补 OpenScholar → Long-form QA。

### 1.2 孤立被引条目（17 个）

P005 CITED023/024、P006 CITED022/033、P009 CITED012、P010 CITED009/010/068/069、P013 CITED043、P014 CITED003、P016 CITED011、P019 CITED025/026/033/034、P020 CITED034。

其中 P010 CITED068 与 CITED069 是同一篇 MCTest 的重复书目。

## 2. 阶段 A：质量收口

### A1. 核验表支持显式 APPLIED_TO，并补齐召回缺口

**代码改动**

- `src/extraction/alias.py` 中的 `check_review_table`：允许表顶层出现可选字段 `applied_to`，格式如下：

  ```json
  "applied_to": [{
    "method": "BM25+DPR Linear Fusion", "task": "Passage Retrieval",
    "decision": "CONFIRMED",
    "quotes": ["In addition to DPR, we also present the results of BM25, ... and BM25+DPR, using a linear combination ...",
               "Table 2: Top-20 & Top-100 retrieval accuracy on test sets, ..."],
    "basis": "表 2 报告该融合方法的检索准确率", "decided_by": "Agent"
  }]
  ```

  校验内容：
  - `method` 和 `task` 必须是本表中 Method / Task 条目的 `canonical_name`。
  - `decision` 只能是 `CONFIRMED` 或 `REJECTED`。
  - `quotes` 不能为空，`basis` 不能为空，`decided_by` 只能是 `Agent` 或 `human`。
  - 同一对 (method, task) 不能重复出现。
- `src/extraction/seed_channel.py` 中的 `build_reviewed_seed`：
  - `CONFIRMED` 的条目逐条建边，每条 quote 生成一条证据。R12 会拼接全部证据来判断耦合，所以允许“一句提方法、一句提任务”。
  - 共现规则 `coupled_applied_to` 生成的组合：若在表中被标为 `REJECTED` 则跳过；若已显式确认则去重。
- `scripts/extract_graph.py` 中的 `compare()`：增加 `USES` 和 Method 集合的召回率，写入 `extraction_report.json` 的 `p001`。

**核验表改动（Agent 作业）**

P001 改两条条目、新增一条：
- `proposed[4]` 改为：Method `DPR + BERT Reader`，分类 `System_Architecture`，关系 USES，`role=other`。别名为 `end-to-end question answering system`、`neural reader`。引文：“We implement an end-to-end question answering system in which we can plug different retriever systems directly.”
- 新增正文条目：`BM25 Hard Negatives`，分类 `Training_Strategy`，`role=negative_sampling`。别名为 `BM25 negative passage`、`BM25 negatives`。引文：“We find that adding a single BM25 negative passage improves the result substantially while adding two does not help further.”
- `BM25+DPR Linear Fusion` 补别名 `BM25+DPR`。

`applied_to` 字段：20 篇都要写全，逐条落实 §1.1 的结论。约 45 条现有边，加上约 20 条新增边。

**验收**
- P001 USES 8/8，APPLIED_TO 5/5。
- 每条 APPLIED_TO 都有 Agent 或人工裁决，不存在只靠共现、未经核验的边。

### A2. 处理孤立节点，新增 R14

**任务节点**
- `build_reviewed_seed` 不再为 `origin=surveyed_only` 的 Task 建实体（P008 的 7 个、P017 的 3 个），改为记入产物新字段 `scope_excluded: [{source_field, canonical_name, reason: "survey_scope"}]`，以便追溯。
- 其余 14 个孤立 Task 按 §1.1 处理：要么补边，要么改为 `excluded`。

**被引条目**
- 核验表 `citations[pos]` 新增两种用法：
  - `{"decision": "CONFIRMED", "surface": "Clark and Gardner (2018)"}`：surface 必须逐字出现在某个正文块中，`build_cites` 用它作为正文证据建 CITES。
  - `{"decision": "NOT_CITED", "basis": "..."}`：保留实体，并加标记 `"unmatched_reference": true`，不再生成 review 项。
- Agent 逐条在正文中检索作者、缩写或数据集名。重复书目（P010 MCTest）保留被引用的那一条，另一条标为 `REJECTED`，理由写“重复书目”。

**R14（`src/extraction/validators.py`）**
- 位置：R13 之后、R10 之前。
- 规则：没有任何关系的非 Paper 实体判为 error。计划原文只要求在 manual 档执行，建议 auto 档也判 error，否则 20 篇的自动构建验收不到这条规则。
- 没有关系、也没有 `unmatched_reference` 标记的 Paper 实体判为 warning。
- `REVIEW_ISSUE_TYPES` 增加 `"R14": "schema_issue"`，模块文档和 `summary()` 中的 “R1–R13” 一并改为 “R1–R15”。

**测试**：在 `tests/test_validators.py` 中覆盖三种情况：非 Paper 孤立判 error、带标记的 Paper 孤立通过、不带标记的 Paper 孤立判 warning。

### A3. 复核表：Agent 预审，人工确认

**`scripts/build_review_sheet.py`（新）**
- 输入：`data/graph/v2/full/*_graph.json` 中现存的 review_items，加上重新抽样的 v3 抽查样本。
- 输出：`storage/logs/kg_v3_review.csv`（UTF-8 带 BOM，不进 git）。
- 抽样：固定 seed，按关系类型分层，每类抽 40 条，不足 40 条的全抽。依据见 A5 的样本量计算。
  - APPLIED_TO 和 PROPOSES 全量复核。
  - CITES 抽 40 条，AUTHORED_BY 抽 40 条。
- 行键用 `(paper, relation_type, source_name, target_name)`，不用 relation_id，因为合并时会重新编号。
- 列：`row_id, kind(spot_check|review_item), paper, relation_type|issue_type, source, target, pdf_pages, quotes, basis, agent_verdict(correct|incorrect|uncertain), agent_reason, agent_fix, disputed(yes|no), human_verdict(agree|disagree|空), human_note`。
- `agent_fix` 只允许以下几种 JSON 操作：
  - `exclude_entry`（按 source_field 指定）
  - `set_relation`（例如 PROPOSES 改为 USES）
  - `reject_applied_to`
  - `reject_citation`
  - `cite_surface`
  - `not_cited`
- `disputed=yes` 的条件：`agent_verdict` 为 `incorrect` 或 `uncertain`，或者 `agent_fix` 不为空。

**Agent 作业**：逐行读引文和原文，填写 `agent_verdict`、`agent_reason`、`agent_fix`。

**你的作业**：只看 `disputed=yes` 的行，填写 `human_verdict`。其余行可以抽看。

**`scripts/apply_review_decisions.py`（新）**
- 只处理 `human_verdict` 不为空的行：
  - `agree`：执行 `agent_fix`。
  - `disagree`：不执行，最终结论取 Agent 结论的反面；若 Agent 原判为 `correct`，则需要在 `human_note` 中写明修正方式，否则脚本报错。
- 被人工确认的条目写入 `verified_by: "human"`，具体位置：
  - 核验表 `entries[*]`
  - `applied_to[*]`
  - `citations[pos]`
- 可重复执行（重复运行结果不变）。运行结束打印“已应用 / 跳过 / 冲突”的计数。
- `check_review_table` 相应放行 `verified_by` 字段。

### A4. 置信度分级

每条关系新增 `origin` 和 `verified_by` 两个字段，并据此推导 `confidence`。

| 关系来源 | origin | 默认 verified_by |
| --- | --- | --- |
| AUTHORED_BY（来自元数据，并已定位到署名段） | `seed_structured` | `none` |
| 核验表中的结构化字段条目 | `seed_structured` | `agent`（人工确认后为 `human`） |
| 核验表中的 body 条目、显式 applied_to | `agent_judged` | `agent` / `human` |
| 自动匹配的 CITES | `citation_matched` | `none`；有 Agent 修正为 `agent`；有 K1 `human_decision` 或人工确认为 `human` |
| 未经裁决的共现 APPLIED_TO | `cooccurrence` | `none` |

推导规则：先按 origin 取基础档（`seed_structured`=high，`citation_matched`=medium，`agent_judged`=medium，`cooccurrence`=low），再按复核状态调整：`agent` 升一档，`human` 直接为 high。

改动位置：
- `seed_channel._relation`：增加两个参数。
- `cites_channel`：建边时写入这两个字段。
- `merge.py`：最后统一计算 `confidence`。
- `validators.py`：R11 字段白名单放行；R5 增加对 `origin` 和 `verified_by` 枚举的校验。
- `extraction_report.json`：增加 `confidence_counts` 和 `verified_by_counts`。

### A5. 准确率与 V3 报告

**样本量依据**：95% Wilson 下界要达到 0.85，全对时至少需要 22 条；每类 40 条时最多允许错 1 条（错 1 条下界约 0.87，错 2 条约 0.84）。

**统计口径**：每行优先采用人工结论，没有人工结论时采用 Agent 结论。报告中分开列出“人工已确认数 / Agent 预审数”，不把 Agent 预审冒充为人工结论。

**统计脚本**：在 `scripts/build_review_sheet.py` 中增加 `--stats` 选项，或新建 `scripts/kg_precision.py`。它复用设计文档中 FIX-12 的 Wilson 公式，输出 `storage/logs/kg_v3_precision.json`。

**通过标准**
- PROPOSES/USES 混淆为 0。
- 每类核心关系的 Wilson 下界不低于 0.85。
- 不达标的类型先修正，再补抽样本。

**报告**：撰写 `docs/KG_EXTRACTION_V3_REPORT.md`，内容包括：
- 召回对照表、准确率表
- 孤立节点处置结果、置信度分布
- 待人工确认的行数

## 3. 阶段 B：跨论文全局实体层

**`src/extraction/global_registry.py`（新）**

1. 清洗噪声：去掉规范化名称末尾混入的脚注数字（如 `complexwebquestions11`），并把版本或日期后缀拆成 `variant`（如 `englishwikipediadump20181220` 拆为 `englishwikipedia` 加变体 `dump 2018-12-20`）。
2. 合并：按清洗后的键，并参考人工映射表 `data/graph/aliases/global_registry.json`（进 git），生成全局 ID `G_{TYPE}_{key}`，例如 `G_DATASET_naturalquestions`。
3. 变体归父：子数据集或版本归入父实体，变体名记在 `variant` 字段。
   - 例子：`naturalquestionsopen`、`starkamazon/mag/prime`、`fever2way/3way`、`triviaqaunfiltered`、`webquestionssp`。
   - 不新增关系类型。
4. 防误合并：`complexwebquestions` 与 `webquestions`、`recall5` 与 `recall50`、`accuracy` 与 `citationaccuracy` 这类子串相近的名称，都不自动合并。Agent 根据子串和编辑距离生成候选，写入 `global_registry.json` 草稿，你确认后生效。
5. Paper 实体：`cited_corpus_paper_id` 相同的被引条目映射到语料内论文的全局 ID `G_PAPER_Pxxx`。

**产出**：`data/graph/v2/full/global_index.json`，结构为 `{global_id, entity_type, canonical_name, variants, members:[entity_id], papers:[Pxxx]}`。

**R15**：作为 `validate_global_index()` 实现，在 `extract_graph.py` 末尾调用。检查三项：
- 规范名不重复
- 每个成员都真实存在，且成员类型与全局实体一致
- 每个实体最多属于一个全局实体

**测试**：新增 `tests/test_global_registry.py`，覆盖噪声清洗、变体归父、禁止误合并和 R15。

**验收**：报告给出“出现在 2 篇及以上论文中的全局实体数”，并与当前的 33 对比。

## 4. 阶段 C：下游接入与评测

### C1. Curated v2

- `scripts/build_curated_graph.py` 增加 `--version v2` 参数，v1 的行为和哈希保持不变：
  - 第 30 行、第 105–121 行硬编码的 19 篇 `_shadow` 路径改为按版本选择。
  - v2 读取 `data/graph/v2/full/` 和 `global_index.json`。
- 输出到 `data/graph/curated/v2/`（不进 git）。
- 收录规则：
  - `verified_by` 为 `agent` 或 `human` 的关系直接收录。
  - `verified_by=none` 的关系，只有当 origin 是 `seed_structured` 或 `citation_matched`、且该关系类型在 A5 中达标时才收录。
  - origin 为 `cooccurrence` 且未经核验的关系不收录。
  - 带 `unmatched_reference` 标记的实体不收录。
  - 计划原文只写了按 verified_by 收录。严格执行会排除约 1,750 条自动 CITES，所以采用上面这条按类型准确率放行的补充口径。
- 测试：扩展 `tests/test_build_curated_graph.py`，断言 v1 的冻结哈希不变。

### C2. Neo4j 导入

- `src/knowledge_graph/curated_import.py`：第 24–25 行的 `ALLOWED_*` 常量改为按版本取值的字典。v1 仍为 Paper/CITES，v2 采用 `validators.RELATION_SIGNATURE` 的完整类型矩阵。第 185 行和第 223 行的检查改为按版本判断。
- `src/knowledge_graph/curated_neo4j.py`：第 40、79、101、201、226 行写死了 `:Paper` 和 `:CITES`。改为从白名单映射中取标签和关系类型，原始输入永远不直接拼进 Cypher。`neo4j_client.py` 第 147–251 行已有的 f-string MERGE 也要确认走同一份白名单。
- 全局实体使用独立标签 `:Dataset`、`:Method`、`:Metric`、`:Task`，以 `global_id` 作为唯一约束。逐篇实体通过 `INSTANCE_OF` 连到全局实体（仅存在于 Neo4j 投影层，不进入抽取 schema）。
- 用独立的 `dataset_id`（如 `curated_v2`）与 v1 并存，回滚时按 `dataset_id` 删除。
- 测试：扩展 `tests/test_import_curated_graph.py` 和 `tests/test_neo4j_curated_runtime.py`，用 mock 驱动，不依赖真实数据库。

### C3. 检索路由

- `src/retrieval/entity_strategy.py`：新增四类意图，问句中出现论文名或语料编号时绑定到具体论文：
  - 方法类：“提出了什么”“用了什么方法”
  - 数据集类：“用了哪些数据集”“哪些论文用了 NQ”
  - 指标类：“用什么指标评测”
  - 任务类：“用于什么任务”
- `src/retrieval/graph_search.py`：保留第 26 行沿 CITES 出边查询的原逻辑，另外新增以下五类 Cypher 模板：
  - `PROPOSES`
  - `USES`
  - `USES_DATASET`
  - `EVALUATES_WITH`
  - `APPLIED_TO`

  跨论文聚合通过全局实体完成，结果附带 `evidence_text` 和 `pdf_pages`。
- 图检索结果以“图谱证据”的形式进入提示词，并能被 `citation_validator` 校验。引用类问题的路径和行为保持不变。
- 测试：新增路由单元测试；确认原有 `tests/test_i1_citation_routing.py` 不受影响。

### C4. 评测与上线

- 新增 `eval/kg_relation_probe_v1.json`，30–40 题，覆盖：
  - 单篇方法、数据集、指标、任务各约 6 题
  - 跨论文聚合约 8 题
  - 区分 PROPOSES 和 USES 约 6 题（例如“DPR 是 P002 提出的吗”）
- 扩展 `scripts/evaluate_kg_retrieval.py`，对比“不用图谱 / v1 / v2”三种设置，用现有统计工具输出 Hit 和答案正确率。
- 前置条件：Neo4j 已启动；外部 LLM API 只做 `LLM_API_KEY` 是否存在的检查，不读取也不打印密钥值。
- 通过后：
  1. 把 `ACTIVE` 切换为 `v3_s30_pages_p020`，让 P020 上线。
  2. 运行 `eval/gold.json` 回归，结果不得变差。
  3. 如果变差，就把 `ACTIVE` 回退到 `v3_s30_pages`。

## 5. 提交顺序与工作量估计

| 序 | 提交 | 主要文件 | 估计 |
| --- | --- | --- | --- |
| 1 | feat(extraction): 核验表支持显式 APPLIED_TO 与 surveyed_only 不建实体 | alias.py, seed_channel.py, tests | 0.5 天 |
| 2 | feat(extraction): 被引条目 surface/NOT_CITED 处置与 R14 | cites_channel.py, validators.py, tests | 0.5 天 |
| 3 | data(kg): 20 篇核验表补召回、APPLIED_TO 全量裁决、孤立处置 | aliases/v2/*.json | 1–1.5 天（Agent 读原文） |
| 4 | feat(extraction): origin/verified_by 与置信度分级 | seed/cites/merge/validators | 0.5 天 |
| 5 | feat(kg): 复核表生成、回写与准确率统计 | 两个新脚本, tests | 1 天 + 你的复核时间 |
| 6 | docs(kg): V3 报告（阶段 A） | KG_EXTRACTION_V3_REPORT.md | 0.5 天 |
| 7 | feat(kg): 全局实体层与 R15 | global_registry.py, global_registry.json | 1 天 + 你确认映射表 |
| 8 | feat(kg): Curated v2 | build_curated_graph.py | 0.5 天 |
| 9 | feat(neo4j): 按版本导入全部类型 | curated_import.py, curated_neo4j.py | 1 天 |
| 10 | feat(retrieval): 方法/数据集/指标/任务路由 | entity_strategy.py, graph_search.py | 1–1.5 天 |
| 11 | eval(kg): 关系探针题、对比评测、ACTIVE 切换 | eval/, evaluate_kg_retrieval.py | 1 天 |

## 6. 需要你参与的节点

1. 开工前：单独提交工作区里的文档整理。
2. A3：确认复核表中 `disputed=yes` 的行。预计几十行，不是全部 200 余行。
3. B2：确认 `global_registry.json` 中的合并与变体候选。
4. C4：启动 Neo4j，并确认允许使用外部 API 跑最终问答。

## 7. 风险

- **显式 APPLIED_TO 证据**：计划依赖“多句证据拼接满足 R12”。若某些组合在原文中找不到任何同时覆盖方法和任务的证据，宁可不建边，也不放宽 R12。
- **新增别名的副作用**：为满足耦合新增的别名（如 `end-to-end question answering system`）可能让共现规则产生新边。A1 完成后要再跑一遍，确认没有未经裁决的共现边。
- **重新编号**：relation_id 会因合并而变化，所有复核产物都按名称键关联，不依赖 relation_id。
- **结论口径**：在人工确认之前，准确率只能写作“Agent 预审口径”，报告中必须标明。
- **范围外**：引用校验器的误拒问题（P012 Hit@1、P006 年份）和 17 道待补 Gold 题，与抽取无关，不纳入本计划。
