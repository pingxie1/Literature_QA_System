# Chunking 与实体抽取 · 代码设计计划（FINAL · 可直接实施）

| 项 | 内容 |
| --- | --- |
| 文档版本 | **v2.1-final（基于 v2.0 修订，未实施）** |
| 编写日期 | 2026-12-13 |
| 适用工程 | `D:/毕设/Literature_QA_System` |
| 语料基线 | 19 篇已复核文献（P001–P019，`PASS_WITH_REVIEW`） |
| 文档性质 | 工程实施规格（面向实现者，可直接照写代码） |
| 取代关系 | **取代** `docs/DESIGN_CHUNKING_ENTITY_EXTRACTION_V2.md`（v2.0）及更早两稿，旧稿仅作追溯 |
| 覆盖范围 | Chunking 重构 + 证据定位 + 实体关系抽取 + 校验与产物 + 检索衔接 + 测试 + 实施 |
| 范围外 | 跨论文实体归一（`global_entity_id`）、语义 Embedding 选型、正式 Neo4j 部署、检索融合算法升级 |

---

## 0. 本版说明

### 0.1 权威层级（冲突时的裁决顺序）

| 层级 | 来源 | 效力 |
| --- | --- | --- |
| **L1** | 语料实测（`data/raw`、`data/extraction`、`P001_graph.json` 的真实内容） | 最高。任何设计不得与实测事实冲突 |
| **L2** | 规范《科研文献知识图谱实体与关系抽取任务.md》与人工基线 `P001_graph.json`（schema 1.1） | 契约层。实体/关系类型、ID、字段结构不得偏离 |
| **L3** | 本设计文档 | 实现细则。与 L1/L2 冲突处一律以 L1/L2 为准并回改文档 |
| **L4** | 现有代码 | 可改。但 `Chunk`/`Entity`/`Relation` 的既有字段名与枚举旧值不得删改 |

### 0.2 本版相对 v2.0 的修订清单

v2.0 的架构方向全部保留（标记驱动解析、父子块、HTML 表格解析、三通道抽取、证据子串校验、篇内 ID）。本版**只改会影响产物正确性的条款**，共 15 项。每项在原文章节内以 `FIX-n` 标出。

| 编号 | 修订项 | 级别 | 动因（实测） | 落点 |
| --- | --- | --- | --- | --- |
| **FIX-1** | **PROPOSES / USES 生成约定** | P0 | P001 基线 = 1 PROPOSES + 9 USES / 10 个 Method，每个 Method 恰一条边；v2.0 规则会给 118 个 `proposed` 全发 PROPOSES，对基线精度约 20% | §6.1 A3/A4、§6.5 R4、附录 F |
| **FIX-2** | **APPLIED_TO 不再由 `proposed[0]` 推断** | P0 | 19/19 篇均 `proposed>1` 且 `tasks>1`，规则 100% 触发；对 P001 基线 recall 仅 **0.40**（2/5） | §6.1 A5、§6.5 R12 |
| **FIX-3** | **证据字段白名单 + R1 双层校验** | P0 | 1043 条 evidence 中 91 条不可定位，其中 **79 条**来自 `venue`/`doi`/`year`/`arxiv_id`/`arxiv_version` 的校对注记（如「文本中 'doi' 出现次数为 0」）；内容类证据可定位率 **98.8%** | §6.1 A0、§6.5 R1/R11 |
| **FIX-4** | **父块真正接入检索，且不覆盖 `content`** | P0 | v2.0 `use_parent_context: false` + M6「可选」+ 用父块替换 `content`，等于白做且毁定位精度 | §5.10、§8、§10 M4 |
| **FIX-5** | **父块分组加 `section_instance_id`** | P0 | 正文与附录都存在 `Experiments` 等同名节；仅按 `section_path` 分组会跨实例合并 | §5.1、§5.3、§5.5 |
| **FIX-6** | **新增「去重叠可重建原文」测试 + `overlap_prefix_chars`** | P0 | 现有测试只验「末字符是句号」，证明不了不丢字、不重拼 | §5.5、§9.1 |
| **FIX-7** | **P001 改为 Shadow Mode** | P0 | v2.0「跳过三通道直通」与 M3「算 CITES IoU」直接冲突 | §6.4、§10 M3 |
| **FIX-8** | **版本化输出目录，回滚不删产物** | P1 | v2.0 回滚方式为删除 `data/chunks/`、`data/graph/` | §3.4、§12 |
| **FIX-9** | **`chunk_id` 格式澄清 + 新旧映射** | P1 | v2.0 §5.9 称 `{paper_id}:c{seq}` 是「保持现格式」，实际现格式是篇内 `c0001`，属格式变更 | §4.4、§5.9 |
| **FIX-10** | **R5 / R10 缺失分类策略统一** | P1 | v2.0 R5 置 null、R10 置 `Other` 或拒绝，互相矛盾且可静默修正 | §6.5 |
| **FIX-11** | **表格：单元格来源映射 + 题注进索引文本** | P1 | 表格证据无法用连续子串在 raw md 定位（12 条内容证据失败全为表格行）；题注不进索引会丢表格主题 | §5.2、§5.7 |
| **FIX-12** | **抽样 Precision/Recall + Wilson 区间** | P1 | 单一「证据错误率 ≤5%」证不了实体/关系质量 | §9.3 |
| **FIX-13** | **LLM 缓存键含 prompt/版本哈希 + `PARTIAL` 状态** | P1 | 无 key 时静默跳过会被误读为抽取成功 | §6.3、§6.7 |
| **FIX-14** | **句子切分补括号平衡扫描 + 切分重建测试** | P1 | 现有正则无括号深度意识 | §5.4、§9.1 |
| **FIX-15** | **表格验收改为 164/164 捕获** | P1 | 「≥95%」允许静默丢 8 张表，而表格是实验数据主载体 | §5.11 |

### 0.3 硬约束

违反任一条即判实现不合格。

| 编号 | 约束 | 理由 |
| --- | --- | --- |
| **C1** | 不新增第三方依赖。基础路径**只依赖标准库** `html.parser`；`lxml` 作为**可选加速**（已装 5.3.0），可用则优先，不可用自动回退，两条路径输出必须结构一致 | 环境网络受限，`pip` 装不上包；`requirements.txt` 现未声明 lxml，不得把 lxml 变成硬依赖 |
| **C2** | 不修改复核源数据（`data/raw/*_clean.md`、`data/extraction/*.json`、`data/metadata/reviews/*`） | 只读产物 |
| **C3** | `Chunk`/`Entity`/`Relation` 既有字段与枚举旧值不得删改；新增只能加字段（带默认值）或扩枚举值 | 下游 5 个脚本 + 31 项测试依赖 |
| **C4** | 门禁保持 `FORMAL_REVIEW_STATUSES = (PASS, PASS_WITH_REVIEW)`，不新增绕过路径 | 已定裁定 |
| **C5** | 现有 31 项 `pytest` 全绿（预期修订的用例须逐条注明理由） | 回归保护 |
| **C6** | **单篇抽取阶段禁止跨论文实体合并**，实体 ID 必须为 `Pxxx_*` 篇内格式 | 规范七、十四 |
| **C7** | **无法确认信息一律进 `review_items`，不得强行结论**；证据不足的实体/关系宁可丢弃 | 规范十、十一 |
| **C8** | **页码无法确认必须为 `null`**，不得用推断值填充 | 规范十二.4 |
| **C9** | 每条证据经规范化后必须是其**所属表示形式**（原文 Markdown / 表格网格）的连续子串；**不得拼接不同位置原文**成一条证据 | 规范十二.4 + FIX-3 |
| **C10** | 不以数量为抽取目标；不得为提高实体/关系数降低证据标准 | 规范十一.1 |
| **C11** | **证据只能取自白名单字段**（§6.1 A0）。书目字段不得作为证据来源 | FIX-3 |
| **C12** | **关系必须在证据内同时覆盖两端实体**；仅「同篇共现」不得建边 | FIX-2、规范六.3 |

运行环境：默认 `python` 无依赖，验证统一用 `E:/anaconda/python.exe`（pydantic 2.10.3、lxml 5.3.0）。

### 0.4 本版明确不采纳的（避免后续反复讨论）

| 提案 | 裁决 | 依据 |
| --- | --- | --- |
| 表格多级表头父子列层级关系 | **暂缓（P2）** | 164 张表，问答对列层级的需求低；网格 + span 保留已够回溯 |
| 句子切分重写为语义状态机 | **不采纳** | 现有「正则 + 缩写表 + 括号平衡 + LaTeX 保护」可达标；语义切块需 embedding，环境不可用 |
| 全库字符级 `source_start/source_end` 偏移 | **部分采纳** | 仅对 `paragraph` 类块记录 `quote_anchor`；表格走单元格坐标（FIX-11），因表格证据在 raw md 中不存在 |
| CITES 嵌套括号专项改造 | **降级为规则内改动** | 全库 565 条括号引用中仅 **6 处**嵌套（1%），实现为括号平衡扫描一行式处理，不设里程碑 |
| DOI / arXiv ID 优先匹配 | **不采纳** | 19 篇中 18 篇的 DOI 证据即「无 DOI」；该顺序实际空转，直接走「首作者+年份+后缀 → 标题」 |
| 20–30 题检索评估集 + Recall@K/MRR/nDCG | **移出本计划** | 依赖真实语义 Embedding，当前为哈希向量；列为 M6 之后独立交付物 |
| 图片 OCR / 多模态理解 | **暂缓（P2）** | 范围外 |
| 跨论文实体自动归一 | **暂缓（P2）** | 规范要求单篇阶段禁止；留 `attributes.global_id` 字段位 |

---

## 1. 实测基线与差距分析

### 1.1 代码资产现状

| 模块 | 文件 | 现状 |
| --- | --- | --- |
| 分块 | `src/chunking/parser.py` | 按行解析：`#{1,6}` 标题、`<!-- page: N -->`、`$$` 公式对、`\|` 开头的 **Markdown** 表、`Figure/Fig/表/图` 图注、`References` 区。**不识别 HTML `<table>`，不识别 `Table N:` 题注** |
| 分块 | `src/chunking/splitter.py` | 段落按 `chunk_size=500` / `chunk_overlap=100` **字符**滑窗（`_windows`，L8–L22）；特殊块整块保留 |
| 分块 | `src/chunking/builder.py` | 组装 + 门禁（L29–32） |
| 结构 | `src/schemas/chunk.py` | `BlockType` 七值（L10–17）；`Chunk` 6 字段 + `metadata`（L23–30） |
| 结构 | `src/schemas/entity.py` | `Entity` 4 字段（无 `description`/`attributes`/`evidence`）；六类型 |
| 结构 | `src/schemas/relation.py` | `Relation.evidence: str` **必填字符串**（L31）；七类型；`METHOD_ROLE_TYPES`（L23） |
| 图谱 | `src/knowledge_graph/*` | `normalize_entity`、`validate_relation`、`build_graph`（幂等，L40 证据不同则拒）、`Neo4jClient`（`mock:` 内存模式，L33） |
| 检索 | `src/retrieval/*` | 字面实体匹配、`neighbors()` ≤2 跳、BM25（纯 Python）、哈希向量 |
| 索引 | `scripts/build_vector_index.py` | 对全部 Chunk 无过滤入索引 |
| 生成 | `src/generation/llm_client.py` | `BaseLLM` + `OpenAICompatibleLLM`（GLM-4.7-Flash）+ `MockLLM` |
| 管道 | `src/pipeline/qa_pipeline.py` | 三模式 + RRF；`_bootstrap_graph`（L111–134）只建 Paper 实体、`relations=[]` |

### 1.2 语料资产现状

| 资产 | 位置 | 状态 |
| --- | --- | --- |
| 文献正文 | `data/raw/P001–P019_clean.md` | 19 篇，带 HTML 注释结构标记 |
| 结构化抽取 JSON | `data/extraction/P001–P019_*.json` | 19 篇全有，`schema_version=1.1.0`，14 字段，字段级 `evidence` |
| 人工图谱基线 | `语料库准备_V2/知识图谱/P001_graph.json` | **仅 P001**（79 实体 / 81 关系 / 6 review_items） |
| 抽取规范 | `语料库准备_V2/知识图谱/科研文献知识图谱实体与关系抽取任务.md` | 权威契约（14 章，33KB） |

**结构标记实测覆盖**（`grep -l` 计数，19 篇）

| 标记 | 覆盖篇数 | 设计用途 |
| --- | --- | --- |
| `BODY_START/END` | **19/19** | 正文区边界 |
| `REFERENCES_START/END` | **19/19** | 参考文献区边界 |
| `TABLE_START/END` | **19/19** | 表格区边界（共 164 个 `<table>`） |
| `APPENDIX_START/END` | **12/19** | 附录区边界 |
| `APPENDIX_SECTION` | **11/19** | 附录分节 + 「建议: yes/no」+ 理由 |
| `<!-- page: N -->` | **0/19** | **页码标记完全不存在** |

`APPENDIX_SECTION` 原样示例（P001）：

```html
<!-- APPENDIX_SECTION: A Distant Supervision | 建议: yes | 理由: 补充实验（远程监督正例），建议进入检索语料 -->
```

### 1.3 量化特征（实测）

| 特征 | 实测值 | 对设计的含义 |
| --- | --- | --- |
| 全文字符 | **1,816,809**（19 篇 md 文件字符和）；正文内容字符和 **1,800,872** | 父块估算用内容字符和 |
| 单篇字符 | 26,494（P009）– 363,671（P008） | 综述需独立策略 |
| section 总数 | 686 | 平均 36/篇 |
| 最长单 section | **124,845 字符**（P008，93 个标题） | **不能用 section 聚合当父块** |
| HTML `<table>` | **164 个，19 篇全有** | 现解析器产出 0 个 table 块 |
| `rowspan` / `colspan` | **140 处 / 171 处** | 必须实现网格展开 |
| 题注行（行首） | Table **160** 条 / Figure **82** 条 | 表格题注需新增识别 |
| 参考文献条目 | **1,817 条**（P009 34 – P008 573） | 决定 CITES 通道规模 |
| 现 chunk 总数 | 7902 | 基线 |
| 块类型构成 | paragraph 5200 / reference 1844 / heading 667 / formula 103 / figure_caption 88 / **table 0** | 噪声占比 31.8% |
| chunk 长度 | 均值 249.6 / 中位 214 / p90 500 / max 1558 | 窗口利用率低 |
| `page` 为 None | **100%** | 因页标记 0 个，非解析缺陷 |

### 1.4 人工基线（P001，校准参照）

| 项 | 值 |
| --- | --- |
| 实体 | 79：Paper 49 / Author 8 / Method 10 / Task 2 / Dataset 6 / Metric 4 |
| 关系 | 81：CITES 48 / USES 9 / AUTHORED_BY 8 / USES_DATASET 6 / APPLIED_TO 5 / EVALUATES_WITH 4 / **PROPOSES 1** |
| review_items | 6（含 BM25+DPR 线性融合的 `source_conflict` 判例） |
| 证据 | 全部为原文连续子串，`page` 全部 `null` |

**两个必须记住的读数（FIX-1、FIX-2 的直接依据）**

| 读数 | 数值 | 含义 |
| --- | --- | --- |
| Method 实体 10 个，`PROPOSES` 仅 1 条，`USES` 9 条 | 1 + 9 = 10 | **每个 Method 恰对应一条边**：只有标题级贡献是 `PROPOSES`，其余全走 `USES` |
| `APPLIED_TO` 5 条，源实体为 `M001`(×2)、`M004`、`M005`、`M008` | 4 个不同 Method → 2 个 Task | 是**多对多的证据驱动**关系，不是「主方法 × 全部任务」 |

`APPLIED_TO` 基线逐条（实测端点）：

| relation_id | source | target | 证据所在章节 |
| --- | --- | --- | --- |
| `P001_R019` | `P001_M001` | `P001_T001` | 正文（DPR 目标陈述） |
| `P001_R020` | `P001_M001` | `P001_T002` | 正文（五个数据集 SOTA 陈述） |
| `P001_R021` | `P001_M004` | `P001_T002` | `6.1 End-to-end QA System` |
| `P001_R022` | `P001_M005` | `P001_T001` | `5 Experiments: Passage Retrieval` |
| `P001_R023` | `P001_M008` | `P001_T001` | `5 Experiments: Passage Retrieval` |

若按 v2.0「`proposed[0]` → 每个 task 一条」，只能得到 `M001→T001`、`M001→T002` 两条，**recall = 0.40**，且丢失 `M004`/`M005`/`M008` 三条真实边。

### 1.5 新增实测：证据可定位性审计（FIX-3 依据）

对 19 篇 `data/extraction/*.json` 中全部 `evidence.quote` 做机械校验（规范化后是否为 `data/raw/*_clean.md` 的连续子串）：

| 项 | 数量 | 占比 |
| --- | --- | --- |
| evidence 总数 | **1043** | 100% |
| 可在原文定位 | **952** | 91.3% |
| 其中需空白归一化 | 1 | — |
| **不可定位** | **91** | 8.7% |

**91 条失败的来源字段分布（决定性）**

| 所属字段 | 条数 | 失败样例 |
| --- | --- | --- |
| `paper.venue` | 19 | `Proceedings of the 2020 Conference on Empirical Methods…`（会议名不在本文正文） |
| `paper.arxiv_id` | 19 | `如 'REALM … ArXiv, abs/2002.08909' 属引文条目` |
| `paper.doi` | 18 | `文本中 'doi' 出现次数为 0` |
| `paper.year` | 17 | `文档内无出版年份；年份取自文件名中的 2021` |
| `paper.arxiv_version` | 6 | `v4（位于 arXiv:2005.11401v4 …）` |
| `paper.datasets[]` | 5 | `Natural Questions  79,168  58,880`（表格行） |
| `paper.results_summary[]` | 4 | `Single DPR 78.4 79.4 73.2 79.8`（表格行） |
| `paper.metrics[]` / `innovations[]` / `limitations[]` | 3 | 含 LaTeX 或跨行拼接 |

三条结论，直接决定设计：
1. **79/91（87%）失败来自书目字段**——那里放的是抽取流程的**校对自述**，根本不是原文引文。A 通道若无白名单，会把「本文自身 DOI 未出现」写成图谱证据。
2. **内容类证据 964 条中仅 12 条不可定位（98.8% 可定位）**，且全部是表格行。这说明「表格证据无法用连续子串定位」是真问题，但规模是 12 条，不是主线。
3. 因此 FIX-3 必须做**字段白名单 + 注记过滤 + R1 双层校验**三件事，而不是给全库加字符偏移。

### 1.6 差距清单

| 编号 | 问题 | 证据与影响（实测） | 级别 |
| --- | --- | --- | --- |
| **G1** | **HTML 表格完全未解析**（`parser.py:120` 仅判 `startswith("\|")`） | 164 个 `<table>`，产出 table 块 **0** 个 | **P0** |
| **G2** | 字符滑窗破坏单词与公式 | `splitter.py:8–22` `text[start:end]` 直接按字符截断 | **P0** |
| **G3** | `Table N:` 题注未识别（`parser.py:13` 的 `_CAPTION` 不含 `Table`） | Table 题注 160 条全落为 paragraph，表格失去可检索线索 | **P0** |
| **G4** | 无实体/关系产物 | `qa_pipeline.py:111–134` 只建 Paper、`relations=[]`，`hybrid_kg` 退化为 `hybrid` | **P0** |
| **G5** | 内部 schema 与交换格式不对齐 | `relation.py:31` `evidence: str` vs 基线 `evidence: [...]`，人工产物无法直接导入 | **P0** |
| **G6** | heading 独立入索引（667） | `build_vector_index.py` 无过滤；标题命中几乎全论文 | P1 |
| **G7** | reference 全量入索引（1844） | 同上无过滤；占索引 23.3%，稀释检索 | P1 |
| **G8** | 无章节路径 | `Chunk.section` 只有最近一级，无法区分同名节 | P1 |
| **G9** | 无父块上下文 | `Chunk` 无父块关联，子块缺上位语境 | P1 |
| **G10** | 附录未按标记区分 | `APPENDIX_SECTION` 的「建议: yes/no」未利用，11 篇附录混切 | P2 |
| **G11** | 公式块超长未切（max 1558） | `splitter.py:45–46` 仅 paragraph 走窗口，超模型预算 | P2 |
| **G12** | `chunk_id` 语义脆弱 | `splitter.py:51` 篇内序号，规则一改全篇位移 | P2 |
| **G13** | **证据无 Chunk 归属** | `Evidence` 无 `chunk_ids`/`block_id`，图谱证据无法回查原文与检索块 | **P0** |
| **G14** | **书目字段被当证据来源** | 91 条定位失败中 79 条来自 `venue`/`doi`/`year`/`arxiv_id`，图谱结论不可信 | **P0** |
| **G15** | 文本重复致 UID 碰撞 | `chunk_uid` 仅用 `(paper_id, section_path, content)`，同节重复文本（如重复表头）UID 相撞 | P1 |

---

## 2. 设计原则

| 编号 | 原则 | 落地要求 |
| --- | --- | --- |
| P1 | 门禁不变 | 复用 `formal_processing_allowed()`；`--skip-llm`、`--paper` 均不绕过 |
| P2 | 证据可追溯第一 | 每条 evidence 经规范化后必须在其**表示形式**内是连续子串，程序校验，不信自述 |
| P3 | 契约对齐 | 实体/关系类型、ID、`method_category`、`role`、`review_items` 严格对齐规范 1.1 |
| P4 | 确定性优先 | 能用规则产出的绝不调模型；LLM 只补覆盖 |
| P5 | 离线可测 | LLM 路径提供确定性替身，`pytest` 全程离线 |
| P6 | 幂等可重跑 | 内容哈希做锚点；重跑不产生重复实体/关系/块 |
| P7 | 复用现有抽象 | `BaseLLM`、pydantic v2、`build_graph`/`Neo4jClient` 不另起炉灶 |
| P8 | 单篇独立 | 抽取阶段只产 per-paper 实体；跨论文归一是后继独立阶段 |
| P9 | 不确定即标记 | 进 `review_items`，不强行结论，不静默丢弃 |
| P10 | 结构标记优先于文本推断 | 有 `<!-- ... -->` 标记时按标记划界，缺失才退回正则 |
| **P11** | **证据耦合才建边** | 关系两端实体名必须在同一证据片段内共现；「同篇出现」不构成关系依据 |
| **P12** | **切分可逆** | 子块 + 重叠信息必须能无损重建原文；不可逆即判失败 |

---

## 3. 总体架构

### 3.1 数据流

```
data/metadata/papers/*.json ─┐
data/raw/*_clean.md ─────────┤
data/extraction/*.json ──────┘
        │
        ▼
【阶段 A】Parser v3：标记划区 + 章节栈 + HTML 表收集 + 题注 + 块级原文锚点
        │  blocks[]：paragraph / table / table_caption / figure_caption
        │            / formula / reference_entry，带 zone / section_path
        │            / section_instance_id
        ▼
【阶段 B】切块
   B1 句子切分（边界安全 + 括号平衡）
   B2 子块打包（检索单元，进索引，记录 overlap_prefix_chars）
   B3 父块打包（上下文单元，按 section_instance_id 分组）
        │
        ├──→ data/chunks/v3/children.jsonl
        ├──→ data/chunks/v3/parents.jsonl
        └──→ data/chunks/v3/references.jsonl
        │
        ▼
【阶段 C】实体抽取（三通道 + 合并 + 校验）
   C-A 种子通道：extraction JSON → 实体/关系（白名单证据，零模型）
   C-B LLM 通道：章节批 → 候选（GLM-4.7-Flash）+ APPLIED_TO
   C-C CITES 通道：正文引用 × 参考条目（零模型）
        │
        ▼ Merger（种子优先）→ Validators R1–R12 → review_items
        │
        ├──→ data/graph/v2/P001_graph.json … P019_graph.json（schema 1.1）
        ├──→ data/graph/v2/entities.jsonl / relations.jsonl
        ├──→ data/graph/v2/_shadow/P001_auto.json（Shadow Mode 自动产物）
        └──→ data/graph/v2/_reports/*
        │
        ▼
build_knowledge_graph.py → Neo4jClient(mock://) → GraphBuildReport
        │
        ▼
【阶段 D】检索衔接：子块命中 → 父块上下文附随（不覆盖 content）
```

### 3.2 三通道职责（FIX-1、FIX-2 已改）

| 通道 | 输入 | 产出 | 模型 | 预期贡献 |
| --- | --- | --- | --- | --- |
| **A 种子** | `data/extraction/*.json` + `papers/*.json` | Paper/Author/Method/Task/Dataset/Metric + `AUTHORED_BY` / `PROPOSES`(仅 `proposed[0]`) / `USES` / `USES_DATASET` / `EVALUATES_WITH` | 无 | 19 篇骨架 |
| **C CITES** | `reference_entry` 块 + 正文引用扫描 | 被引 Paper 实体 + `CITES`（双证据） | 无 | 每篇数十条（P001 基线 48 条） |
| **B LLM** | 章节批文本 | 补 `method_category`、`aliases`、Task 短名、**`APPLIED_TO`**、种子遗漏的 Method | GLM-4.7-Flash | 向 P001 基线（79/81）靠拢 |

**通道产出归属（不得越界）**

| 关系 | 唯一来源通道 | 说明 |
| --- | --- | --- |
| `AUTHORED_BY` / `USES_DATASET` / `EVALUATES_WITH` | A | extraction JSON 有明确字段 |
| `PROPOSES` | A（`proposed[0]`）+ B（可补，但受 R4 审查） | FIX-1 |
| `USES` | A（`proposed[1:]` + `used_not_proposed`）+ B | FIX-1 |
| `APPLIED_TO` | **B（唯一）**；A 只在满足 R12 证据耦合时产出 | FIX-2 |
| `CITES` | C（唯一） | 规范六.6 |

### 3.3 模块增量

| 动作 | 文件 | 说明 |
| --- | --- | --- |
| 重构 | `src/chunking/parser.py` | 标记驱动 + 章节栈 + `section_instance_id` + HTML 表收集 + `Table N:` 题注 + 块级 `source_anchor` |
| 新增 | `src/chunking/table_parser.py` | HTML → 网格 → Markdown；`rowspan/colspan` 展开；**保留单元格来源坐标** |
| 重构 | `src/chunking/splitter.py` | 保留 `_windows` 作兜底；新增句子切分（含括号平衡）与父子打包 |
| 新增 | `src/chunking/packer.py` | 子块/父块打包 + `overlap_prefix_chars` |
| 新增 | `src/chunking/indexing.py` | `render_index_text`、`filter_indexable` |
| 微调 | `src/chunking/builder.py` | 注入 `paper_title`；签名不变 |
| 扩展 | `src/schemas/chunk.py` | `BlockType` 增 `TABLE_CAPTION`/`REFERENCE_ENTRY`（扩而不删） |
| 扩展 | `src/schemas/entity.py`、`relation.py` | 加 `description`/`attributes`/`evidence`/`role`/`confidence`（旧字段保留） |
| 新增 | `src/schemas/evidence.py` | `Evidence` 模型（含 `block_id`/`chunk_ids`/`quote_anchor`/`representation`） |
| 新增 | `src/schemas/graph_exchange.py` | 交换格式模型 + `to_internal()`/`from_internal()` |
| 新增 | `src/extraction/`（整包） | 见 §6 |
| 扩展 | `src/text_utils.py` | `normalize_for_match()` 统一口径 |
| 扩展 | `src/retrieval/` | `expand_to_parents` → `Matched` 结构（FIX-4） |
| 扩展 | `src/paths.py` | `CHUNKS_VERSION`/`GRAPH_VERSION` + `active_dir()`（FIX-8） |
| 新增 | `scripts/extract_graph.py` | 抽取入口 |
| 改 | `scripts/build_chunks.py`、`build_vector_index.py`、`build_knowledge_graph.py` | 版本化目录 / 索引过滤 / 数据源切换 |

### 3.4 产物落位（FIX-8：版本化，回滚不删产物）

```
data/chunks/
├── v1/                     # 现 7902 块快照（迁移时生成一次，之后只读）
│   └── chunks.json
├── v3/
│   ├── children.jsonl
│   ├── parents.jsonl
│   ├── references.jsonl
│   └── build_report.json
└── ACTIVE                  # 纯文本，内容为 "v3"

data/graph/
├── v2/
│   ├── P001_graph.json … P019_graph.json
│   ├── entities.jsonl / relations.jsonl
│   ├── _shadow/            # FIX-7：P001 自动通道对照产物
│   ├── _run_state/
│   └── _reports/
└── ACTIVE

data/indexes/
├── v1/  v3/
└── ACTIVE
```

| 产物 | 路径 | 幂等策略 |
| --- | --- | --- |
| 子块 | `data/chunks/{ver}/children.jsonl` | 按 `paper_id` 分组覆盖 |
| 父块 | `data/chunks/{ver}/parents.jsonl` | 同上 |
| 引用条目 | `data/chunks/{ver}/references.jsonl` | 同上 |
| 单篇图谱 | `data/graph/{ver}/Pxxx_graph.json` | 每篇独立覆写 |
| 实体/关系平铺 | `data/graph/{ver}/entities.jsonl`、`relations.jsonl` | 按 `entity_id`/`relation_id` 去重 |
| Shim 包 | `data/graph/{ver}/_shadow/Pxxx_auto.json` | 全量覆写 |
| 校验报告 | `data/graph/{ver}/_reports/…` | 全量重写 |
| 断点状态 | `data/graph/{ver}/_run_state/Pxxx.progress.json` | 只增不删 |
| LLM 缓存 | `data/extraction/llm_cache/{model}/{paper_id}/{key}.json` | 只增不删 |

**切换规则**：新版本先生成到新目录 → 校验通过 → 改写 `ACTIVE` 文件 → 下游脚本读 `active_dir()`。**回滚 = 把 `ACTIVE` 改回上一版**，不需要重新生成，也不需要删除任何产物。

```python
# src/paths.py 新增
def active_dir(kind: str) -> Path:
    """kind ∈ {chunks, graph, indexes}；读 ACTIVE 文件，缺失则回退 v1。"""
```

---

## 4. 契约与数据模型

### 4.1 交换格式即唯一契约

`data/graph/{ver}/Pxxx_graph.json` 必须与 `P001_graph.json` 结构完全一致（规范第九章）：

```json
{
  "schema_version": "1.1",
  "paper_id": "P001",
  "paper_title": "…",
  "source_file": {"markdown": "P001_clean.md", "structured_json": "P001_DPR.json"},
  "extraction_version": "2.1",
  "entities": [],
  "relations": [],
  "review_items": [],
  "extraction_summary": {
    "status": "COMPLETE",
    "entity_count": 0, "relation_count": 0, "review_item_count": 0,
    "entity_type_counts": {}, "relation_type_counts": {},
    "evidence_located": 0, "evidence_rejected": 0
  }
}
```

`extraction_summary.status` 取值（FIX-13）：

| 值 | 含义 | 触发条件 |
| --- | --- | --- |
| `COMPLETE` | A/C/B 三通道均成功执行 | 有 API key 且批失败率 ≤2% |
| `PARTIAL` | A/C 成功，B 跳过或部分失败 | 无 API key，或批失败率 >2% |
| `FAILED` | A 或 C 失败 | 解析/门禁异常 |

**关系端点类型矩阵（R2 校验依据，不得协商）**

| 关系 | 起点类型 | 终点类型 |
| --- | --- | --- |
| `AUTHORED_BY` | Paper | Author |
| `PROPOSES` | Paper | Method |
| `USES` | Paper | Method |
| **`APPLIED_TO`** | **Method** | **Task** |
| `USES_DATASET` | Paper | Dataset |
| `EVALUATES_WITH` | Paper | Metric |
| `CITES` | Paper | Paper |

**枚举白名单**

| 属性 | 允许值 |
| --- | --- |
| `entity_type` | Paper / Author / Method / Task / Dataset / Metric |
| `method_category` | Retrieval_Model / Retrieval_Algorithm / Language_Model / Training_Strategy / Loss_Function / Data_Preprocessing / Index_Tool / Fusion_Method / System_Architecture / **Other** |
| `metric_category` | Retrieval_Quality / Answer_Quality / Efficiency / Other |
| `relation_type` | 上表七种 |
| `USES.role` | baseline_retrieval / backbone_model / indexing_tool / negative_sampling / data_preprocessing / experimental_baseline / ablation_component / fusion_component / other |
| `PROPOSES.role` | proposed_contribution |
| `confidence` | high / medium / low |
| `review_items.issue_type` | source_conflict / uncertain_entity / uncertain_relation / proposes_or_uses / dataset_verification / metric_verification / citation_matching / evidence_insufficient / schema_issue / parsing_issue / coverage_issue / other |

### 4.2 ID 规则（严格按规范第七章）

| 类型 | 格式 | 示例 |
| --- | --- | --- |
| 当前论文 | `Pxxx_PAPER` | `P001_PAPER` |
| 作者 | `Pxxx_A001` | `P001_A001` |
| 方法 | `Pxxx_M001` | `P001_M001` |
| 任务 | `Pxxx_T001` | `P001_T001` |
| 数据集 | `Pxxx_D001` | `P001_D001` |
| 指标 | `Pxxx_MET001` | `P001_MET001` |
| 被引论文 | `Pxxx_CITED001` | `P001_CITED001` |
| 关系 | `Pxxx_R001` | `P001_R001` |
| 核查项 | `Pxxx_REV001` | `P001_REV001` |

硬规则：
- 编号**篇内唯一**，三类前缀互不混用（`M` vs `MET` 必须区分）。
- **不得因名称相似使用相同 ID**；**单篇阶段不得跨论文合并**（P001、P002 的 BM25 是两个实体）。
- `global_entity_id` **不在本阶段生成**。
- 编号分配须**确定性**：按「通道 A → C → B」顺序、通道内按源数据出现顺序递增。

**ID 登记表（新增，解决重跑重编号）**

每篇生成 `data/graph/{ver}/_run_state/Pxxx_ids.json`：

```json
{"paper_id": "P001",
 "entities": {"Method|Dense Passage Retrieval": "P001_M001"},
 "relations": {"PROPOSES|P001_PAPER|P001_M001": "P001_R009"},
 "next": {"A": 9, "M": 9, "T": 3, "D": 7, "MET": 5, "CITED": 49, "R": 82, "REV": 7}}
```

规则：**先查表，命中则复用；未命中才取新号并写回表**。表存在时不得重排既有编号。

### 4.3 内部 schema 扩展与双向映射

```python
# src/schemas/evidence.py（新增，FIX-3/FIX-11 核心）
class Evidence(BaseModel):
    evidence_text: str
    section: str | None = None
    page: int | None = None                       # C8：无法确认必须 null
    source_location: str | None = None

    # 新增：定位体系
    source_field: str | None = None               # extraction 中的来源字段路径，如 "paper.method.proposed[0]"
    representation: str = "raw_md"                # raw_md | table_markdown | table_html
    block_id: str | None = None                   # 所属结构块，如 "P001:B0007"
    chunk_ids: list[str] = Field(default_factory=list)   # 覆盖该证据的子块（可多个）
    parent_id: str | None = None                  # 所属父块
    quote_anchor: dict | None = None              # {"start": int, "end": int, "unit": "block_char"}
    table_cell: dict | None = None                # {"table_idx": int, "row": int, "col": int,
                                                  #  "rowspan": int, "colspan": int}

# src/schemas/entity.py（扩展）
class Entity(BaseModel):
    entity_id: str
    entity_type: EntityType
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    description: str | None = None
    attributes: dict = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)

# src/schemas/relation.py（扩展）
class Relation(BaseModel):
    relation_id: str
    source_id: str
    target_id: str
    relation_type: RelationType
    evidence: str                                  # 保留必填字符串（旧逻辑依赖）
    paper_id: str
    section: str | None = None
    page: int | None = None
    metadata: dict = Field(default_factory=dict)
    role: str | None = None
    confidence: str | None = None
    evidence_detail: list[Evidence] = Field(default_factory=list)
```

**Evidence 定位语义（必须实现，FIX-3）**

| 字段 | 何时填 | 用途 |
| --- | --- | --- |
| `source_field` | A 通道必填 | 审计「证据来自哪条抽取字段」；白名单校验依据 |
| `block_id` | 全部 | 证据 → 结构块；表格证据唯一可靠的锚 |
| `chunk_ids` | 全部（可多个） | 证据 → 检索块；跨块证据记所有覆盖块 |
| `parent_id` | 全部 | 证据 → 上下文单元 |
| `quote_anchor` | 仅 `representation=="raw_md"` | 块内字符区间，便于人工定位；**不跨块计算** |
| `table_cell` | 仅表格证据 | 表格证据在 raw md 中不存在，只能靠单元格坐标回溯 |

**为什么不做全库字符偏移**：实测 12 条表格证据在 `data/raw` 中根本没有对应文本（表格是单行 HTML），任何「原文起始/结束字符位置」都是无意义值。表格走 `table_cell`，文本走 `quote_anchor`，两者不可混用。

**兼容性检查**（已核对代码）：
- `Neo4jClient.get_entity()`（L123–133）用 `Entity.model_validate(row)`，row 无新字段 → 默认值兜底。
- `get_relation()`（L135–146）同理，`evidence` 仍是字符串。
- `_mock_merge_entity`（L202–211）构造 `Entity` 未传新字段 → 默认值兜底。
- `relation_processor.validate_relation()` 依赖 `evidence: str` 与 `metadata.role` → 保持可用。

### 4.4 Chunk 模型（FIX-9 澄清格式）

不改字段，靠 `metadata` 承载。**`chunk_id` 格式变更必须显式声明**：

| 版本 | `chunk_id` 实际格式 | 说明 |
| --- | --- | --- |
| v1（现状） | `c0001`（篇内序号，无 paper 前缀） | `splitter.py:51`；P001–P019 首块均为 `c0001` |
| v3（本设计） | `{paper_id}:c{seq:04d}` / `:p` / `:r` | **这是格式变更，不是「保持现格式」** |

兼容处理：
- `Chunk.metadata.legacy_chunk_id` 保存 v1 格式（若从 v1 迁移）。
- 生成 `data/chunks/id_map_v1_to_v3.json`：`{"P001: {"c0001": "P001:c0001", …}}`，供历史产物回查。
- 下游一律用 v3 格式；发现旧格式时按 `id_map` 转换并告警一次。

| 语义 | `chunk_id` | 进索引 | `metadata` 键 |
| --- | --- | --- | --- |
| 子块 | `{paper_id}:c{seq:04d}` | 是 | `level:"child"`, `parent_id`, `content_hash`, `chunk_uid`, `section_path`, `section_instance_id`, `paper_title`, `zone`, `overlap_prefix_chars`, `page_inferred`(可选) |
| 父块 | `{paper_id}:p{seq:04d}` | 否 | `level:"parent"`, `child_ids`, `chunk_uid`, `section_path`, `section_instance_id`, `zone` |
| 引用条目 | `{paper_id}:r{seq:04d}` | 否 | `level:"reference"`, `zone:"references"` |

父块 `block_type` 默认 `PARAGRAPH`；若 >70% 内容来自表格，取 `TABLE`。

---

## 5. Chunking 设计

### 5.1 Parser v3：标记驱动的区域状态机

```
区域（Zone）：
  FRONT      BODY_START 之前                     标题/作者（19/19 有 BODY_START）
  BODY       BODY_START … BODY_END               正文（19/19）
  REFERENCES REFERENCES_START … REFERENCES_END   参考文献（19/19）
  APPENDIX   APPENDIX_START … APPENDIX_END       附录（12/19）
```

区域判定优先级：标记 > 标题正则兜底。

**FIX-5：`section_instance_id`**

同名 `section_path` 可以出现多次（正文 `Experiments` 与附录 `Experiments`、或正文内重复标题）。仅按 `section_path` 分组父块会把不连续内容合并，因此引入实例号：

| 规则 | 说明 |
| --- | --- |
| 计数器作用域 | 篇内全局单调递增，跨 zone 不重置 |
| 新实例判定 | ① 进入新 zone；② 遇到 `APPENDIX_SECTION`；③ 遇到与当前栈顶同级或更高级标题且路径**与某个历史实例不同** |
| 继承 | 同实例下所有 block 共享同一 `section_instance_id`，直到下一实例开始 |
| 冲突处理 | 路径完全相同且连续 → 视为同实例（不新开）；路径相同但中间被其他章节打断 → 新实例 |

```python
instance_counter = 0
cur_instance = 0
def on_heading(level, title, zone):
    global instance_counter, cur_instance
    while stack and stack[-1][0] >= level: stack.pop()
    new_path = [t for _, t in stack] + [title]
    if new_path != cur_path or zone != cur_zone:
        instance_counter += 1
        cur_instance = instance_counter
    stack.append((level, title))
```

**块级原文锚点（新增，支撑 FIX-3）**：每个 block 记录 `source_anchor = {"line_start": n, "line_end": m, "char_start": c, "char_end": d}`，字符区间基于**该 zone 的原始文本**，只用于块内定位，不跨块拼接。

**区内行级规则**

| 行模式 | 处理 |
| --- | --- |
| `<!-- page: N -->` | 更新当前页码（本批语料 0 命中，逻辑保留） |
| `#{1,6} 标题` | 维护章节栈 + 实例号，产生 `section_path`；**标题本身不输出为块** |
| `<!-- TABLE_START -->` … `<!-- TABLE_END -->` | 进入表格收集态，交给 `table_parser` |
| `<table` … `</table>`（无标记包裹） | 兜底收集 |
| `$$` 成对 | `formula` 块 |
| 行首 `Table N:` / `Table N.` | **`table_caption`**（修 G3） |
| 行首 `Figure N:` / `Fig. N:` | `figure_caption`（正则改 `[.:]?` 可选） |
| 行首 `\|` | Markdown 表（兜非本批语料） |
| REFERENCES 区内非空行（空行分隔） | **`reference_entry`**（每条一块） |
| 空行 | 段落边界 |

**block dict 契约**

| 键 | 类型 | 新旧 | 说明 |
| --- | --- | --- | --- |
| `order` | int | 旧 | 篇内递增 |
| `block_type` | str | 旧 | 值域见 §5.6 |
| `content` | str | 旧 | 已 strip |
| `section` | str \| None | 旧 | 最近一级标题（向后兼容） |
| `page` | int \| None | 旧 | 本批恒 `None`（C8） |
| `paper_id` | str | 旧 | — |
| `section_path` | list[str] | 新 | 标题栈快照 |
| `section_instance_id` | int | **新** | FIX-5 |
| `zone` | str | 新 | `front`/`body`/`references`/`appendix` |
| `appendix_meta` | dict \| None | 新 | `{"suggestion": "yes"/"no", "reason": str}` |
| `caption_of` | str \| None | 新 | `table`/`figure`/`None` |
| `table_html` | str \| None | 新 | 原始 HTML |
| `table_shape` | dict \| None | 新 | `{"rows": n, "cols": m, "expanded": bool}` |
| `table_cells` | list \| None | **新** | `[{text, row, col, rowspan, colspan, origin_row, origin_col}]`（FIX-11） |
| `source_anchor` | dict | **新** | 块级行列/字符区间 |

**附录状态继承（P1，顺手做）**：`APPENDIX_SECTION` 的 `suggestion` 写入 `appendix_meta` 后，**必须向下继承**到该小节下全部 block 与子块（遇下一个 `APPENDIX_SECTION` 或 `APPENDIX_END` 终止），否则 `appendix.respect_suggestion` 配置无法生效。

### 5.2 TableConverter（`src/chunking/table_parser.py`）

**依赖策略（C1）**：基础路径只用标准库 `html.parser.HTMLParser`；`lxml` 可用时优先（快），`ImportError` 时自动回退。**两条路径必须产出完全相同的 `TableConversion`**，用同一单测断言（`test_lxml_and_stdlib_agree`）。

**网格展开算法**

```python
def expand_grid(rows: list[list[Cell]]) -> tuple[list[list[str]], bool]:
    """Cell = (text, rowspan, colspan)。返回 (grid, ok)。"""
    grid: list[list[str]] = []
    carry: dict[int, tuple[str, int]] = {}
    for cells in rows:
        line: list[str] = []
        queue = list(cells)
        col = 0
        while queue or any(c >= col for c in carry):
            if col in carry:
                text, remain = carry[col]
                line.append(text)
                if remain <= 1: del carry[col]
                else: carry[col] = (text, remain - 1)
                col += 1
                continue
            if not queue:
                line.append(""); col += 1; continue
            text, rs, cs = queue.pop(0)
            for k in range(cs):
                line.append(text if k == 0 else "")
                if rs > 1:
                    carry[col] = (text if k == 0 else "", rs - 1)
                col += 1
        grid.append(line)
    width = max((len(r) for r in grid), default=0)
    for r in grid:
        r.extend([""] * (width - len(r)))
    ok = _is_rectangular(grid) and width > 0
    return grid, ok
```

**FIX-11：单元格来源映射**

除 `content`（Markdown）与 `table_html` 外，必须输出 `table_cells`，使任意单元格能回溯到原始 HTML 位置与语义：

```json
[{"text": "DPR", "row": 1, "col": 2, "rowspan": 1, "colspan": 1,
  "origin_row": 1, "origin_col": 1}]
```

- `row/col` = **展开后**网格坐标（用于证据定位 `table_cell`）。
- `origin_row/origin_col` = 原始 `<tr>/<td>` 序号（用于回查 HTML）。
- `colspan` 展开出的后续格子：`text` 为空，但 `origin_*` 指向同一原始单元格，因此**不丢语义**（可判断「这一格属于哪个跨列表头」）。
- 多级表头不单独建模（§0.4 暂缓），但 `origin_col` 已保留恢复所需的全部信息。

**其他规则**
- 单元格内 LaTeX 原样保留，不渲染。
- 展开失败（`ok=False`）→ `content` 降级为原始 HTML 文本，`block_type` 仍为 `table`，记 `parsing_issue`，**不静默丢弃**。
- 表头重复：切片时若 `header_rows` 可判定（首个非空行），每片重复表头行；重复表头的子块 `chunk_uid` 需带行区间（见 §5.9，防 G15 碰撞）。

**实测最难样例**：P001 表 2（`data/raw/P001_clean.md:110`）首行 `colspan="6"` + `rowspan="2"` 交错，第二行 11 个 `<td>`，单测固定输入。

### 5.3 章节栈与实例号

```python
stack: list[tuple[int, str]] = []          # (level, title)
instance: int = 0                          # FIX-5
```

- 以 `#` 数量为层级，不解析编号。
- 附录区栈以 `APPENDIX_SECTION` 标题为一级，**独立于正文栈重置**，且**必定新开实例**。
- 不输出 heading 块（G6）；若某 section 仅标题无正文，该标题降级为 `paragraph` 块，避免信息丢失。

### 5.4 句子边界切分（FIX-14）

```python
def split_sentences(text: str) -> list[str]: ...
```

| 优先级 | 规则 |
| --- | --- |
| 1 | 输入已是单段落（parser 按空行分段），不跨段 |
| 2 | 英文句末：`[.!?]["')\]]*\s+(?=[A-Z0-9"'(])` |
| 3 | 中文句末：`[。！？；]` |
| 4 | **缩写保护**：切点前 1–4 词命中缩写表则不断句 |
| 5 | 数字/编号保护：`\d\.\d` 不断；`(?<=\b[A-Z])\.(?=\s*[A-Z]\b)` 视为缩写 |
| 6 | 引用括号保护：句末标点后紧跟 `(` 且括号内含 `et al\.\|[0-9]{4}` 时不断句 |
| 7 | **括号平衡扫描（新增）**：切点处于括号深度 >0 的位置时不断句。实现为对 `()`/`[]` 做一次深度扫描，得到每个字符的深度数组，切点必须在深度 0 |
| 8 | LaTeX 保护：`$...$`、`\begin{...}...\end{...}` 内不断句 |
| 9 | URL/邮箱保护：`https?://\S+`、`\S+@\S+` 内不断句 |

**缩写表（内置常量）**

```
et al, e.g, i.e, etc, vs, Fig, Figs, Eq, Eqs, Sec, Tab, Ref, cf, resp,
approx, Dr, Mr, Ms, Prof, Inc, Ltd, Co, St, No, Vol, pp, p, ch, ed, eds,
w.r.t, i.i.d, a.k.a, Univ, Dept
```

**超长句**：> `child_max` 时按 `;` → `,` → 空格 三级退让，仍超则硬切，置 `metadata.hard_split=true`。实测段落 p90=500，预计触发率 < 2%。

**FIX-14 的验收不靠「末字符是句号」**，而靠 §9.1 的可重建测试。

### 5.5 父子块打包（`src/chunking/packer.py`）

**为什么不用 section 聚合**：P008 最长 section 124,845 字符（占该篇 34%），section 不可靠。父块改为「section 实例内连续子块顺序打包」。

**子块**

```text
for block in blocks:
    match block.block_type:
        heading           → 跳过（不入子块）
        reference_entry   → 引用集合（§5.6）
        table/table_caption/figure_caption/formula → 独立成子块；超 child_max 则切
        paragraph         →
            buf = []
            for s in split_sentences(block.content):
                if buf and len(join(buf)) + len(s) > child_max: flush()
                buf.append(s)
                if len(join(buf)) >= child_target: flush()
            flush()
```

`flush()` 后保留末句作下一块首句（=1 句 overlap），该句须 ≥ `child_overlap_min_chars`，否则取末两句。

**FIX-6：`overlap_prefix_chars`**

每个子块必须记录 `metadata.overlap_prefix_chars`（本块开头有多少字符是上一块的重复）。这是「可重建」的前提：

```python
# flush 时
overlap_text = kept_sentences_joined          # 与上一块尾部重复的部分
meta["overlap_prefix_chars"] = len(overlap_text)
```

若 `overlap_prefix_chars == 0`，表示与上一块无重叠。**不允许用「长度差」反推**，必须显式写。

**父块（FIX-5 已改分组键）**：按 `(zone, section_instance_id)` 分组，组内顺序蚕食子块，累计 ≥ `parent_target` 封口；硬上限 `parent_max` 强制封口。

| 规则 | 说明 |
| --- | --- |
| 分组键 | `(zone, section_instance_id)`，**不得**只用 `section_path` |
| 连续性 | 父块只含原文连续子块；`order` 必须单调连续 |
| 跨边界 | 不跨 zone、不跨 `section_instance_id`、不跨越 table→paragraph 的强边界（表与其后段落可分属不同父块） |
| 单块超限 | 单子块已 > `parent_max` 时，允许父块 = 该子块一块 |

**参数**

| 参数 | 值 | 依据 |
| --- | --- | --- |
| `child_target` | 400 字符 | 段落中位 214、p90 500 |
| `child_min` | 180 | 低于此值且同实例有后续句子则继续累积 |
| `child_max` | 600 | 上限，超出率 <2% |
| `child_overlap` | 1 句（≤120 字符） | 句子级重叠 |
| `parent_target` | 1200 | ≈300–400 英文 token |
| `parent_max` | 1800 | 硬上限，兜 12 万字符 section |
| `parent_min` | 300 | 低于此值且同实例有后续则并入 |

### 5.6 block_type 策略表

| block_type | 成子块 | 进检索索引 | 进父块 | 处理要点 |
| --- | --- | --- | --- | --- |
| `paragraph` | 是 | **是** | 是 | 主力 |
| `table` | 是 | **是** | 是 | 超大表按行分组切片（每组 8–12 行，重复表头）；`table_html`/`table_cells` 存原文 |
| `table_caption` | 是 | **是** | 是 | 含关键数字（如 78.4 vs 59.1），必须可检索 |
| `figure_caption` | 是 | **是** | 是 | 同上 |
| `formula` | 是 | 默认**否**（BM25 可开） | 是 | 哈希向量对公式无意义；超长按行切 |
| `heading` | **否** | **否** | 否 | 只进 `section_path` |
| `reference_entry` | 是（独立集合） | **否** | 否 | 供 CITES 消费；`chunk_id` 前缀 `:r` |

**题注与表体的吸附**：实测「表在前、题注在后」（`P001_clean.md:94` 表 → `:96` 题注），故 `table_caption` 应**向前**吸附到最近的 `table` 块，距离 ≤ `caption_merge_distance`（默认 2 块）。吸附只写 `metadata.caption_for` / `metadata.caption_chunk_id`，**不合并 content**（保留各自可检索性）。

### 5.7 索引文本与存储文本分离（FIX-11 增强）

`Chunk.content` **永远是原文片段**，保证 C9 证据子串校验不被前缀污染。索引时另渲染：

```python
def render_index_text(chunk: Chunk) -> str:
    title = chunk.metadata.get("paper_title", "")
    path = " > ".join(chunk.metadata.get("section_path", []))
    head = f"{title} > {path}" if path else title
    if chunk.block_type in ("table", "table_caption", "figure_caption"):
        cap = chunk.metadata.get("caption_text")       # FIX-11：题注作为表格索引上下文
        if cap:
            head = f"{head}\nCaption: {cap}"
    return f"{head}\n{chunk.content}"
```

消费点：`build_vector_index.py`、`BM25Searcher` 建库时用 `render_index_text`；`prompt_builder` 展示 `paper_title + section_path`。`VectorSearcher`/`BM25Searcher` 类接口不变。

> 这样即使用户只搜索表格中某个指标，也不会丢失「这张表在讲什么」。

### 5.8 页码处理

事实：19 篇 `<!-- page: N -->` **为 0**，人工基线 `evidence.page` **亦全为 null**。

1. `chunk.page` 与 `Evidence.page` **一律 `null`**（C8）。
2. 如需辅助溯源，从 extraction 的 `evidence.section → page` 聚合出 `section→page` 映射，**仅写入** `metadata.page_inferred` 与 `metadata.page_confidence`（`exact`/`neighbor`/`none`），**不得**回填主字段、不得进入交换格式。
3. 真实页码需重做 md 转换（补 `<!-- page: N -->`），属语料准备范畴，不在本计划。

### 5.9 幂等三键（FIX-9、G15）

| 键 | 公式 | 用途 |
| --- | --- | --- |
| `chunk_id` | `{paper_id}:c{seq:04d}` / `:p` / `:r` | 对外引用（v3 新格式，见 §4.4） |
| `content_hash` | `sha1(normalize_for_match(content))[:10]` | 重跑差分：报告「仅哈希变化」的块 |
| `chunk_uid` | `sha1(paper_id + "\|" + zone + "\|" + section_instance_id + "\|" + block_id + "\|" + row_range + "\|" + normalize_content)[:16]` | 跨版本追踪同一段文字 |

**G15 修正**：`chunk_uid` 必须包含 `section_instance_id` 与 `block_id`（表格再加 `row_range`），否则「每片重复的表头行」「同名节下重复出现的固定句」会产生相同 UID 而误判为同一块。

`chunk_id` 顺序敏感（G12），**不得**作为跨版本对齐键；`content_hash`/`chunk_uid` 承担该职责。

### 5.10 配置（`config.yaml`，FIX-4 已改默认）

```yaml
chunking:
  version: 3
  split_mode: sentence            # sentence | char（char = 旧逻辑，回退开关）
  child_target: 400
  child_min: 180
  child_max: 600
  child_overlap_sentences: 1
  child_overlap_min_chars: 40
  parent_target: 1200
  parent_max: 1800
  parent_min: 300
  table:
    enabled: true
    max_rows_per_chunk: 10
    repeat_header: true
    keep_raw_html: true
    keep_cell_map: true           # FIX-11：输出 table_cells
  caption_merge_distance: 2
  heading_chunks: false
  reference_entries: true
  appendix:
    respect_suggestion: true
  index_filter:
    include_block_types: [paragraph, table, table_caption, figure_caption]
    exclude_block_types: [heading, formula, reference, reference_entry]

retrieval:
  parent_context:                 # FIX-4：默认启用，不再是可选开关
    enabled: true
    dedup_by_parent: true
    max_children: 6               # 父块去重后送生成的子块上限
    parent_max_chars: 1800

extraction:
  evidence:
    source_whitelist:             # FIX-3
      - paper.title
      - paper.authors
      - paper.method.proposed
      - paper.method.used_not_proposed
      - paper.task
      - paper.datasets
      - paper.metrics
      - paper.results_summary
      - paper.innovations
      - paper.limitations
      - paper.key_numbers
    denylist_fields:              # 一律不可作证据
      - paper.venue
      - paper.doi
      - paper.year
      - paper.arxiv_id
      - paper.arxiv_version
  proposes:
    only_first_as_proposes: true  # FIX-1
  applied_to:
    policy: evidence_coupled      # FIX-2：evidence_coupled | off
    window_chars: 400
```

`src/config/settings.py` 同步加 `RetrievalSettings`/`EvidenceSettings` 子模型，**所有新字段带默认值**，旧 `config.yaml` 可直接运行。

### 5.11 预期效果（M1 验收基线，FIX-15）

**块数分项推算**

| 类别 | 现状 | 预估新值 | 推算依据 |
| --- | --- | --- | --- |
| paragraph 子块 | 5200 | 5600–6200 | 句子对齐后块数上浮 8–19% |
| table | 0 | 200–350 | 164 个 `<table>`，大表切片 |
| table_caption | 0（混在 paragraph） | 160 | 实测题注行数 |
| figure_caption | 88 | 82 | 旧正则多识别 6 个变体 |
| formula | 103 | 103 | 不变 |
| reference_entry | 1844（段落级） | **1817** | 实测条目数 |
| heading | 667 | **0** | 不再成块 |
| **合计** | **7902** | **约 8000–8700** | 总量略增，**索引块大幅下降** |

**索引块**（排除 heading / reference_entry / formula）= 5600–6200 + 200–350 + 160 + 82 ≈ **6000–6800**，较 7902 下降 **14–24%**，剔除 2511 块噪声。

**父块**：1,800,872 / 1200 ≈ 1500，加 section 实例边界碎块 → **1650–2100**（比 v2.0 略增，因实例号细分）。

| 验收指标 | 阈值 | 说明 |
| --- | --- | --- |
| `table` 块数 | **164 / 164** | FIX-15：捕获率必须 100%，失败需在 `build_report.json` 逐条列出（转换可降级，**不可丢失**） |
| `table_caption` 块数 | **≥ 152**（≥95% of 160） | 题注格式有少量变体 |
| `heading` 块数 | **0** | — |
| 索引块含 `reference_entry` | **0** | — |
| 子块 `overlap_prefix_chars` 缺失 | **0** | FIX-6 |
| **去重叠可重建原文** | 19/19 篇通过 | FIX-6，见 §9.1 |
| 每子块有有效父块 | **100%** | FIX-4 前提 |
| 100% 子块带 `section_path`/`section_instance_id`/`content_hash`/`chunk_uid` | 是 | — |
| `chunk.page` 非 null | **0** | C8 |

---

## 6. 实体抽取设计

### 6.1 通道 A：种子通道（`src/extraction/seed_channel.py`）

```python
def extract_seed(paper: Paper, extraction: dict, ids: IdAllocator) -> SeedResult: ...
```

**A0 证据白名单与注记过滤（FIX-3，必须最先执行）**

```python
def is_quotable(quote: str, field: str) -> bool:
    if field not in WHITELIST or field in DENYLIST:
        return False
    q = quote.strip()
    if len(q) < 8:
        return False
    # 校对自述型注记，不是原文引文
    if NOTE_PATTERN.match(q):
        return False
    return True

NOTE_PATTERN = re.compile(
    r"^(无[。]?$|未找到|未检索到|文档内无|文本中|正文与页[脚眉]|该文|如\s*['\"].*属|"
    r"本文自身|本文的|年份取自|页脚仅|页眉只有|Preprint\.|Published as)"
)
```

三条硬规则：
1. 只有 `config.extraction.evidence.source_whitelist` 中的字段可作证据来源。
2. 命中 `NOTE_PATTERN` 的文本是**抽取流程自述**，不得作为证据（实测 79/91 失败源于此）。
3. 通过前两关后，仍须过 R1（§6.5）机械校验。

**字段映射表（FIX-1、FIX-2 已改）**

| # | extraction 路径 | 实体 | 关系 | 方向 | evidence |
| --- | --- | --- | --- | --- | --- |
| A1 | `paper.title.value` | `Pxxx_PAPER` | — | — | `title.evidence.quote` |
| A2 | `paper.authors[].name` | `Pxxx_A0nn` | `AUTHORED_BY` | **Paper → Author** | `authors_evidence`（或署名行原文） |
| A3 | `paper.method.proposed[0].name` | `Pxxx_M0nn` | **`PROPOSES`**（`role=proposed_contribution`） | Paper → Method | 条目 `evidence.quote` |
| **A3′** | `paper.method.proposed[1:].name` | `Pxxx_M0nn` | **`USES`**（`role` 待 B 补） | Paper → Method | 条目 `evidence.quote` |
| A4 | `paper.method.used_not_proposed[].name` | `Pxxx_M0nn` | `USES` | Paper → Method | 条目 `evidence.quote` |
| A5 | `paper.task[].text` | `Pxxx_T0nn` | **仅建实体，不建边**（v2.0 的 `APPLIED_TO` 已移除） | — | 条目 `evidence.quote` |
| A6 | `paper.datasets[].name` | `Pxxx_D0nn` | `USES_DATASET` | Paper → Dataset | 条目 `evidence.quote` |
| A7 | `paper.metrics[].name` | `Pxxx_MET0nn` | `EVALUATES_WITH` | Paper → Metric | 条目 `evidence.quote` |
| A8 | `paper.year/venue/doi/arxiv_id` | — | — | — | 写入 Paper 的 `attributes`，**不建实体，不作证据**（C11） |
| A9 | `research_question/innovations/limitations/key_numbers` | — | — | — | 不建实体（可作证据来源） |

> **A5 的「不建边」与 FIX-2 如何并存**：本表是**字段直映射阶段**，此阶段确实不产 `APPLIED_TO`（不因「同篇既有方法又有任务」就建边）。若 `applied_to.policy=evidence_coupled`，则由下文耦合步骤**另行**产出带证据的边。两条路径的差别只有一点：后者要求方法名与任务名**同句共现**。

**FIX-1：PROPOSES / USES 的确定性规则**

实测基线：P001 有 5 个 `proposed` + 8 个 `used_not_proposed`（去重后 10 个 Method 实体），关系为 **1 PROPOSES + 9 USES**。即「只有主贡献是 PROPOSES，其余全部 USES」。

| 输入位置 | 产出 | 理由 |
| --- | --- | --- |
| `method.proposed[0]` | `PROPOSES`（`role=proposed_contribution`） | 标题级/主贡献方法 |
| `method.proposed[1:]` | `USES` | 同属本文呈现，但非主贡献（如 DPR 论文里的 BERT reader、in-batch negatives） |
| `method.used_not_proposed[*]` | `USES` | 明确采用他人技术 |

19 篇实测：`proposed` 合计 **118**，`used_not_proposed` 合计 **147**。按 v2.0 规则将产出 118 条 `PROPOSES`；按本规则产出 **19 条 `PROPOSES` + 246 条 `USES`**，与规范「PROPOSES 仅限本文提出的主要贡献」一致。

**FIX-2：APPLIED_TO 的规则层产出条件（C12）**

A 通道**不推断** `APPLIED_TO`。只有当证据耦合成立时才建边：

```python
def coupled_applied_to(method, task, blocks, window=400) -> list[Evidence]:
    """在 method 证据所在 block 的 ±window 字符内，找同时覆盖 method 名与 task 关键词的句子。"""
    out = []
    for b in blocks_near(method.evidence, window):
        for sent in split_sentences(b.content):
            if mentions(sent, method) and mentions(sent, task):
                out.append(Evidence(evidence_text=sent, block_id=b.block_id, ...))
    return out
```

- 命中 → 建 `Method → Task`，证据为该句，`confidence=high`。
- 未命中 → **不建边**，写 `review_items(uncertain_relation, related=[M,T])`，附候选证据供人工判断。
- `policy: off` 时完全交给 B 通道。

对 P001 的预期：应能命中 `M001→T001`、`M001→T002`、`M004→T002`、`M005→T001`、`M008→T001` 中的 **3–5 条**；M3 实测回填，目标 **≥3/5**（v2.0 规则固定为 2/5）。

**名称清洗**（只改 `canonical_name`/`aliases`，**不动 evidence 原文**）

| 输入 | canonical_name | aliases | 规则 |
| --- | --- | --- | --- |
| `DPR（Dense Passage Retriever）双编码器` | `Dense Passage Retrieval` | `["DPR"]` | 括号内外拆分；中文尾缀去除 |
| `内积相似度 sim(q,p) = E_Q(q)^T E_P(p)` | `内积相似度` | `["inner product similarity"]` | 首个 `=`/`(`/`（` 截断 |
| `BM25 / Lucene` | `BM25` | `["Lucene"]` | `/` 视为别名 |
| `English Wikipedia dump (2018-12-20)` | `English Wikipedia Dump (2018-12-20)` | `["English Wikipedia dump", "Wikipedia"]` | 保留年份 |
| `Top-k retrieval accuracy` | `Top-k Retrieval Accuracy` | `["top-k accuracy"]` | 标题化（对齐 `P001_MET001`） |

注意：规范八.2 明确「BERT-base-uncased 不得把泛化的 BERT/BERT-large/SciBERT/BioBERT 全作 aliases」。清洗**不得**做泛化归并。

### 6.2 通道 C：CITES（`src/extraction/cites_channel.py`）

**条目解析**（`references_parser.py`）

输入 `reference_entry` 块（每条一块）。提取 `(第一作者姓, 年份, 年份后缀 a/b, 标题片段)`：

| 要素 | 规则 | 示例 |
| --- | --- | --- |
| 年份 | `\b(19\|20)\d{2}[a-z]?\b` 首次出现 | `2020.` |
| 第一作者姓 | 首个逗号前的末词 | `Akari Asai, …` → `Asai` |
| 标题 | 年份后的首个 `.` 前片段，**排除**大写缩写（`AAAI.`/`EMNLP.` 等） | `Learning to retrieve reasoning paths …` |
| 后缀 | 年份后的单个小写字母 | `2019a` |

解析失败（无年份/无标题）→ `citation_matching` 入 review_items，不建实体。

**正文扫描（括号平衡，替代纯正则）**

v2.0 的第一条正则显式排除嵌套括号，会漏掉实测存在的 6 处（如 `(Ferrucci (2012); Moldovan et al. (2003), inter alia)`）。改为：

```python
def scan_citations(text: str) -> list[Span]:
    """先找所有深度为 1 的括号对，再在其中找 (Author, YYYY) 片段。"""
    spans = []
    depth, starts = 0, []
    for i, ch in enumerate(text):
        if ch == "(":
            if depth == 0: starts.append(i)
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and starts:
                spans.append((starts.pop(), i + 1))
    return [s for s in spans if CITATION_RE.search(text[s[0]:s[1]])]
```

处理覆盖：`(Lee et al., 2019)`、`Lee et al. (2019)`、`(Lee et al., 2019; Kim et al., 2020)`、同年 a/b、嵌套括号。**这是规则内改动，不设里程碑**（§0.4）。

**多引用拆分**（规范六.6 硬要求）：括号内按 `;` 拆分，**每个引用独立成一条 CITES 证据**，禁止整段文字充当多条关系的共同证据。

**匹配与消歧**

```text
for c in scan_results:
    hit = index[(c.surname_casefold, c.year, c.suffix)]
    if len(hit) == 1:               emit CITES(paper -> Pxxx_CITEDnnn, evidence=[正文引用, 参考条目])
    elif len(hit) > 1 and c.suffix: emit 按后缀唯一匹配的那条
    elif len(hit) > 1:              review_items(citation_matching, related=[候选])
    else:                           review_items(citation_matching)
```

匹配顺序：`首作者姓 + 年份 + 后缀` → `标准化标题` → 仍歧义入人工。**不使用 DOI/arXiv 优先**（§0.4，实测空转）。

**结束条件**：被引论文实体要求「正文有引用 + 参考文献有条目 + 身份可确认」三者同时满足（规范六.6）。缺一不建。

**综述策略（P008 573 条 / P017 246 条）**：照常执行规则通道，但覆盖率按四类分开统计（不合并成一条 `coverage_issue`）：

| 类别 | 记录方式 |
| --- | --- |
| 已识别并建边 | 计数 |
| 格式无法识别 | 计数 + 前 5 条样例 |
| 身份歧义未匹配 | 计数 + 候选列表 |
| 未处理（超出预算） | 计数 |

四类数字写入 `_reports/Pxxx_validation.json` 的 `cites_coverage`，供人工决定是否补跑。

### 6.3 通道 B：LLM 补充（`src/extraction/llm_channel.py`）

**输入：章节批**

| 项 | 规格 |
| --- | --- |
| 批单位 | BODY/APPENDIX 内一个二级章节（含其下 paragraph/table/table_caption 的 content 拼接） |
| 批上限 | 4000 字符；超则按 4000 再切 |
| 批头信息 | `paper_id`、`paper_title`、`section_path`、`block_id → chunk_id` 映射表 |
| 排除 | heading、formula、reference_entry |
| 预估批次 | 正文约 130 万字符 ÷ 4000 ≈ **320–350 批** |

**提示词要点**（全文见附录 E）

1. 六类型 / 七关系，输出严格 JSON。
2. 铁律：`evidence_text` 只能原样复制连续片段；PROPOSES 判据引用规范六.1；USES 必须给 `role`；相关工作仅提及的方法不建 USES；数据集/指标须「实际用于实验/评价」；不确定 → `review_items`。
3. Few-shot：从 `P001_graph.json` 取 **3 实体 + 2 关系**作示范。
4. 温度 **0.0**，`max_tokens` 2000。

**输出契约**

```json
{"entities":[{"temp_id":"e1","entity_type":"Method","canonical_name":"FAISS",
  "method_category":"Index_Tool","aliases":[],"description":"…",
  "evidence":[{"quote":"…","source_location":"…"}]}],
 "relations":[{"source":"SELF","relation_type":"USES","target":"e1","role":"indexing_tool",
  "evidence":[{"quote":"…"}]}],
 "review_items":[]}
```

**解析流水线**

1. `json.loads` 失败 → 剥 ```json 围栏重试 → 带错误信息修复重试 1 次 → 再失败该批失败。
2. pydantic 校验（`GraphDraft`）→ 枚举/字段非法 → 丢弃该条 + `schema_issue`。
3. **证据子串校验（强制）**：`quote` 规范化后必须是**该批输入文本**的连续子串 → 失败丢弃 + `evidence_insufficient`。
4. `temp_id` 解析：`SELF` → `Pxxx_PAPER`；`eN` → 批内实体；失败 → 降级 `review_items`。
5. `APPLIED_TO` 额外要求：`source`/`target` 两端名称都出现在同一 `quote` 内，否则拒绝（C12）。

**Mock 实现**：`MockExtractionLLM(BaseLLM)` 返回 P001 基线缩略样例，全流水线离线可断言，替换零改动。

**FIX-13：缓存键与状态**

```python
key = sha256("|".join([
    model_name,                       # glm-4.7-flash
    prompt_version,                   # extract-v1
    hashlib.sha1(SYSTEM_PROMPT.encode()).hexdigest()[:8],
    hashlib.sha1(batch_text.encode()).hexdigest()[:12],
    SCHEMA_VERSION,                   # 1.1
    str(CHUNKING_VERSION),            # 3
])).hexdigest()[:16]
```

缓存路径 `data/extraction/llm_cache/{model}/{paper_id}/{key}.json`。**任一要素变化即缓存失效**，避免「换了 prompt 却命中旧缓存」。

**降级状态（FIX-13）**：`LLM_API_KEY` 为空时，`llm_channel` 返回空并写 `warnings=["LLM 层未配置 key，已跳过"]`，同时把该篇 `extraction_summary.status` 置为 **`PARTIAL`**（不得写 `COMPLETE`）。`build_knowledge_graph.py` 遇 `PARTIAL` 打印醒目计数。

**调用与限速**：paper 串行；批间 `rate_limit_sleep`（默认 0.5s）；单批超时 60s；失败重试 ≤2 次后跳过并记录；断点续跑用 `_run_state/Pxxx.progress.json`。

### 6.4 合并器（`src/extraction/merge.py`）

| 场景 | 处理 |
| --- | --- |
| 同名同类型（种子 + LLM 各抽一个 BM25） | 合并：`canonical_name` 取**种子**；`aliases`/`evidence` 取并集；`attributes.sources=["seed","llm"]` |
| 同名但 `method_category` 冲突 | 取种子值，LLM 值记 `schema_issue` |
| 关系重复（同 source/target/type/role） | 合并 evidence 数组（规范允许多证据） |
| 关系重复但 `role` 不同 | **保留两条**（`role` 是语义的一部分） |
| LLM 说 `PROPOSES X`，而 X 在 `proposed[1:]` 或 `used_not_proposed` | **按 FIX-1 规则纠正**：改判 `USES`，记 `proposes_or_uses`；不因 LLM 主张而升级为 PROPOSES |
| P001（FIX-7） | 见下 |

**FIX-7：P001 Shadow Mode（替代 v2.0 的「跳过三通道」）**

v2.0 有两处互斥：§6.4 说「P001 三通道跳过、直接采用人工产物」，§10 M3 又要求「P001 CITES 与基线 IoU ≥0.8」。改为 Shadow：

| 项 | 规则 |
| --- | --- |
| 最终产物 | 仍是人工 `P001_graph.json` 直通（保证 `test_p001_roundtrip` 逐字节一致） |
| 自动通道 | **照常运行** A/C（+B 若可用），产物写 `_shadow/P001_auto.json`，**不覆盖**最终产物 |
| 评价 | 在 shadow 上计算 IoU / 一致率，写入 `_reports/P001_shadow_eval.json` |
| 用途 | 校准校验器与规则；发现规则退化时报警（不阻断） |

Shadow 对照指标（M3 验收）：

| 指标 | 阈值 | 说明 |
| --- | --- | --- |
| `CITES` IoU | ≥ 0.80 | 与基线 48 条对比 |
| `PROPOSES` 集合完全一致 | 1/1 | FIX-1 的直接检验 |
| `APPLIED_TO` recall | ≥ 0.60 | 基线 5 条，至少命中 3 条 |
| `evidence` 定位成功率 | ≥ 0.95 | R1 通过率 |

### 6.5 校验器 R1–R12（`src/extraction/validators.py`，FIX-3/FIX-10 已改）

| 规则 | 内容 | 失败处理 |
| --- | --- | --- |
| **R1** 证据可定位（**双层**） | **R1a 文本类**：`representation=="raw_md"` 时，`evidence_text` 规范化后必须是所属 block 原文的连续子串。<br>**R1b 表格类**：`representation=="table_markdown"` 时，允许是「该表格某行拼接文本」或「某单元格文本」的子串，并必须带 `table_cell` 坐标 | 移除该证据；证据清空 → 该项降级 review_items |
| **R2** 端点类型矩阵 | §4.1 七行矩阵 | 拒绝关系 → review_items |
| **R3** ID 规则 | `^P\d{3}_(PAPER\|A\d{3}\|M\d{3}\|T\d{3}\|D\d{3}\|MET\d{3}\|CITED\d{3})$`；关系 `^P\d{3}_R\d{3}$`；核查 `^P\d{3}_REV\d{3}$` | 拒绝 → review_items |
| **R4** PROPOSES 唯一性（**改**） | 同篇 `PROPOSES` 边数应 = 1（主贡献）。>1 时不自动取舍，全部保留但逐条 `proposes_or_uses` 审查 | review_items(`proposes_or_uses`) |
| **R5** 枚举白名单（**改**） | `method_category`/`metric_category` 有 `Other` 值 → 非法置 `Other`；`role`/`confidence` **无** `Other` → 非法置 `null` | **一律**记 review_items + `metadata.auto_fixed=true`（不静默） |
| **R6** 统计一致 | `extraction_summary` 与实际计数 | 自动重算修正 |
| **R7** CITES 双证据 | 每条 CITES 含「正文引用段 + 参考条目段」 | 缺任一 → review_items |
| **R8** 端点存在性 | 所有端点 ID 存在于 `entities` | 拒绝 → review_items |
| **R9** 空证据禁止 | 实体/关系 `evidence` 数组非空（规范十二.4） | 拒绝 → review_items |
| **R10** 分类完整性（**改**） | Method 必有 `method_category`、Metric 必有 `metric_category`。**执行顺序在 R5 之后**：R5 已把非法值置 `Other`，故此处只可能因「字段缺失」而失败 | 缺失 → `Other` + review_items；**不得**直接拒绝（与 R5 一致） |
| **R11** 证据来源白名单（**新**） | `Evidence.source_field` 必须在白名单，且不在 denylist | 丢弃该证据 + `evidence_insufficient` |
| **R12** 关系证据耦合（**新**） | `APPLIED_TO`/`USES_DATASET`/`EVALUATES_WITH` 的证据文本必须同时包含两端实体名（或其别名） | 拒绝关系 → review_items |

> **R5/R10 统一口径（FIX-10）**：唯一策略是「有 `Other` 就置 `Other`，没有就置 `null`，并且**一定**留 review 记录」。不存在「置空不记录」或「直接拒绝」两条路。

> **R1 的边界说明**：R1 只证明证据**真实存在**，不证明证据**支持该关系**。后者由 R12 与人工作业分别承担。勿把 R1 当语义校验。

输出 `ValidationReport`（复用 `src/schemas/validation.py` 风格），落 `data/graph/{ver}/_reports/Pxxx_validation.json`。

### 6.6 review_items 机制

- 结构严格按规范十.3（`item_id`/`issue_type`/`description`/`related_entity_ids`/`evidence`/`review_suggestion`）。
- 系统侧附加：`evidence[].chunk_id`（回查分块产物）、`metadata.origin_channel`（A/B/C）、`metadata.auto_fixed`（是否经过自动修正）。
- 汇总 `_reports/review_summary.csv`（paper_id, item_id, issue_type, description, origin_channel）。
- **门禁语义**：存在未处理 review_items **不阻断产物落盘**，但 `build_knowledge_graph.py` 导入时打印未处理计数。

### 6.7 产物

```
data/graph/v2/
├── P001_graph.json … P019_graph.json     # 最终产物（schema 1.1）
├── entities.jsonl / relations.jsonl      # 平铺
├── _shadow/P001_auto.json                # FIX-7 对照
├── _run_state/                           # 断点 + ID 登记表
└── _reports/
    ├── Pxxx_validation.json              # 含 cites_coverage（四类）
    ├── P001_shadow_eval.json
    ├── run_summary.json
    └── review_summary.csv
```

---

## 7. 接口规格

### 7.1 新增/重构函数

| 模块 | 签名 | 异常 | 幂等 |
| --- | --- | --- | --- |
| `chunking.parser` | `parse_document(paper, text=None) -> list[dict]` | `FileNotFoundError` | 是 |
| `chunking.table_parser` | `convert_html_table(html: str) -> TableConversion` | 无（失败降级） | 是 |
| `chunking.splitter` | `split_sentences(text) -> list[str]`；`split_text(blocks, config) -> list[Chunk]` | `ValueError` | 是 |
| `chunking.packer` | `pack_children(blocks, cfg) -> list[Chunk]`；`pack_parents(children, cfg) -> list[Chunk]` | `ValueError` | 是 |
| `chunking.indexing` | `render_index_text(chunk) -> str`；`filter_indexable(chunks, cfg) -> list[Chunk]` | 无 | 是 |
| `chunking.builder` | `build_chunks(papers, settings=None, *, require_pass=False, with_parents=True)` | `CorpusNotReadyError` | 是 |
| `extraction.seed_channel` | `extract_seed(paper, extraction, ids) -> SeedResult` | `ValueError` | 是 |
| `extraction.cites_channel` | `extract_cites(paper, refs, body_chunks) -> CitesResult` | 无 | 是 |
| `extraction.llm_channel` | `LLMExtractor(llm, cache_dir, model, prompt_version).extract(paper, batches) -> LLMResult` | 不抛 | 是（缓存） |
| `extraction.merge` | `merge(seed, cites, llm) -> MergedDraft` | 无 | 是 |
| `extraction.validators` | `validate_doc(doc, ctx) -> ValidationReport` | 无 | 是 |
| `extraction.runner` | `run(papers, chunks, settings, *, use_llm=True, paper=None, shadow=False) -> RunSummary` | 无 | 是 |
| `retrieval.parent` | `expand_to_parents(matches, parents, cfg) -> list[Matched]` | 无 | 是 |
| `text_utils` | `normalize_for_match(text) -> str` | 无 | 是 |
| `paths` | `active_dir(kind) -> Path`；`set_active(kind, ver) -> None` | `ValueError` | 是 |

**向后兼容**：`build_chunks(papers)`、`build_chunks(papers, settings)` 必须继续可用并返回子块列表（`qa_pipeline.py:148`、5 个脚本、4 个测试依赖）。`with_parents` 默认改为 `True`，但返回值仍是子块列表（父块另由 `pack_parents` 或返回值属性提供）。

### 7.2 脚本 CLI

| 脚本 | 参数 | 行为 | 退出码 |
| --- | --- | --- | --- |
| `build_chunks.py` | `--with-parents`（默认开）`--paper` `--limit` `--version v3` | 写 3 个 jsonl + 统计 + 重建自检 | 0/2 |
| `build_vector_index.py` | `--dry-run` `--version` | 按 `index_filter` 建索引 | 0/2 |
| `extract_graph.py` | `--paper P001` `--all` `--skip-llm` `--shadow` `--force` | 写图谱产物 + 报告 | 0/1/2 |
| `build_knowledge_graph.py` | `--source graph --version v2` | 读平铺产物建图，打印未处理 review 数 | 0/1/2 |

---

## 8. 检索侧衔接（FIX-4：父块必做，不覆盖 content）

| 消费点 | 变更 | 风险 |
| --- | --- | --- |
| `build_vector_index.py` | 加 `filter_indexable` + `render_index_text` | 索引块降 14–24%，历史快照需重建 |
| `BM25Searcher` 建库 | 同上 | 类接口不变 |
| `build_knowledge_graph.py` | 数据源改为 `entities.jsonl`/`relations.jsonl` → `to_internal()` → 现有 `build_graph()` | 端点缺失会被 `merge_relation` 拒（已处理） |
| `entity_matcher` 词典 | 由 `entities.jsonl` 构建（`canonical_name` + `aliases`） | 字面匹配逻辑不变 |
| `graph_search` | 无需改动 | — |
| **`qa_pipeline._retrieve`** | 返回 `list[Matched]`，**同时携带子块与父块** | 见下 |
| `prompt_builder` | 渲染「证据 = 子块」「上下文 = 父块」两段 | 增益性变更 |

**返回结构（不得覆盖 `content`）**

```python
@dataclass
class Matched:
    child: Chunk          # 命中单元，检索分来自它
    parent: Chunk | None  # 上下文单元，附随提供
    score: float
    channel: str          # vector | bm25 | kg
```

规则：
1. 向量/BM25 只在**子块**上检索，`score` 语义不变。
2. 按 `parent_id` 去重后取前 `max_children`（默认 6）。
3. `AnswerResult.citations` 仍指向 `child.chunk_id`（定位精度不退化）。
4. 送生成时，每条结果渲染为：
   ```
   [证据 E3]（P001 > 5 Experiments，chunk P001:c0087）
   <child.content>
   [上下文 C2]（同节前文/后文，parent P001:p0031）
   <parent.content>
   ```
5. `top_k` **不再降到 3–4**（v2.0 的降额是因为它把 `content` 换成了父块，token 翻倍；本设计子块仍为主，token 增量由 `parent_max_chars` 控制）。
6. `enabled: false` 时 `Matched.parent = None`，行为与现版本完全一致。

`_bootstrap_graph`（`qa_pipeline.py:111–134`）改为读平铺产物；保留无产物时「只建 Paper 节点」的降级路径。

---

## 9. 测试设计

### 9.1 新增用例

| 文件 | 用例 | 断言 | 覆盖 |
| --- | --- | --- | --- |
| `test_table_parser.py` | `test_simple_table` | 2×3 表 → 3 行 Markdown | §5.2 |
| | `test_rowspan_colspan_p001_table2` | P001 表 2 原串 → 矩形网格，且第 4 行列数 = 首行列数 | FIX-11 |
| | `test_cell_origin_map` | `colspan=6` 展开出的 6 格共享同一 `origin_col` | FIX-11 |
| | `test_broken_html_degrades` | 非闭合标签 → `ok=False`，content 回落原始文本 | §5.2 |
| | `test_latex_cell_preserved` | `$\frac{...}$` 原样保留 | §5.2 |
| | `test_lxml_and_stdlib_agree` | 两条解析路径输出相同网格 | C1 |
| `test_chunking_v3.py` | `test_zone_by_markers` | `REFERENCES_START` 后块 `zone=="references"` | §5.1 |
| | `test_table_block_from_html` | 全库 164 个 `<table>` → **164 个 table 块** | FIX-15 |
| | `test_table_caption_recognized` | `Table 1: …` → `table_caption` | G3 |
| | `test_heading_not_chunk` | 子块中无 heading | G6 |
| | `test_reference_entry_split` | 空行分隔 → 每条一块 | §5.6 |
| | `test_section_instance_id_distinguishes_same_path` | 正文与附录同名节 → 不同 `section_instance_id`，父块不合并 | **FIX-5** |
| | `test_appendix_suggestion_inherited` | 附录小节下所有块带 `appendix_meta.suggestion` | P1 |
| | `test_parent_max_caps_huge_section` | 12000 字符单 section → 父块 ≥7 且每块 ≤1800 | G9 |
| | `test_page_always_none` | 所有 `chunk.page is None` | C8 |
| | **`test_child_has_overlap_prefix`** | 每个子块有 `overlap_prefix_chars`（int ≥0） | **FIX-6** |
| | **`test_reconstruct_without_overlap`** | 全 19 篇：按 `order` 拼接子块、按 `overlap_prefix_chars` 去重后，等于对应 block 序列规范化文本 | **FIX-6 / P12** |
| `test_sentence.py` | `test_abbrev_guard` / `test_decimal` / `test_url` / `test_cjk` / `test_latex` | 见 §5.4 | G2 |
| | **`test_balanced_paren_not_split`** | `(Ferrucci (2012); Moldovan et al. (2003), inter alia)` 不被切开 | **FIX-14** |
| | **`test_sentence_reconstruct`** | `"".join(split_sentences(t))` 规范化后 == `t` | **FIX-14** |
| `test_evidence.py` | **`test_bibliographic_field_rejected`** | `paper.doi` 的注记文本 → `is_quotable=False` | **FIX-3** |
| | **`test_table_evidence_uses_cell_locator`** | 表格行证据 → `table_cell` 非空，R1b 通过 | **FIX-3/11** |
| | **`test_uncitable_note_filtered`** | `"无"`、`"未检索到本文自身的 DOI 字符串"` → 拒 | **FIX-3** |
| `test_extraction_seed.py` | **`test_only_first_proposed_is_proposes`** | P001 → `PROPOSES` 恰好 1 条，源为 `M001` | **FIX-1** |
| | **`test_second_proposed_becomes_uses`** | `proposed[1:]` → `USES` | **FIX-1** |
| | **`test_no_applied_to_from_a_channel`** | A 通道在 `policy: evidence_coupled` 下产出的 `APPLIED_TO` 全部带耦合证据；`policy: off` 时为 0 条 | **FIX-2** |
| | `test_applied_to_is_method_to_task` | 端点类型 = Method→Task | C-6 |
| | `test_evidence_not_substring_rejected` | 编造 quote → 拒绝 + review | C9 |
| `test_extraction_cites.py` | `test_entry_parse_2019a` | 后缀识别 | §6.2 |
| | `test_multi_citation_split` | `(A, 2019; B, 2020)` → 2 条 | 规范六.6 |
| | **`test_nested_paren_citation`** | `(Ferrucci (2012); Moldovan et al. (2003), inter alia)` → 2 条 | §6.2 |
| | `test_ambiguous_no_suffix` | 同名同年无后缀 → `citation_matching` | §6.2 |
| | `test_cites_needs_two_evidence` | 缺参考条目段 → R7 拒 | R7 |
| `test_extraction_llm_mock.py` | `test_mock_pipeline_end_to_end` | 替身走通全链 | §6.3 |
| | `test_broken_json_retry` | 坏 JSON → 重试 → 放弃记失败 | §6.3 |
| | `test_quote_outside_batch_dropped` | quote 不在批内 → 丢弃 | C9 |
| | **`test_applied_to_requires_both_names_in_quote`** | 只含一端 → R12 拒 | **FIX-2** |
| `test_validators.py` | R1–R12 每条正反各一 | 见 §6.5 | — |
| `test_merge.py` | `test_seed_wins_on_conflict` | 种子 USES 覆盖 LLM PROPOSES | FIX-1 |
| | `test_role_differs_keep_both` | 同对异 role 保留两条 | §6.4 |
| `test_extraction_idempotent.py` | `test_rerun_no_new_ids` | 二次运行 created=0 | P6 |
| | **`test_id_registry_stable`** | 修改批次顺序后重跑，既有实体 ID 不变 | §4.2 |
| `test_search_parent.py` | **`test_matched_keeps_child_content`** | `Matched.child.content` 未被父块替换 | **FIX-4** |
| | **`test_parent_dedup`** | 同父块多个子块命中 → 只带一份上下文 | **FIX-4** |
| `test_p001_shadow.py` | **`test_shadow_does_not_overwrite`** | 跑 shadow 后 `P001_graph.json` 字节不变 | **FIX-7** |
| | **`test_shadow_proposes_matches_baseline`** | shadow `PROPOSES` 集合 == 基线 | **FIX-7/FIX-1** |
| `test_paths_version.py` | **`test_active_dir_switch`** | 改 `ACTIVE` 即切换目录，无删除 | **FIX-8** |

### 9.2 回归保护

| 项 | 要求 |
| --- | --- |
| 现有 31 项 | 全绿。`test_chunking.py` 中断言 heading 成块/字符边界的用例属**预期修订**，逐条注明理由 |
| `test_schemas.py` | `BlockType` 扩枚举后仍通过（已核实无长度断言） |
| `test_pipeline.py` | `build_runtime()` 行为不变；`Matched` 接入后 `citations` 仍为子块 ID |
| 冒烟 | 5 个脚本退出码 0 |

### 9.3 里程碑验收门槛（FIX-12：抽样 P/R 替代单一错误率）

1. `pytest` 全绿，且 §9.1 新增用例全过。
2. **Chunking 质量**：
   - `table` 捕获 **164/164**；`table_caption` ≥152；
   - 19/19 篇通过「去重叠可重建」；
   - 100% 子块有父块。
3. **抽取质量（分层抽样，P002）**：

   从 P002 产物中分层抽 **实体 15 + 关系 15 = 30 条**（每类型至少 2 条），人工判定：

   | 指标 | 定义 | 阈值 |
   | --- | --- | --- |
   | Entity Precision | 抽样实体中正确占比 | ≥ 0.85（Wilson 95% 下界 ≥ 0.70） |
   | Relation Precision | 抽样关系中正确占比 | ≥ 0.80（下界 ≥ 0.62） |
   | Evidence Accuracy | 抽样中证据真实且支持该关系占比 | ≥ 0.85 |
   | PROPOSES/USES 判别正确率 | 两者混淆率 | ≤ 10% |

   目标值仅为门槛；实际值必须连同置信区间一起写入 `_reports`，**不得只报点估计**。
4. **P001 Shadow**：CITES IoU ≥0.8；`PROPOSES` 完全一致；`APPLIED_TO` recall ≥0.6；R1 通过率 ≥0.95。
5. 全量产物 R1–R12 无 error 级未决项；`extraction_summary.status` 全部可解释（`PARTIAL` 须给出原因）。
6. 二次运行 `entities_created=0`、`relations_created=0`，且既有 ID 不变。
7. P001 直通产物与人工基线**逐字节一致**（除 `extraction_version`）。

---

## 10. 实施计划

| 里程碑 | 内容 | 产出 | 验收 | 复杂度 |
| --- | --- | --- | --- | --- |
| **M0** 契约与证据基础 | `evidence.py`/`graph_exchange.py`/schema 扩展、`normalize_for_match`、**证据白名单与 `is_quotable`**、**ID 登记表**、**版本化目录 `active_dir`** | 模型 + 映射 + 单测 | 对 `P001_graph.json` 做 `to_internal`→`from_internal` 往返无损；`is_quotable` 拒掉实测 79 条书目注记；`ACTIVE` 切换可用 | 中 |
| **M1** Chunking v3 | `table_parser`（含 `table_cells`）、`parser` 重构（含 `section_instance_id`）、`splitter`/`packer`（含 `overlap_prefix_chars`）、`indexing`、配置、全量重切 | `data/chunks/v3/*` + `v1` 快照 + `build_report.json` | §5.11 全部阈值；**164/164 表格**；**19/19 可重建** | 高 |
| **M2** 校验器 | R1–R12 + `ValidationReport` | 校验器 + 单测 | 对 P001 人工产物运行 0 error（证明口径对齐）；R1b 能通过表格证据 | 中 |
| **M3** 确定性通道 + Shadow | `seed_channel`+`cites_channel`+`runner(--skip-llm)` + **Shadow 对照** | 19 篇骨架图谱 + `_shadow/P001_auto.json` + `P001_shadow_eval.json` | 19 篇全产出；§9.3-4 四项指标达标 | 高 |
| **M4** 检索衔接（**必做，非可选**） | `filter_indexable` 接入索引、`expand_to_parents`、`Matched`、`prompt_builder` 双段渲染 | 过滤后索引 + 父块上下文检索 | `test_search_parent.py` 全过；`hybrid` 与 `hybrid_kg` 均能返回带父块上下文的结果；`citations` 仍为子块 ID | 中 |
| **M5** LLM 通道 | `llm_channel`+`prompts`+缓存键+`PARTIAL` 状态 → P002 试跑 → 全量 18 篇 | 18 篇补全产物 | P002 分层抽样达 §9.3-3；批失败率 ≤2% | 高 |
| **M6** 合并交付 + 图谱导入 | `merge`+终校验+平铺产物+`build_graph`+review 汇总+`ACTIVE` 切换 | 全套产物 | §9.3 全部达成；`storage` 索引可重建 | 中 |

**依赖**：M0 → M1 → M2 → M3 → M5 → M6；**M4 只依赖 M1**，可与 M2/M3 并行。M3 与 M5 之间可穿插人工复核 `review_items`。

---

## 11. 成本估算（通道 B）

| 项 | 估算 | 备注 |
| --- | --- | --- |
| 批次数 | 约 130 万字符 ÷ 4000 ≈ **320–350** | 附录按建议字段过滤后更少 |
| 单批输入 | 3.5–4.5k token | 系统提示 ~1.5k + few-shot ~0.8k + 批文本 ~1.2k |
| 总输入 | 120–140 万 token | — |
| 总输出 | 20–30 万 token | 每批 0.5–1k |
| 费用 | GLM-4.7-Flash 属低价/免费档，预估**个位数人民币** | 以智谱当期计费为准；M5 先跑 P002 单篇实测 |
| 时长 | 串行 + 0.5s 限速 ≈ **30–60 分钟** | 已计重试 |

通道 A/C 与 Chunking 全部本地计算，零 API 成本。

---

## 12. 风险与对策

| 编号 | 风险 | 影响 | 对策 |
| --- | --- | --- | --- |
| RF1 | 复杂表格展开失真（P001 表 2 有 11 列交错） | 数据错位、证据不匹配 | `table_cells` 保留来源坐标；失败降级不丢弃；`table_shape` 入报告；单测锁死最难样例 |
| RF2 | `chunk_id` 位移使历史索引失效 | 旧快照不可用 | 版本化目录 + `id_map_v1_to_v3.json`；跨版本对齐用 `content_hash`/`chunk_uid` |
| RF3 | LLM 编造证据 | 图谱污染 | R1 机械拦截 + R12 双端共现 + 温度 0.0 + few-shot 强化「原样复制」 |
| RF4 | 综述 CITES 爆炸（573 条） | review 泛滥 | 四类覆盖统计 + 规则通道照跑 + 禁跨章节长上下文 |
| RF5 | 种子 JSON 与 Markdown 冲突 | 关系语义错 | A 通道强制 R1 + R11；冲突项 `source_conflict`；种子优先**仅适用于通道间冲突** |
| RF6 | 端点类型写错（如 `APPLIED_TO` 反向） | 校验全错 | R2 矩阵校验 + 单测锁死 |
| RF7 | 无 API key 导致误判为完成 | 结论不可信 | `status=PARTIAL` + 导入时打印计数（FIX-13） |
| RF8 | 索引块减少导致召回下降 | 答非所问 | M1 后跑 `run_evaluation.py` 对照；`index_filter` 可配置回退 |
| RF9 | 父块上下文撑爆 token | 生成失败 | `parent_max_chars=1800` + `max_children=6` + 按父块去重 |
| RF10 | 门禁误用 | 违反项目约束 | `runner` 复用 `formal_processing_allowed()`；`--skip-llm`/`--paper` 均不绕过 |
| RF11 | **PROPOSES 泛滥** | 语义失真、基线校准误判 | FIX-1 规则 + R4 唯一性检查 + `test_only_first_proposed_is_proposes` 锁死 |
| RF12 | **同名节跨实例合并父块** | 上下文串味 | FIX-5 `section_instance_id` + 单测 |
| RF13 | **表格证据被 R1 系统性误杀** | 实验数据类关系全丢 | R1b 单元格定位路径 + `test_table_evidence_uses_cell_locator` |

**回滚（FIX-8：不删产物）**

| 场景 | 操作 |
| --- | --- |
| Chunking 退回旧版 | `set_active("chunks", "v1")` |
| 图谱退回旧版 | `set_active("graph", "v1")` |
| 索引退回旧版 | `set_active("indexes", "v1")` |
| 表格解析退回 | `chunking.table.enabled: false`（HTML 表并入段落） |
| 父块上下文退回 | `retrieval.parent_context.enabled: false`（`Matched.parent=None`） |
| 字符滑窗退回 | `chunking.split_mode: char` |

代码保留 `_windows` 与旧 `split_text` 不删。

---

## 附录 A：逐篇语料统计（实测）

| Paper | 字符量 | 参考文献条目 | 备注 |
| --- | --- | --- | --- |
| P001 DPR | 60,895 | 48 | 有人工 graph 基线（79/81/6） |
| P002 RAG | 73,626 | 68 | M5 试跑首选；独立抽样集 |
| P003 GraphRAG | 97,282 | 79 | |
| P004 HippoRAG | 111,463 | 100 | |
| P005 KG2RAG | 55,435 | 50 | |
| P006 REALM | 54,255 | 42 | |
| P007 SelfRAG | 111,898 | 53 | |
| **P008** GraphRAG 综述 | **363,671** | **573** | 特殊策略；最长 section 124,845 |
| P009 FiD | 26,494 | 34 | 最短 |
| P010 Atlas | 145,035 | 93 | |
| P011 GRetriever | 104,934 | 57 | |
| P012 STARK | 90,989 | 62 | |
| P013 ARES | 67,491 | 49 | |
| P014 EarlyFusion | 49,203 | 50 | |
| P015 PullNet | 47,925 | 46 | |
| P016 KGAlignment | 42,063 | 70 | |
| **P017** 综述(2026) | 180,527 | **246** | 特殊策略 |
| P018 CRAG | 79,190 | 39 | |
| P019 QAGNN | 54,433 | 58 | |
| **合计** | **1,816,809** | **1,817** | 字符为文件字符数；正文内容字符和 1,800,872 |

## 附录 B：正文引用样式（实摘）

| 样式 | 示例 | 处理 |
| --- | --- | --- |
| 标准括号 | `(Voorhees, 1999)` | 直接匹配 |
| **嵌套括号** | `(Ferrucci (2012); Moldovan et al. (2003), inter alia)` | 括号平衡扫描（实测全库 6 处） |
| 多引用同括号 | `(Lee et al., 2019; Kwiatkowski et al., 2019)` | 按 `;` 拆分 |
| 行内式 | `BERT pretrained model (Devlin et al., 2019)` | 第二条模式 |
| 同年后缀 | `… 2019a. …` / `… 2019b. …` | 后缀区分 |

## 附录 C：HTML 表格最难样例（P001 表 2）

```html
<table><tr><td>Training</td><td rowspan="2">Retriever</td><td colspan="6">Top-20</td></tr>
<tr><td></td><td>NQ</td><td>TriviaQA</td><td>WQ</td><td>TREC</td><td>SQuAD</td>
<td>NQ</td><td>TriviaQA</td><td>WQ</td><td>TREC</td><td>SQuAD</td></tr>…
```

首行 3 个单元格经 `colspan=6` 展开占 8 列，第二行 11 个单元格，且第 2 格 `rowspan=2` 需贯穿。**这是单测固定输入**。

## 附录 D：证据定位示例（三种表示形式）

| 情形 | `representation` | 定位字段 | R1 分支 |
| --- | --- | --- | --- |
| 正文句 | `raw_md` | `block_id` + `quote_anchor` + `chunk_ids` | R1a |
| 表格行（`Natural Questions 79,168 58,880`） | `table_markdown` | `block_id` + `table_cell{row,col}` | R1b |
| 表格单元格原 HTML | `table_html` | `block_id` + `table_cell{origin_row,origin_col}` | R1b（比对单元格原文） |
| 书目注记（`文本中 'doi' 出现次数为 0`） | — | — | `is_quotable=False`，直接拒 |

## 附录 E：LLM 抽取 Prompt（`extract-v1`）

**System**

```text
你是科研文献信息抽取器。你只从给定章节文本中抽取显式陈述的信息，输出严格 JSON。

铁律：
1. evidence_text 必须从输入文本中逐字复制连续片段（8–300 字符），禁止改写、拼接、补全。
2. PROPOSES 仅当原文明确表明该方法由本文提出、设计或作为主要贡献引入（We propose/introduce/develop/present a novel…）。
   采用已有模型、算法、工具、损失函数、作为基线或组件，一律 USES。不确定则不建关系，写入 review_items。
   一篇论文通常只有一个核心贡献方法；其余方法即使由本文呈现，也应为 USES。
3. USES 必须给出 role，取值：baseline_retrieval / backbone_model / indexing_tool / negative_sampling /
   data_preprocessing / experimental_baseline / ablation_component / fusion_component / other
4. APPLIED_TO 的起点是 Method，终点是 Task，且两者名称必须同时出现在同一条 evidence_text 中。
5. 相关工作仅提及的方法不建 USES；数据集/指标必须实际用于实验/评价才建关系。
6. 实体类型只能是 Method / Task / Dataset / Metric（Paper 与 Author 由系统生成）。
7. Method 必须给 method_category，Metric 必须给 metric_category。
8. 不确信息写入 review_items，不得硬造。
9. 只输出一个 JSON 对象，无 Markdown 围栏、无解释。

输出格式：
{"entities":[{"temp_id":"e1","entity_type":"Method","canonical_name":"…","method_category":"…",
  "aliases":[],"description":"…","evidence":[{"quote":"…","source_location":"…"}]}],
 "relations":[{"source":"SELF","relation_type":"USES","target":"e1","role":"indexing_tool",
  "evidence":[{"quote":"…"}]}],
 "review_items":[]}
```

**User**

```text
论文：{paper_title}（{paper_id}）
章节：{section_path}
块映射：{block_id → chunk_id}
文本：
---
{batch_text}
---
```

## 附录 F：字段映射快查（FIX-1、FIX-2 已同步）

| extraction 源 | 实体 | 关系 | 方向 |
| --- | --- | --- | --- |
| `paper.title.value` | `Pxxx_PAPER` | — | — |
| `paper.authors[].name` | `Pxxx_A0nn` | AUTHORED_BY | Paper→Author |
| `paper.method.proposed[0].name` | `Pxxx_M0nn` | **PROPOSES**（`role=proposed_contribution`） | Paper→Method |
| `paper.method.proposed[1:].name` | `Pxxx_M0nn` | **USES** | Paper→Method |
| `paper.method.used_not_proposed[].name` | `Pxxx_M0nn` | USES | Paper→Method |
| `paper.task[].text` | `Pxxx_T0nn` | **不建边**（APPLIED_TO 由 B 通道或 R12 耦合产出） | — |
| `paper.datasets[].name` | `Pxxx_D0nn` | USES_DATASET | Paper→Dataset |
| `paper.metrics[].name` | `Pxxx_MET0nn` | EVALUATES_WITH | Paper→Metric |
| `reference_entry` + 正文引用 | `Pxxx_CITEDnnn` | CITES | Paper→Paper |
| `paper.venue/doi/year/arxiv_id` | — | — | **仅入 attributes，不作证据** |
| LLM：Method/Task/Dataset/Metric | `Pxxx_*` | 前五类 + APPLIED_TO | SELF→实体 |

## 附录 G：与现有代码对接核对

| 现有位置 | 现状 | 本设计要求 |
| --- | --- | --- |
| `builder.py:29–32` | `FORMAL_REVIEW_STATUSES` 门禁 | 不变 |
| `builder.py:44–45` | `parse_document` + `split_text` | → `parse_document` → `pack_children`/`pack_parents` |
| `splitter.py:8–22` | `_windows` 字符滑窗 | 保留为兜底；新增句子切分 |
| `splitter.py:51` | `chunk_id` **篇内 `c0001`** | **改**为 `{paper_id}:c{seq}` + `metadata.legacy_chunk_id`（FIX-9） |
| `parser.py:120` | 仅 `\|` 判定表格 | 增 HTML `<table>` 捕获（G1） |
| `parser.py:13` | `_CAPTION` 不含 Table | 增 `Table N:`（G3） |
| `chunk.py:10–17` | 7 个 `BlockType` | **扩** `TABLE_CAPTION`、`REFERENCE_ENTRY`，旧值不动 |
| `entity.py` | 4 字段 | 加 `description`/`attributes`/`evidence` |
| `relation.py:31` | `evidence: str` 必填 | 保留；新增 `evidence_detail`/`role`/`confidence` |
| `relation.py:23` | `METHOD_ROLE_TYPES` | 用于 R4 审查 |
| `relation_processor.py:18` | `len(evidence) < 8` 拒 | 复用（与 `is_quotable` 的 8 字符下限一致） |
| `relation_processor.py:22` | CITES `<12` 拒 | CITES 用整条条目文本，天然满足 |
| `graph_builder.py:40` | 同 id 异证据则拒 | `relation_id` 按规范顺序编号，多证据合并进 `evidence_detail` |
| `entity_processor.py:9` | 不按相似度合并 | 遵守；跨文献合并不在本阶段 |
| `neo4j_client.py:33` | `mock:` 判内存 | 不变 |
| `neo4j_client.py:123–146` | `model_validate(row)` | 新字段有默认值，不报错（已核对） |
| `qa_pipeline.py:111–134` | 只建 Paper | M6 改为读产物，保留降级 |
| `qa_pipeline.py:148` | `build_chunks(papers, active)` | 兼容要求（§7.1） |
| `qa_pipeline._retrieve` | 返回 `list[Chunk]` | **改**为 `list[Matched]`，含 `child`+`parent`（FIX-4） |
| `paths.py:11–22` | 已有 `CHUNKS_DIR`/`GRAPH_DIR` | 新增 `active_dir()`/`set_active()`（FIX-8） |
| `validation.py:18` | `CorpusReport` docstring 仍写「只统计 PASS」 | 顺手更正文档串 |
| `config.yaml:39–41` | chunk v1 两参数 | 保留 + 新增 v3 段与 `retrieval`/`extraction` 段 |

## 附录 H：验收自查清单（交付前逐项打勾）

| # | 检查项 | 对应 |
| --- | --- | --- |
| 1 | 164 个 `<table>` 全部产出 `table` 块，0 静默丢失 | FIX-15 |
| 2 | 19/19 篇子块去重叠后可重建原文 | FIX-6 |
| 3 | 每个子块有 `overlap_prefix_chars` 与有效 `parent_id` | FIX-6/4 |
| 4 | 正文与附录同名节产生不同 `section_instance_id` | FIX-5 |
| 5 | 每篇 `PROPOSES` 边数 = 1（除有 `review_items` 说明的例外） | FIX-1 |
| 6 | A 通道未产出无证据耦合的 `APPLIED_TO` | FIX-2 |
| 7 | 无一条证据来自 `venue`/`doi`/`year`/`arxiv_id` | FIX-3 |
| 8 | 表格证据带 `table_cell` 且 R1b 通过 | FIX-3/11 |
| 9 | `Matched.child.content` 未被父块覆盖，`citations` 指向子块 | FIX-4 |
| 10 | P001 shadow 产物不覆盖最终产物，对照指标达标 | FIX-7 |
| 11 | 回滚只改 `ACTIVE`，未删除任何版本目录 | FIX-8 |
| 12 | `chunk_id` 为 v3 格式，`legacy_chunk_id`/`id_map` 齐备 | FIX-9 |
| 13 | R5/R10 修正一律留 `review_items` + `auto_fixed` | FIX-10 |
| 14 | 无 key 时 `status=PARTIAL` 且导入时打印 | FIX-13 |
| 15 | 抽样 P/R 报告含 Wilson 区间，非点估计 | FIX-12 |

---

## 交付说明

本文件为设计规格，**未改动任何源码**。实现顺序按 §10：M0 → M1 → M2 → M3 →（M4 可并行）→ M5 → M6。每里程碑完成后将实测值回填 §1.3、§5.11 与 §9.3，形成版本间可比对记录。

相对 v2.0 的处理原则：**架构不动，只修会产出错误数据的条款**。15 项修订全部有实测支撑（见 §0.2 与 §1.4/§1.5）；8 项提案明确不采纳并给出依据（见 §0.4），避免后续反复。
