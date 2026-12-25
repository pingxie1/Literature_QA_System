# 图谱抽取 V3 验收记录

## 阶段 A

使用 20 篇语料和 `v3_s30_pages_p020` 候选切块。全量构建得到 2,442 个实体、2,454 条关系，校验错误和警告均为 0。保留 46 条引用诊断，其中 40 条经预审无需补边，6 条经人工确认暂不连边。73 条 K1 对照全部一致。

### P001 基线召回

按规范名比较去重后的集合。USES 基线中 R013 和 R014 指向同一目标。

| 类别 | 命中 / 基线 | 召回率 | 额外发现 |
| --- | ---: | ---: | --- |
| Method | 10 / 10 | 100% | 无 |
| AUTHORED_BY | 8 / 8 | 100% | 无 |
| PROPOSES | 1 / 1 | 100% | 无 |
| USES | 8 / 8 | 100% | BM25+DPR Linear Fusion |
| USES_DATASET | 6 / 6 | 100% | 无 |
| EVALUATES_WITH | 4 / 4 | 100% | 无 |
| APPLIED_TO | 5 / 5 | 100% | BM25 用于开放域抽取式问答 |
| CITES | 48 / 48 | 100% | 无，IoU 为 1 |

### 孤立节点

- 原 24 个孤立任务中，10 个仅属于综述范围，记入 `scope_excluded`。P005 正文以 Response Generation 描述生成任务，原 Retrieval Evaluation 是评价维度，已排除。其余任务按原文补边。未放宽 R12。
- 17 个孤立书目中，15 个逐字定位了正文引用，P010 第 68 条为重复书目，保留第 69 条。P013 第 43 条的 MPT 版本与正文有差异，保留实体并标记 `unmatched_reference`。现有孤立非论文节点 0 个。
- 6 条争议均获人工同意暂不连边。除 P013 外，P008 第 6 页的 811 无法还原，P016 第 6 页 Geva 与 Gao 书目粘连，P017 第 14 页的 [16]、[28] 缺独立端点，第 3 页的 [84] 缺条目。核验表保留决定，未修改冻结图谱。

### 关系自审（未独立验收）

构建核验表和预审样本由同一 Agent 完成，部分原始理由使用了通用措辞。下表只统计自审通过比例，无法据此估计独立审阅者判定的准确率。每类按名称键固定种子抽 40 条，PROPOSES、APPLIED_TO 全抽。本轮自审未标出 PROPOSES 与 USES 混淆。95% Wilson 下界仅反映样本量，不涵盖审阅者的系统性偏差。

| 类别 | 自审通过 / 样本 | 表内人工确认 | 仅 Agent | 自审通过率 | 自审 Wilson 下界 |
| --- | ---: | ---: | ---: | ---: | ---: |
| PROPOSES | 56 / 56 | 0 | 56 | 100% | 0.9358 |
| APPLIED_TO | 68 / 68 | 0 | 68 | 100% | 0.9465 |
| USES | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| USES_DATASET | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| EVALUATES_WITH | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| AUTHORED_BY | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| CITES | 40 / 40 | 0 | 40 | 100% | 0.9124 |

共 370 行，人工确认 6 行（均为引用提示），仅 Agent 预审 364 行，待确认 0 行。回写脚本首次应用 6 行，再次执行应用 0 行，冲突 0 行。人工结论优先，未解决的不确定样本不计为正确。

### 175 条分层原文核验签字补充（2026-12-25）

在阶段 A 全量 370 行工作表基础上，按 7 类关系分层固定种子（`seed=20261225`）每类抽取 25 条组成 175 行抽检表 `storage/logs/kg_v3_human_spot_check.csv` 并同步回填至 `storage/logs/kg_v3_review.csv`。经用户明确授权，由代理逐条对照 `data/raw/Pxxx_clean.md` 原文与 PDF 页码完成核验签字（**口径边界：用户授权代理原文核验签字，非真人专家独立标注**）：

- **核验结果**：7 类关系各 `25/25` 原文核验通过（0 翻转、0 `PROPOSES`/`USES` 混淆），175 行表统计（`storage/logs/kg_v3_human_spot_check_precision.json`）7 类 95% Wilson 下界均为 **`0.8668`**（均 ≥ 0.85）；同步后的 370 行全表（`storage/logs/kg_v3_precision.json`）累计已签字 181 行（175 抽检 + 6 引用提示）、仅 Agent 预审 189 行、待确认 0 行。
- **边界备注**：P002 两行 HTML 表格单元格引文（p.6 `BLEU-1`、p.19 `FEVER-3-way`）、P007 两行（`Biography Generation` 任务式基准名、`Retrieval Frequency` Figure 3c 指标）及 P017 三行书目单篇题名尾含年份（已由 `global_registry` 规范化）均在 `human_note` 显式备注。
- **回写与幂等校验**：修复 `scripts/apply_review_decisions.py` 对同一论文重复书目题名（P008 `[271]`/`[272]`、P012 `[25]`/`[26]`）按 `quotes` 精确消歧后，回写 `data/graph/aliases/v2/P*.json` 首次 **`已应用 175 / 跳过 0 / 冲突 0`**，再次执行 **`已应用 0 / 跳过 175 / 冲突 0`**。冻结图谱目录未改动。

### 置信度与复核来源

| 来源 | 关系数 |
| --- | ---: |
| 结构化种子 | 508 |
| 正文及显式任务裁决 | 75 |
| 引用匹配 | 1,871 |
| 未裁决共现 | 0 |

高置信度 699 条，中置信度 1,755 条，低置信度 0 条。按关系复核状态划分，历史 K1 人工确认 71 条，Agent 核验 446 条，自动提取 1,937 条。本轮 6 条人工意见均未新增关系。

### 复现

```powershell
python -X utf8 scripts/extract_graph.py --all --chunks-version v3_s30_pages_p020
python -X utf8 scripts/build_review_sheet.py
python -X utf8 scripts/apply_review_decisions.py
python -X utf8 scripts/build_review_sheet.py --stats
python -X utf8 -m pytest -o addopts= -q --tb=short
```

工作表 `storage/logs/kg_v3_review.csv` 与统计文件 `storage/logs/kg_v3_precision.json` 留在本地。新工作区需先完成逐行预审再计算统计，脚本不会自动判定样本正确。重复生成保留证据一致的人工意见。

## 阶段 B

按与 V2 一致的方法、数据集和指标三类统计，跨至少两篇论文的规范实体由 **33 / 268** 增至 **38 / 247**。其中方法 20 / 128，数据集 11 / 51，指标 7 / 68。另有 1 / 29 个任务跨论文共享。按四类合计为 39 / 276。只统计不同论文，单篇中的多个子集不会提高共享数。

- 名称映射分为别名与变体。别名不额外制造版本，子集、规模和指定升级版保留 `variant`。逐篇实体保留原名，WebQSP 和 WebQuestionsSP 归到 WebQuestions 后显示 WebQSP。P001、P002 的正文均明确写出 open Natural Questions。
- Llama 3.1 归到 Llama 3，GPT-4 Turbo 归到 GPT-4，GPT-4o 保持独立。P011 与 P015 的训练时间均按分钟每轮报告。
- 在 71 对子串或编辑距离候选中，相似度只用于筛选。R15 对照人工确认的禁止归并名单，检查名称唯一性、成员类型和归属。结果见 `data/graph/v2/full/global_index.json`，候选见同目录 `global_candidates.json`。

### 被引论文题名去重补验

上述 33 → 38 只统计方法、数据集、指标。单独统计 Paper 类型时，包含 20 篇语料内论文。全局 Paper 从 1,426 个降到 1,374 个，至少两篇语料出现的 Paper 从 233 个增至 260 个。这里按成员所属论文去重，包含语料论文自身，不能直接当作被引次数。

- 对逗号后面的四位出版年份和同年文献字母后缀做清理，保留原书目、逐篇名称和别名。命中 52 组候选，其中 51 组归并。MS MARCO 的 Nguyen 会议版本与 Bajaj 署名的 2018 条目单独保留，作者和发表记录不同。
- P014 将 R3 中的 ranker-reader 颠倒为 reader-ranker。核对作者与 AAAI 2018 会议信息后登记了整题名别名，不对其他题名做词序变换。
- 1,872 个逐篇被引实体中有 123 个全局 ID 变化，其中 P018 第 19 条归到语料内 P002。全量 2,454 条关系及其证据与修复前一致。
- 本次补验针对抽取产物与隔离构建的 Curated v2。下文数据库和检索结果来自去重前的快照，未覆盖正在使用的 Curated 目录或 Neo4j 数据。

## 阶段 C 的导入与检索

### 数据库验收

本机 Neo4j 以 `curated_v2` 独立命名空间导入。逐篇图谱 2,441 个实体、2,454 条关系。投影层另有 276 个全局概念节点、368 条 INSTANCE_OF，数据库总计 2,717 个节点、2,822 条边。回读核对实体名称、投影归属、原始端点、版本和证据，冲突 0。v1 另行复验通过，仍为 81 个节点、71 条引用边。

### 36 道开发题的候选证据覆盖情况

这组题验证图谱能否将已知事实送入候选集。预期答案来自图谱，路由修正后在同一批题上复测，不能外推到独立题集或问答正确率。中文问题与英文正文的词面差异会削弱 BM25 基线，v1 也只有引用关系，无法提供这些题需要的其他关系。

固定 `v3_s30_pages_p020`，三组都使用 BM25 文本候选，按问题中明示的 P 编号限定范围，未提供编号的跨篇问题在全库检索。图谱组额外接入真实 Neo4j，以 RRF 合并排序。评估正式系统的增益还需要独立于图谱编写和标注的留出题，在相同的 BGE-M3 向量检索、BM25 和重排配置下比较有无图谱时的答案正确率。本轮没有做该评估。

| 设置 | Hit@5 | 前 5 条覆盖全部目标论文 | Hit@10 | 前 10 条覆盖全部目标论文 |
| --- | ---: | ---: | ---: | ---: |
| 不用图谱 | 17/36 | 11/36 | 18/36 | 15/36 |
| Curated v1 | 17/36 | 11/36 | 18/36 | 15/36 |
| Curated v2 | 35/36 | 32/36 | 36/36 | 36/36 |

命中要求至少一篇目标论文的候选内容覆盖题目要求的名称或关键词，图谱证据另须关系类型相符。跨篇题按主要概念和目标论文编号计算，角色题在检索时检查名称，文本候选未独立判定提出或使用。命中不代表回答正确。

初测 v2 的 Hit@10 为 35/36，KG18 误将引用质量指标路由为查书目。修正后使用同一批开发题复测，属于开发集结果。前 5 条仍漏掉 KG12 的 peS2o v3，KG24、KG25、KG26 只覆盖部分目标论文。建议在需要列全论文时使用更高的检索条数。

### 跨篇检索实例

| 问题 | 前 10 条结果覆盖的论文 | 结果应保留的信息 |
| --- | --- | --- |
| 哪些论文用了 NQ | P001、P002、P006、P009、P010 | P001、P002、P006 显示 open 设置 |
| 哪些论文用了 WebQSP | P011、P014、P015、P016 | WebQuestions 之下的 WebQSP 子集 |
| DPR 是 P002 提出的吗 | P002 | USES 表示使用了 DPR，P001 才有对应 PROPOSES |

### 本机启动与复验

本次启动的是项目已有的 `litqa-local` 实例。下次启动前先检查 7687 端口，若实例已运行则直接复验。若实例已停止，双击 `E:\Neo4j\litqa-local-start.bat`，保留控制台窗口直到使用结束。浏览器入口为 [localhost:7474](http://localhost:7474/)。数据保存在数据库中，重启后无需重新导入。

以下命令从项目根目录运行，只读取数据库。

```powershell
python -X utf8 scripts/build_curated_graph.py --version v2 --validate-only
python -X utf8 scripts/import_curated_graph.py --version v2 --verify-only
python -X utf8 scripts/import_curated_graph.py --version v1 --verify-only
python -X utf8 scripts/evaluate_kg_retrieval.py --relation-probe --top-k 5 --output-dir storage/logs/kg_v3_top5
python -X utf8 scripts/evaluate_kg_retrieval.py --relation-probe --top-k 10
```

去重前的阶段验收通过 818 项测试。被引论文去重补验通过 834 项测试，连续两次重建的 24 个文件哈希一致，隔离构建的 Curated v2 有 2,441 个实体、2,454 条关系和 0 个悬空端点。全量重建 20 篇，0 错误、0 警告。冻结的 shadow、Curated v1、P001 外部基线和 ACTIVE 文件哈希均未变化。

本轮授权截至真实库导入和检索。答案正确率尚未测量，未切换 ACTIVE，未执行上线后的 Gold 回归。默认运行配置仍保留原版本。

## 附录：补充原文复查

按 `kg_v3_review.csv` 的 spot_check 行分组，按 `row_id` 去除论文编号和连字符后的哈希串升序，每类取前 5 条，共 35 条。下列页码为表中引文所在页，另查上下文、表格及图注的情况已注明。以下仍为同一 Agent 回看原文，不计入人工审核数，也不把原记录的 100% 解释为独立准确率。

这些样本中未发现必须翻转的关系，但证据强度有差异。例如 STARK-MAG 和 ScholarQA-CS 的单句只描述一组数据集，必须结合具体表格才能确认名称。USES 也覆盖对照方法与架构复用，不能一律解释为系统集成。

| 关系 | 行键前缀 | PDF 页 | 核对记录 |
| --- | --- | --- | --- |
| PROPOSES | P012-005bc9 | 3 | 原句只说构建三个知识库，表 2 的 STARK-MAG 行和分项说明确认其身份。 |
| PROPOSES | P020-023384 | 8 | 原句只说新增四个数据集，另查表格和收集 100 道问题的说明确认 ScholarQA-CS。 |
| PROPOSES | P006-05f58e | 4 | 作者用每隔数百步异步重嵌入和重建索引解决 MIPS 索引过时问题。 |
| PROPOSES | P020-0a0e04 | 7 | 训练句只说微调 Llama 3.1 8B。结合模型发布表，OpenScholar-8B 对应这一产物。 |
| PROPOSES | P003-0f207b | 3 | 作者提出自适应基准测试来生成全局理解问题。 |
| APPLIED_TO | P003-019ce3 | 1 | 摘要用全面性与多样性比较 GraphRAG 和常规 RAG 对全局理解问题的回答。 |
| APPLIED_TO | P001-03c82d | 1 | 摘要说明 BM25 负责检索。结合 BM25+BERT 结果行，关系仅表示它作为检索组件参与问答。 |
| APPLIED_TO | P006-03d386 | 7 | 将表头与 REALM 行对齐后，38.5 对应零样本检索 Recall@5，38.2 对应 EM。 |
| APPLIED_TO | P010-0d41d8 | 19 | 完整训练设置下 ATLAS 在 MMLU 的总体准确率为 65.6%。 |
| APPLIED_TO | P007-1445e0 | 1,6 | 摘要列出推理和事实核验，实验段明确将 PubHealth 等归入封闭任务。 |
| USES | P009-009f44 | 3 | 检索段列出 BM25 和 DPR 两个备选检索器。 |
| USES | P015-23b926 | 4 | PullNet 沿用 GRAFT-Net 的分类网络结构，不能据此说直接部署了整套 GRAFT-Net。 |
| USES | P020-35094b | 10 | PaperQA2 是多论文任务的对照系统，并非 OpenScholar 的组件。 |
| USES | P004-3a6344 | 6 | 实现细节明确默认使用 GPT-3.5-turbo-1106，温度为 0。 |
| USES | P011-3c1b5b | 8 | 生成步骤指定 Llama2-7b，Graph Transformer 另作图编码器。 |
| USES_DATASET | P005-000d10 | 13 | 表 7 比较 MuSiQue 上的回答 F1、EM 和检索 F1。 |
| USES_DATASET | P015-02aec5 | 5 | 数据集段介绍电影领域问题，表 3 报告 MetaQA 的 Hits@1。 |
| USES_DATASET | P009-03bce1 | 4 | 数据介绍写明 SQuAD v1.1，另查训练段与 BM25 检索设置确认实际使用。 |
| USES_DATASET | P003-06b4e1 | 8 | 播客语料说明写明使用 Behind the Tech 节目转录文本。 |
| USES_DATASET | P020-08df60 | 5 | 作者明确从 peS2o v3 构建 4,500 万篇论文的数据存储。 |
| EVALUATES_WITH | P004-0549f0 | 8 | 表 6 定义 AR@2 和 AR@5，要求命中全部支持段落。 |
| EVALUATES_WITH | P012-077c20 | 7 | 正文定义首个相关项排名的倒数，结果表也列出了 MRR。 |
| EVALUATES_WITH | P018-115893 | 9 | 延迟对比报告了 3.4 至 11.6 秒的范围。 |
| EVALUATES_WITH | P007-1b8d7f | 2 | 原句仅说明可调节检索频率，另查图中子图 c 才能确认它和归一化准确率共同报告。 |
| EVALUATES_WITH | P019-22f414 | 5 | IHdev、IHtest 明确按准确率报告，官方测试集隐藏。 |
| CITES | P016-061cae | 4,9 | 转写知识图谱为句子处的 Tang 等（2023）对应书目 MVP。 |
| CITES | P008-0f8de4 | 10,77 | 随机游走核与 Weisfeiler–Leman 核段落引用 357 和 403，后者为 Graph kernels。 |
| CITES | P007-159e5f | 1,11 | 讨论生成文本与检索片段一致性的 Gao 等（2023）对应生成带引用文本的论文。 |
| CITES | P017-18fb8a | 27,35 | 主谓宾表示段落的 227 对应视觉关系检测论文。 |
| CITES | P017-1cf0dc | 2,29 | 文本摘要后的 46 对应基于问答的摘要评估论文，相邻的 39 才是问答。 |
| AUTHORED_BY | P005-03bbde | 1 | 署名段中 Yaliang Li 在 Yi Liu 与 Wei Hu 之间。 |
| AUTHORED_BY | P002-163616 | 1 | 作者行中 Aleksandra Piktus 在 Ethan Perez 与 Fabio Petroni 之间。 |
| AUTHORED_BY | P018-17673b | 1 | Hanwen Zha 在 Eting Yuan 与 Nan Tang 之间。 |
| AUTHORED_BY | P018-1a7e82 | 1 | Nicolas Scheffer 在 Lei Chen 与 Yue Liu 之间。 |
| AUTHORED_BY | P012-1e3e4b | 1 | James Zou 在 Karthik Subbian 与 Jure Leskovec 之间。 |
