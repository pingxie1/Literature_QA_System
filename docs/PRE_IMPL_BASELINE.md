# 实施前基线（P-1 / S1）

记录时间：2026-12-14　环境：`E:/anaconda/python.exe`（pydantic 2.10.3）

## 基线快照

| 项 | 值 |
| --- | --- |
| pytest | **31 passed** |
| `check_corpus.py` | exit 0，19 篇 admissible |
| `build_chunks.py` | exit 0，**7902** 块 |
| `build_vector_index.py` | exit 0，7902 条 |
| `build_knowledge_graph.py` | exit 0，19 个 Paper 节点、0 关系 |
| `run_evaluation.py` | exit 0 |
| 整包快照 | `D:/毕设/Literature_QA_System_pre_v3.zip`（3106 KB） |

v3 的任何指标都要与本表对比，用于区分「新引入的错」与「本来就如此」。

## S3 实测（证据可引用性）

`scripts/audit_evidence.py` 输出：

```
证据总数        1043
可引用          961
被拒            82
  - denied_field          82
  · 书目字段明细
      paper.year                  19
      paper.venue                 19
      paper.doi                   19
      paper.arxiv_id              19
      paper.arxiv_version          6
未知字段放行    0
正文可定位      948/961 (98.6%)
```

结论：
- FINAL 预估「79 条书目注记」，实测 **82 条**（多出 `arxiv_version` 6 条），全部由字段黑名单拦截。
- 文本形态兜底（`proofreading_note`）**未触发**——这些注记全部落在书目字段下，字段拦截已足够。模式保留作第二道防线。
- 961 条可引用证据中 13 条无法在 `*_clean.md` 定位（1.4%），属表格行与跨页断句，留给 M3 的 R1b 处理。

## S8 实测（HTML 表格解析）

| 项 | 结果 |
| --- | --- |
| 全库 `<table>` | **164**，全部产出非空网格 |
| `ok=True` | 163 |
| 降级 | **1**（P001 表 2，`colspan=6` 与实际 10 列不符，补空串 + warning，未丢表） |
| 最大形状 | 15 列 × 64 行 |
| lxml / stdlib | 网格完全一致（`test_lxml_and_stdlib_agree`） |
| 路径 | 164 张全部走 lxml（Anaconda 5.3.0）；stdlib 路径由单测覆盖 |

## 当前测试规模

73 passed = 原 31 + `test_evidence.py` 8 + `test_table_parser.py` 10 + `test_chunking_v3.py` 11 + `test_sentence.py` 13。

## S9 实测（Parser v3）

| 块类型 | 数量 | FINAL 预估 | 判定 |
| --- | --- | --- | --- |
| `table` | **164** | 164 | ✅ 完全一致 |
| `table_caption` | **159** | ≥152 | ✅ |
| `figure_caption` | 88 | 82 | 略高：新正则额外识别 `图 N` 变体 |
| `reference_entry` | **1810** | ≈1817 | 少 7 条：跨行条目按空行合并，属实际条目数 |
| `formula` | 103 | 103 | ✅ |
| `heading` | 667 | 667（不入索引） | ✅ |
| `paragraph` | 2631 | — | — |

`page` 全为 `None`（19 篇 0 个页标记），符合 C8。`block_id` 为 `P001:B0001` 递增。

## S10 实测（句子切分）

- 2631 段落 → **7736 句**，平均 2.9 句/段
- 超 600 字符的单句 15 条（打包时回落到字符窗口）
- 13 项单测含「拼接 == 原文」逐篇校验

## 切块与索引的连带变化（重要，需重定 S12 阈值）

Parser 修好表格后，原先被 HTML 表格撑大的段落消失，块数不升反降：

| 指标 | 基线 | Parser v3 后 | FINAL §5.11 预估 |
| --- | --- | --- | --- |
| 切块总数 | 7902 | **6952** | 8000–8700 |
| 其中 paragraph | 5200 | **3961** | 5600–6200 |
| 索引可用块 | 7902 | **4372**（剔除 heading 667 / reference_entry 1810 / formula 103） | 6000–6800 |
| 索引降幅 | — | **−44.7%** | 14–24% |

原因：FINAL 的估算假设段落长度不变，但 164 张表格原先是混在段落里的 HTML 文本（单表可达 2KB），
拆出来后段落变短、窗口数减少。**这是 G1 修复的正常结果，不是缺陷**。S12 全量验收阈值需按此重定基线。

## 顺带修掉的一个索引缺陷

`build_vector_index.py` 原先只覆盖同 `chunk_id` 的向量，不清理已消失的 id。切块数从 7902 降到 6952 后，
旧索引会残留 950 条幽灵条目并继续参与检索。已在写入前按论文 `delete_by_paper_id` 清退。

---

## S11 / S12 实测（切块 v3，2026-12-14）

命令：

```bash
E:/anaconda/python.exe scripts/build_chunks.py --paper P001 --version v3   # 单篇先行
E:/anaconda/python.exe scripts/build_chunks.py --version v3                # 全量
E:/anaconda/python.exe scripts/build_vector_index.py --version v3
```

### 实测值

| 指标 | FINAL §5.11 预估 | v3 实测 | 判定 |
| --- | --- | --- | --- |
| 子块（不含引用条目） | 8000–8700 | **4613** | 重定基线 |
| 引用条目 | — | **1810** | 独立计数 |
| 子块 + 引用 | — | **6423** | 与 6952 同一口径 |
| 父块 | 1650–2100 | **1372** | 重定基线 |
| 进索引块 | 6000–6800 | **4412** | 重定基线 |
| 表格块 | 164 | **164**（切成 358 个子块） | ✅ |
| `table_caption` | ≥152 | **165** | ✅ |
| `figure_caption` | — | 93 | — |
| `heading` 子块 | 0 | **0** | ✅ |
| 无父块子块 | 0 | **0** | ✅ |
| `chunk.page` 非 null | 0 | **0** | ✅ |
| 19 篇去重叠可重建 | 19/19 | **19/19，0 失败 0 字节偏差** | ✅ |
| `hard_split` | <2% | **37 / 4613 = 0.80%** | ✅ |

长度分布：子块 p50 383 / p90 553 / max 849（单表行）；
父块 p50 1282 / p90 1578 / max 1806（唯一超 1800 的父块由单子块 > 上限导致，规则允许）。

### 为什么子块数只有预估的 6 成

1. **口径差**：预估把 heading 与 reference_entry 也算进「子块」，v3 明确 `level=child` 才算，
   1810 条引用条目独立成 `:r` 编号、667 条标题不成块。
2. **长度差**：FINAL 用「段落中位 214、child_target 400」推 1.8M/400≈4500，但预估表填了 8000–8700，
   两处自相矛盾。实测均值 334.8（短块不再跨块合并），与 4500 量级 + 表格/题注切分吻合。
3. **判定**：4613 是「按设计算法跑出来的数」，不是缺陷。**工作阈值改为**：
   子块 4400–4800、父块 1300–1450、进索引 4200–4600。

### 本次顺带修掉的 3 个真缺陷

| 缺陷 | 症状 | 修法 |
| --- | --- | --- |
| `Chunk` 校验器 `strip()` | 块边界空格被吞，重建差 1 字符，35/100 块失败 | `content` 只校验非空、不改写 |
| 表头重复无长度门槛 | 首行本身是超宽数据行时，重复表头把分片从 600 撑到 2211 | 表头 >200 字符则不重复 |
| 极短残渣进索引 | `..`、`NER:` 这类 2–4 字符块占用检索位 | 保留原文（可重建），`indexable=False` |

### 唯一已知降级

`P001` 第 2 张表：`colspan=6` 与 10 列数据冲突，网格补齐后记 `ok=false`，
`build_report.json` 中留 `warnings`，不猜列对齐。

---

## S13.5 补洞（2026-12-14，进 S14 前的把关）

### 1. `chunk_uid` 修 G15 碰撞

- 旧：`paper_id + content_hash[:12]` → **84 条撞车**（同名节重复句、重复表头）
- 新：`sha1(paper_id|zone|section_instance_id|block_id|row_range|normalize(content))[:16]`
- 表格分片补 `row_range`（`0-3` 这类行区间）；未切分表为 `""`
- 实测：6423 块 → **6423 个唯一 uid，0 碰撞**；新增回归测试 `test_chunk_uid_unique_across_corpus`

### 2. 收敛真相源

- `data/chunks/chunks.json`（v1 快照 6952 条）移入 `data/chunks/v1_legacy/`，任何脚本不再读取
- 新增 `src/chunking/store.py`：`active_version()` / `load_artifacts()` / `check_artifacts()`
- `build_report.json` 新增 `chunking_config`（全量切块参数）与 `corpus_fingerprint`（19 篇正文 sha1）
- `build_vector_index.py` 改为**读 ACTIVE 产物**建索引；参数或语料指纹不一致 → `exit=3` 并打印差异
- `qa_pipeline.build_runtime()` 同样优先读产物，产物不可用才回落现场重算

### 3. 证据定位器 `src/extraction/locator.py`

`locate_quote(quote, blocks, children) -> Location`，四种模式：`block` / `join` / `table_cell` / `none`。

关键口径：

- 正文证据在**块**里判子串（块比子块大），命中后映射成多个 `chunk_ids`；跨子块边界不算错误
- 表格证据**禁止**子串判定：清洗 `<td>` 后按行算 token 覆盖率（≥0.6，含数字的引用该行必须有数字）
- 未命中给 `near_miss.ratio`，用于区分「截断补标点」「改写」「原文不存在」

实测 961 条白名单证据：

| 结果 | 条数 |
| --- | --- |
| `block` | 922 |
| `table_cell` | 17 |
| 未命中（`title`，书目字段） | 17 |
| 未命中（截断：P005 `125/126`、P019 `103/105`） | 2 |
| 未命中（尾部改写：P007 `142/166`） | 1 |
| 未命中（概括性表述：P007 ×2） | 2 |

定位率 **97.7%（939/961）**；剔除书目 title 后 **99.5%**。
剩下的 5 条是**数据层面的证据保真问题**，S14 的 R1a 应当报出来，不得放宽校验器掩盖。

### 4. 契约落文档

`docs/INTERFACES.md` 增补：产物布局、`chunk_id`/`content_hash`/`chunk_uid` 语义、`locate_quote` 返回结构、
`quote→evidence_text` 字段映射、`page → page_inferred` 口径、上述实测基线。

### 当前状态

- `pytest` **90 passed**（新增 `tests/test_locator.py` 8 项 + packer uid 1 项）
- 5 个脚本 `exit=0`；索引 4412 条；`build_report` 记录参数与指纹

---

## S14 校验器 R1–R12（2026-12-14）

产物：`src/extraction/validators.py`（`validate_doc(doc, ctx=None, profile=None)`）。
测试：`tests/test_validators.py`，33 项（R1–R12 每条正反各一 + 基线锁死）。

### S15 判据实测

| 项 | 结果 |
| --- | --- |
| P001 人工产物 | **error=0，warning=5**，`failed_rules=[]` |
| 证据定位 | 323 条全部命中：`block` 312 / `table_cell` 10 / `title` 1 / `none` **0** |
| 实体 / 关系 | 79→79 / 81→81（无拒项） |
| `review_items` | 6 → 11（新增 5 条 `uncertain_relation`，全部来自 R12） |
| 入参可变性 | `validate_doc` 不修改入参，修正只落 `patched_doc` |

### 两处必须记录的判定

#### ① R12 分档（对 FINAL §6.5 的实质修订）

FINAL 原文：「`APPLIED_TO`/`USES_DATASET`/`EVALUATES_WITH` 的证据文本必须同时包含两端实体名」。

**按字面实测：P001 人工基线 15/15 全灭**（APPLIED_TO 0/5、USES_DATASET 0/6、EVALUATES_WITH 0/4）。
原因有两层，都不是数据脏：

1. **`Paper` 端结构上不可见**。`USES_DATASET`/`EVALUATES_WITH` 起点都是 Paper，
   论文不会在自己的正文里写自己的标题。要求其共现 = 让这两类关系永远无法通过。
2. **`APPLIED_TO` 的 Task 名不出现**。20 条证据里 Task 名一次都没出现（如 R020 的证据是
   「DPR-based models outperform ... on four out of the five datasets」，Task 是
   「Open-Domain Extractive Question Answering」）。人工是按 section 位置与语义判的。

回查 FIX-2 的 `coupled_applied_to`，原文是「**在 method 证据所在 block 的 ±window 内，找同时
覆盖 method 名与 task 关键词的句子**；未命中 → **不建边**」——这是**建边约束**（先找句再建边），
从未声称是「对人工产物的验收约束」。R12 把它误用成验收规则，才会与 S15 判据互斥。

**定案**：

| profile | 判据 | 失败处理 |
| --- | --- | --- |
| `auto`（A/B/C 通道产物） | 全部非 Paper 端必须**独立**共现 | error，拒边 |
| `manual`（人工产物，无通道标记） | 同上 | warning + `review_items(uncertain_relation)`，**保留**关系 |

`Paper` 端一律豁免（`COUPLING_EXEMPT_TYPES`）。两个 profile 的差异有测试锁死：
同一份 P001 产物按 `auto` 跑会拒 5 条边，按 `manual` 跑 0 error。

#### ② 名称共现必须用「区间独立」，不能用子串

P001 的 `P001_M001` 叫 `Dense Passage Retrieval`，`P001_T001` 叫 `Passage Retrieval`——
**Task 名是 Method 名的子串**。裸子串判定会让「只提了方法」被算成「任务也出现了」，R12 形同虚设。

改为区间法（`mentioned_independently`）：某端点的匹配区间若被另一端点的区间**严格包含**，
不算独立提及。实测效果：R019（Task 被 Method 包住）仍报，R022（section 标题
「5 Experiments: **Passage Retrieval**」里独立出现）放行。

#### ③ 缩写必须词边界匹配

`EM` 会命中 `system`、`STEM` 会命中 `the system`。规则：名字含大写字母或归一化后 <4 字符
一律走 `(?<![a-z0-9])…(?![a-z0-9])`；纯小写长名才用子串。

### R1 的三条实现口径

1. **正文证据在块级判子串**（块比子块大），命中后回填 `block_id`/`chunk_ids`/`parent_id`/
   `quote_anchor`。跨子块边界不算错。
2. **表格证据禁止子串**，走 `locate_quote` 的 `table_cell` 分支；声明 `representation=table_*`
   却拿不到坐标 → `table_cell_missing`（error）。
3. **题名类证据比对元数据**（`section`/`source_location` 属 标题类，或 `source_field=paper.title`），
   不与正文比对——题名本就不在正文里（FIX-3 的 17 条书目 title 就是这个坑）。

未命中按 `near_miss.ratio` 分三档写 `code`：`truncated_quote`（≥0.95，截断补标点）、
`paraphrased_quote`（0.6–0.95，改写）、`quote_not_found`（其余）。三者都判 error 并移除证据，
但原因分开，便于人工按类型处理。

### 已知的诚实缺口

- P001 的 5 条 R12 warning 是**真问题**：人工基线的 APPLIED_TO/EVALUATES_WITH 证据确实没覆盖
  任务名/指标名。S15 只要求 0 error，但这 5 条已写入 `review_items`，不藏。
- `truncated_quote` 判 error（不降级为 warning）：证据必须逐字可回溯，补过标点的句子原文不存在。
  P005（125/126）、P019（103/105）在 M3 之后会以该 code 报出。

### S14 收尾：把两类遗留问题处理掉（2026-12-14 追加）

上节留下两个「诚实缺口」，本轮处理结果如下。

#### A. 截断证据：从「报错丢弃」改为「机械修复」

`repair_truncated(quote, blocks, children)`：只在**被剥掉的字符全是标点/空白**时，
把证据修回原文精确片段；末尾差异是实词则判改写，不修。

| 证据 | 原长 | 修后 | 差异 | 结果 |
| --- | --- | --- | --- | --- |
| P005 `metrics` | 126 | 125 | 尾部多余 `.` | 修回 `…than LightRAG`，命中 `P005:B0180` |
| P019 `limitations` | 105 | 103 | 尾部多余 `).` | 修回 `…(except for double negation`，命中 `P019:B0093` |

修复记 `truncated_repaired`（**warning** + `auto_fixed=true`），证据**保留**；
修不了仍报 `truncated_quote`（error）并移除。理由是补标点属可逆机械差异，
直接丢弃会让 M3 无谓损失真证据，放任不管又违反「证据必须逐字可回溯」。

新增测试：`test_r1_truncated_quote_is_repaired_not_dropped`、
`test_r1_truncated_with_content_difference_is_not_repaired`。

#### B. R12 的 5 条 warning：给出根因与可执行建议

`_diagnose_coupling()` 对每条未覆盖边定根因：

| 根因 | 含义 | 修法 |
| --- | --- | --- |
| `evidence_choice` | 原文有同时覆盖两端的句子 | 直接给 `suggested_evidence`（含 `block_id`） |
| `naming_mismatch` | 端点名在全文**从未独立出现** | 补别名或改名，补证据无效 |
| `cross_sentence` | 两端各自出现但不同句 | R12 单句判据覆盖不到，需人工确认 |

P001 实测：

| 边 | 根因 | 建议 |
| --- | --- | --- |
| R019 | `evidence_choice` | `P001:B0086`「…DPR manages to outperform… a strong passage retrieval model」 |
| R023 | `evidence_choice`（`needs_section`） | `P001:B0053`「…and BM25+DPR, using a linear combination…」，需连 section「5 Experiments: Passage Retrieval」 |
| R020 | `cross_sentence` | 无 |
| R021 | `cross_sentence` | 无 |
| R033 | `naming_mismatch` | 「Index Build Time」全文 0 次 |

**换证据的有效性已实测**：把 R019/R023 的证据替换为建议句后重跑，warning 5→3、error 仍为 0。
剩下 3 条是人工判断项，机器不该代劳。

诊断候选有两道闸（都因为踩过坑才加）：
1. 排除表格/题注/作者栏/题名页——否则「章节标题恰好含两端名」会被当成证据
   （R020 一度建议到作者署名行 `P001:B0002`）
2. 句子本身至少覆盖一个端点（`covers_any`）——否则整段标题像证据

#### C. 顺带修掉的 3 个真 bug

| bug | 症状 | 修法 |
| --- | --- | --- |
| `_iter_evidence` 迭代原列表 | 遍历中移除证据会跳过下一条，连续坏证据漏检 | 迭代 `list()` 快照 |
| `_r5_enums` 迭代中删实体 | 非法 entity_type 会导致下一个实体被跳过 | `for entity in list(entities)` |
| R9 拒实体后未复查端点 | 关系端点悬空，R12 拿到空 dict 误诊 `naming_mismatch` | R9 之后补跑 `_r8_endpoints`，R12 对空端点防御 |

第三个是测试逼出来的：`cross_sentence` 用例原本断言失败，追下去才发现在 R9 就把 Task 实体删了。

### 当前状态

- `pytest` **131 passed**（`test_validators.py` 41 项）
- 5 个既有脚本 + `validate_graph.py` 全部 `exit=0`
- P001：error=0 / warning=5（2 条可机器解决且已验证，3 条需人工）
- 报告落盘 `data/graph/_reports/P001_validation.json`（含 `suggested_evidence`）

---

## S15.5 补洞（2026-12-14，进 S16 前的把关）

进 S16 前做了一次真实性体检，发现三处「按计划直接写会系统性出错」的口径缺口。

### A. 缺名称归一化层，S16 判据不可达

S16 判据是「`PROPOSES` 恰好 1 条且源为 `P001_M001`；`USES` 9 条」，但输入是：

| 输入 `name` | 图谱实体 | 差异 |
| --- | --- | --- |
| `DPR（Dense Passage Retriever）双编码器` | `Dense Passage Retrieval` | 中文括注 |
| `内积相似度 sim(q,p) = E_Q(q)^T E_P(p)` | 无 | 不是独立方法 |
| `in-batch negatives + 1 个 BM25 硬负例的训练目标` | `In-batch Negatives` + `BM25 Hard Negatives` | 一词拆二 |
| `FAISS 离线索引…` / `FAISS（HNSW 索引）` | `FAISS` | 两条并一 |
| `DPR + BERT Reader` / `联合训练检索器与 reader` | `DPR + BERT Reader` | 两条并一 |

不做对齐，A 通道会新建 13 个实体，`P001_M001` 这个源根本不可能出现。而「USES 9 条」
这个数字恰好等于**去重后 9 个唯一 target**——说明计划作者默认为存在这层对齐，正文却没写。

**落地**：`data/graph/aliases/P001.json`（人工可审）+ `src/extraction/alias.py`。
A 通道只查表不做相似度匹配；未命中进 `review_items`，不猜也不新建实体。

`AliasTable.check()` 七项自检，任何一项不过就拒绝建图：
目标实体存在、输入全覆盖、`raw_name` 逐字一致、无过期字段、`PROPOSES`/`USES` 不交叠、
目标类型为 `Method`、`expected` 计数一致。

### B. 基线有重复边，而校验器不查重

`P001_R013` / `P001_R014` 同为 `Paper --USES--> BM25`，R1–R12 没有任何唯一性规则。
后果：A 通道去重后产 9 条、基线 10 条，S18 的「与基线一致」会被误判。

**落地**：R13 重复边，**warning 级、不拒边**。不自动合并的理由有两条：
同一事实被两处证据支持时合并会丢证据；抽取层把方法拆成两实体时合并前要先确认实体该不该合。
基线这对已知瑕疵**未修**，R13 上线时唯一命中项就是它——如果做成 error 会把已验收的基线打成失败。

### C. 产物是 dict，`schemas.relation.Relation` 不是产物格式

`Relation` 定义 `source_id` / `target_id` / `evidence: str`，产物是
`source_entity_id` / `target_entity_id` / `evidence: list`。全项目只有 `validators.py`
读 `source_entity_id`，且**没有**把 `*_graph.json` 转成 `Relation` 的适配层
（`build_graph` 的调用方负责构造，生产侧尚未接入，只有测试在用）。

**落地**：类注释写明两者差异与「不许改字段名」；A 通道产 dict。没有删这个类——
它被 8 处引用，删了会连带 `graph_builder` / `neo4j_client` / 4 个测试。

### S15.5 实测

| 项 | 值 |
| --- | --- |
| alias 自检问题数 | **0** |
| 输入条目 → 实体 | 13 → 10（去重后） |
| `PROPOSES` / `USES` / `unmapped` | 1 / 9 / 1 |
| `pytest`（新增 alias 17 + R13 4） | **152 passed** |

### 附：一处**判据自相矛盾**，未修，需决策

S16 判据第 3 条写「`APPLIED_TO` recall ≥0.6（目标 3/5 起）」，但同一节的硬规则 2 写
「**A 通道不产 `APPLIED_TO`**」。两条直接冲突，A 通道的 APPLIED_TO recall 恒为 0。

合理解释是这条 recall 属于确定性通道（M3）的验收指标，被误抄进 S16。本次按硬规则 2
实现（不产 APPLIED_TO），该判据**未执行**，等 M3 落地时在那边验。

---

## S16 实测（A 种子通道，2026-12-14）

### 产物

`src/extraction/seed_channel.py` → `data/graph/_seed/P001_auto.json`（15.8 KB）。

| 指标 | 值 |
| --- | --- |
| 实体 | 11（Paper 1 + Method 10） |
| 关系 | 10（`PROPOSES` 1 + `USES` 9） |
| `APPLIED_TO` | **0**（按硬规则 2） |
| 证据被拒 | 0 |
| `unmapped` | 1（`内积相似度`，已留痕到 `review_items`） |
| `page` 非 null 的证据 | **0** |

### 送校验器（auto 档）

```
P001 profile=auto error=0 warning=0
evidence: block=23 join=0 table_cell=0 title=1 none=0 repaired=0
R1–R13 全部通过
```

23 条正文证据全部在块级命中，1 条标题证据走豁免。**没有任何 warning**，
说明 A 通道既不绕过校验，也不靠 warning 兜底。

### A 通道 vs 基线：`USES` 集合不等，且 A 通道更准

| 目标 | 基线 | A 通道 |
| --- | --- | --- |
| `M002 M003 M004 M005 M006 M007 M009 M010` | 有 | 有 |
| `M008`（BM25+DPR Linear Fusion） | **缺** | **有** |
| `M005` 重复边 | **有**（R013/R014） | 无 |

两边各 9 条，但集合不同：基线重复了 BM25、漏了 BM25+DPR 融合；A 通道无重复、含 M008。
所以 S18 shadow 对照**必须按集合比，不能按条数比**——条数相等会掩盖这处差异。

### 一处实测修掉的缺陷

`unmapped` 条目最初只 `stats.unmapped += 1` 就 `continue`，既不建边也不留痕，
违反 FIX-10。测试构造「证据改成校对注记」时才发现它根本没走证据检查分支——
被测条目选的是 `proposed[1]`，而它恰好是 unmapped 的那条。已改为落 `review_items`
（`issue_type=schema_issue`, `reason=unmapped`）。

### 当前状态

- `pytest` **171 passed**
- P001 人工基线：error=0 / warning=6（新增 R13 那条重复边）
- P001 A 通道产物：error=0 / warning=0

---

## S17 实测（C CITES 通道，2026-12-14）

### 先说一处**计划错误**，已修

计划原文写「CITES 只连语料内 19 篇」。这条是错的：FINAL §6.2 规定 CITES 指向
`{paper_id}_CITEDnnn` 的**外部被引文献**，建边条件是「正文有引用 + 参考文献有条目 +
身份可确认」三者同时满足。基线 P001 的 48 条 CITES 就是 48 个外部 Paper 实体。

按错的计划实现会有多严重：P001 正文只引用了语料内 **1 篇**（P006 Guu 2020），
其余 47 条全部丢掉，S18 的 IoU ≥0.8 判据必崩（实际会落到 0.02）。
已改 `IMPLEMENTATION_PLAN.md` S17 节并写明理由。

### 产物

`src/extraction/references_parser.py`（条目 → 身份三元组）
+ `src/extraction/cites_channel.py`（括号平衡扫描 + 匹配 + 覆盖率分档）。

| 指标 | 值 |
| --- | --- |
| 参考条目 | 48（= 基线 CITES 条数，一对一吻合） |
| 条目解析成功 | **48 / 48** |
| 建边 | **48** |
| 无法解析 / 歧义 / 未引用 | 0 / 0 / 0 |
| 正文引用标记识别 | 87 |
| **与基线 IoU（按标题内容）** | **1.00** |
| A+C 合并送校验器 | 59 实体 / 58 关系，**error=0 warning=0**，215 条证据全部块级命中 |

### 六个被数据逼出来的坑

初始实现只对 32/48，逐条排查后到 48/48。每个坑都不是「放宽阈值」解决的：

| 问题 | 影响 | 规则 |
| --- | --- | --- |
| 纯正则排除嵌套括号 | `(Ferrucci (2012); Moldovan et al. (2003), inter alia)` 当一条 | 栈式扫描（FINAL 已要求） |
| narrative 引用 | `Ferrucci (2012)` 姓氏在括号外，漏 **7/48** | 回看括号前 60 字符取作者，证据补全为 `Ferrucci (2012)` |
| 参考条目两作者无逗号 | `Petr Baudiš and Jan Šedivý. 2015.` 首个逗号在标题后，姓取到标题词，**11/48** | 补 `and` 分支；单作者再补「年份前末词」 |
| 一个标记对应多条条目 | `Wang et al., 2019, 2018`（2 条）、`Yang et al., 2019a,b`（2 条），漏 **3/48** | 展开年份列表与 `,b` 后缀列表 |
| `e.g.,` 后有空格的引导语 | `(e.g., Shrivastava and Li (2014); …)` 取不到姓氏，漏 **1/48** | 前缀正则允许 `[,\s]+` |
| 标题以 `?` 结尾 | `How much can you pack…? ArXiv, abs/…` 连着出版信息一起吞，**1/48** | 按 `[.?!]` 切分而非仅 `.` |
| Markdown 残留 LaTeX 上标 | `R$^{3}$` vs 基线 `R3`，canonical_name 不一致，**1/48** | 解析时还原 `$^{x}$` / `$_{x}$` |

### 与基线的一致性

按 **canonical_name 内容**算 Jaccard（不按 id，避免顺序假对齐）：48 vs 48，交集 48，**IoU = 1.00**。

`CITED` 编号按参考文献原始顺序（第 n 条 → `CITED{n:03d}`），与解析成败无关——
这样编号与「References 第 n 条」严格对应，人工回溯可直接定位。

### 当前状态

- `pytest` **200 passed**（新增 `test_cites.py` 29 项）
- A+C 合并产物：error=0 / warning=0 / 证据定位 215 条全命中

---

## S16.5 实测（A 通道自建模式，2026-12-14）

### 为什么必须补

S18 要 `--all` 产 19 篇，但 A 通道原先只有「对齐模式」：`load_alias_table` 缺表直接抛
`FileNotFoundError`。语料内**只有 P001 有人工图谱**，其余 18 篇会立即中断。
这不是 bug 而是设计缺口——A 通道缺「自建模式」（从 `name` 造实体和 id）。

### 新增

| 位置 | 内容 |
| --- | --- |
| `alias.py` | resolution 增 `self`（按输入名自建）/ `role_conflict`（同名但要产另一种关系）；`AliasTable.mode` 分 `aligned` / `self_named`；`build_self_named_table()` |
| `seed_channel.py` | `build_for_paper(..., mode=auto/aligned/self_named)`；`generation.alias_mode` 落盘；自建汇总 review |
| `scripts/build_seed_graphs.py` | 批量入口，产物 `_seed/{pid}_A_{mode}.json`，报告 `seed_report.json` |

### 三条建边规则

| 规则 | 处理 |
| --- | --- |
| 同名条目 | 复用同一实体，不重复建节点（`proposed[3]` 与 `used[2]` 都叫 FAISS 时只一个） |
| 角色 | 只有 `proposed[0]` → `PROPOSES`，其余全部 `USES`（FIX-1） |
| 同一名字要产两种关系 | 后来的那条**不建边**、记 `role_conflict`，交人工判；不用合并掩盖 |

`id` 按「proposed 先、used 后」的**首次出现顺序**编号 `{pid}_M001..`，不留空洞。
`canonical_name` = 输入的 `name` 原样（仅空白/兼容字符归一），**不剥括注、不拆词、不做相似度**。

### 实测（19 篇）

| 指标 | 值 |
| --- | --- |
| 论文 | 19（P001 走对齐，18 篇自建） |
| 实体 | 281（19 Paper + 262 Method） |
| 关系 | 262（`PROPOSES` 19 + `USES` 243） |
| `APPLIED_TO` | 0（硬规则 2 不因缺表而失效） |
| 送校验器 | **error 0 / warning 252** |
| warning 构成 | 全部 `R10:category_missing`（= Method 实体数） |
| review | 271 = 252 条 R10 `auto_fixed` + 19 条自建汇总 |
| `page` 非 null 的证据 | 0 |

252 条 R10 是**必付代价**：自建不给 `method_category`，因为从名字推断分类就是猜。
校验器置 `Other` 并留 `auto_fixed=true` 的 review，人工补分类时能看出是自动置的。
若改由 A 通道直接写 `Other`，`auto_fixed` 变 false，人工会误以为真分类过了。

### P001 两模式对照（同一篇、同一份输入）

| 模式 | 实体 | 关系 | warning |
| --- | --- | --- | --- |
| `aligned`（人工表） | 11 | 10 | 0 |
| `self_named`（强制自建） | 14 | 13 | 13 |

差 3 个实体，来源明确：aligned 表里有 **3 组同义说法被归一**，自建模式不归一。

| 被归一的实体 | 两条输入 |
| --- | --- |
| `M002` In-batch Negatives | `in-batch negatives + 1 个 BM25 硬负例的训练目标` / `in-batch negatives 技巧` |
| `M007` FAISS | `FAISS 离线索引 + 在线 top-k 检索流程` / `FAISS（HNSW 索引）` |
| `M004` BERT Reader | `端到端 QA 系统（DPR + BERT reader）` / `联合训练检索器与 reader（Appendix D）` |

这说明两模式差异**可解释、可复核**，不是实现偏差；也说明自建产物是「草稿图谱」，
不能替代人工对齐。

### 三个实测修掉的缺陷

| 缺陷 | 后果 | 修法 |
| --- | --- | --- |
| 自建表存 `raw_name` 时 `strip()` | 空白名触发「表与输入不一致」，直接拒绝建图 | 保留原值，展示时才 strip |
| `--paper` 单篇运行覆盖全量报告 | 19 篇报告被写成 1 篇 | 报告按 `paper_id:mode` 合并 |
| 产物名不带模式 | `--mode self_named` 会覆盖已验收的 aligned 产物 | 文件名带 `_{mode}`，两版并存 |

### 诚实缺口（不得当成「已解决」）

1. **R12 对 A 通道没有检验力**。`Paper` 端在 `COUPLING_EXEMPT_TYPES` 里豁免，Method 端的
   `canonical_name` 又直接取自 quote 本身，两端天然共现。所以「0 error / 除 R10 外 0 warning」
   只证明证据可引用、可定位，**不证明方法关系语义成立**。
2. **66.4%（174/262）的方法名含中文**，因为抽取产物的 `name` 本身是中文描述
   （`BM25 检索基线`、`RAG:检索增强生成的通用微调范式`）。自建模式原样搬运，未做规范名
   对齐——从 name 里剥英文术语属于启发式改名，会静默改变实体身份，本轮**不做**，
   留待对齐层（M5）或人工。
3. `role_conflict` 规则在 19 篇真实数据上**触发 0 次**，仅由合成用例覆盖。它存在是因为
   FIX-1 的互斥约束必须被某个机制兜住，不代表这批数据有这个问题。

### 当前状态

- `pytest` **219 passed**（新增 `test_seed_self_named.py` 19 项）
- `_seed/` 产物：19 篇 `{pid}_A_aligned|self_named.json` + `P001_auto.json`（A+C）
- `seed_report.json`：20 条产物记录，error 0

### S16.5 补丁：英文别名（方案二，2026-12-14）

66.4% 的自建实体主名带中文（`BM25 检索基线`、`RAG:检索增强生成的通用微调范式`），
英文查询命中不了。采用**只增信息、不改身份**的做法：`canonical_name` 保持抽取产物原值，
把名字里的英文术语抽进 `aliases`。

| 规则 | 例 |
| --- | --- |
| 抽连续拉丁片段，按 `+ / & , ; ( )` 再切 | `BM25+DPR 线性融合` → `BM25`、`DPR` |
| 去首尾标点与多余空白 | `BM25 / Lucene` → `BM25`、`Lucene` |
| 大写缩写与连字符名整段保留 | `BART-large 生成器` → `BART-large`；`top-k 检索` → `top-k` |

三条过滤都是**实测**出来的，不是预防性设计：

| 过滤 | 不做的后果 |
| --- | --- |
| 名字含 `= ^ _ < >` 整条跳过 | `内积相似度 sim(q,p) = E_Q(q)^T E_P(p)` 抽出 `sim` / `T E` 两个碎片 |
| 片段含 `et al` 丢弃 | `Feng et al. (2020) 的 KG 子图检索` 抽出 `Feng et al`——那是作者，不是方法 |
| 每个词都 ≤1 字母的片段丢弃 | `T E` 这类记号残留；`QA` 这种 2 字符缩写仍保留 |

上限 4 条/实体（再多就成了关键词堆，降低检索精度），且不与 `canonical_name` 重复。

### 实测

| 指标 | 值 |
| --- | --- |
| 方法实体 | 262（19 篇） |
| 补充别名的实体 | **171（65.3%）** |
| 别名总条数 | **284** |
| `canonical_name` 被改动 | **0**（方案二的核心约束） |
| P001 `aligned` 模式受影响 | 否（它的别名来自人工表 `entity_defaults`，与自建无关） |

`BERT-base uncased`、`RAG-Sequence` 这类主名本身已是英文的，不产别名（`_aliases_of` 返回空），
因为它们不需要——这使「65.3%」不等于「34.7% 不可英文检索」。

新增 `test_seed_self_named.py` 7 项（共 26 项）：主名不变、公式无别名、作者引用不作别名、
别名不与主名重复、上限、复合名拆分、真实数据。

### 仍然存在的缺口

别名只是让英文**术语**（BM25 / FAISS / DPR）能命中，并不解决「同一方法两种中文说法
是否该合并」——那是 S18 之后的对齐层职责。`USES` 集合因此仍比人工对齐版多 3 个实体
（见上节 P001 两模式对照）。

---

## S17.5 数字引用与标题格式（2026-12-14，S18 前的阻塞修复）

进 S18 前量 19 篇 CITES，发现 **6 篇为 0**（P002/P004/P011/P012/P017/P018），
占 32%。若直接跑 S18，会产出 6 张没有引用边的图。

### 根因一：数字引用没被扫描

| 篇 | 写法 | 正文标记 | References |
| --- | --- | --- | --- |
| P002 | `Following Lee et al. $[31]$ and Karpukhin et al. $[26]$` | 179 | 68 条全带 `[n]` |
| P004 / P008 / P011 / P012 / P017 / P018 | `[3, 5, 60, 98]` / `$^{[99]}$` | 33–1372 | 全带 `[n]` |

C 通道原先只扫 `(Author, Year)`，这类论文一条都匹配不上。
而参考文献**自带 `[n]` 编号且与顺序严格一致**，是比姓名匹配更可靠的定位方式。

### 根因二：标题只按「年份之后」取

参考文献有三种书写顺序，原实现只对第一种：

| 形态 | 例 | 原实现取到的标题 |
| --- | --- | --- |
| `Authors. 2020. Title. In Venue.` | P001 | ✓ 正确 |
| `[31] Authors. Title. In Venue, 2019.` | P002 / P008 | ✗ `Association for Computational Linguistics` |
| `[1] AI@Meta. Title. 2024. URL …` | P004 / P017 | ✗ `URL https://…` |

**这比漏边更严重**：`[31]` 指向的条目是对的，但 `canonical_name` 是出版方，
S18 按标题内容的 IoU 判据会直接失去意义。

### 修复

`cites_channel.py`：
- `scan_numeric_citations()`：`[31]` / `$[31]$` / `$^{[99]}$` / `[31, 32]` / `[31-33]`，
  只匹配纯数字（不会误吃 markdown 链接），区间展开上限 20
- 匹配改为「正文引用 → References **位置**」一维：姓名引用与数字引用在这一层合流，
  同一 `[n]` 与 `(Author, Year)` 指向同一条目时只建一条边
- 编号索引按**编号**映射，不按位置：条目缺条/乱序时 `[31]` 仍指向标着 `[31]` 的那条
- 编号重复 → 整体弃用 + 一条汇总 review，不二选一

`references_parser.py`：
- `ReferenceIdentity` 增 `number` / `position`
- `_title_of()`：作者串之后的第一个句子片段；年份在前则跳过。
  若「年份后」取到出版方（`Proceedings` / `Association` / `URL` / `ISSN` / `pages`…），
  改用「作者串后」那段
- 三条防误判：`_author_end()` 遇名缩写（`Quoc V. Le`）不提前切断；作者名单残片
  （`Riedel, and F` / `Johnson Premkumar, and C`）跳过继续找；纯出版标识
  （`ISSN 0305-1048` / `arXiv preprint arXiv:…`）判为无标题，退回 `{姓} {年}`

### 实测

| 指标 | 修复前 | 修复后 |
| --- | --- | --- |
| CITES 合计 | 400 | **1654** |
| CITES=0 的篇 | 6 | **0** |
| 标题取到出版方/作者残片 | 未统计（5 篇系统性错） | **0 / 1774（0.00%）** |
| P001 CITES IoU | 1.00 | **1.00**（无回归） |

逐篇：P002 66/68、P004 100/100、P008 546/573、P011 57/57、P012 62/62、P017 201/244、P018 37/39。

新增 `test_cites_numeric.py` 20 项（共 **249 passed**），锁死：编号按编号而非位置、
未知编号进 review、重复编号整体弃用、名额两种写法命中同一条只建一条边、
三种标题顺序、名缩写不切断、作者残片跳过、纯出版标识判空。

### 已知限制

数字引用**无法区分「公式/表格编号 `[1]`」与「引用 `[1]`」**。19 篇里没出现这种
（P007/P015 有数字标记但参考文献无编号，映射为空，一条边都没建）。真实的最后一道闸是
「该编号必须在 References 里存在」，公式编号恰好落在参考文献编号区间内时会误建。
这属于上游格式歧义，不在此层猜。

---

## S18 shadow 对照实测（2026-12-14）

### 产物

`scripts/extract_graph.py`：A 种子通道 + C CITES 通道 → `data/graph/v2/_shadow/{pid}_auto.json`。
输出目录在代码里固定为 `SHADOW_DIR`，没有任何参数能指向人工产物或语料库基线。

合并逻辑在 `src/extraction/merge.py`（不埋在脚本里，测试可直接调）：

| 事项 | 处理 |
| --- | --- |
| 关系 id | A 从 `R001`、C 也从 `R001`，合并后统一重排 |
| review id | 同上，两通道都从 `REV001` 起 |
| 实体 id | 不需要重排：A 产 `_PAPER`/`_Mnnn`，C 产 `_CITEDnnn`，前缀不重叠 |
| `extraction_summary` | 按合并后的实际条数重建（否则 R6 会判不一致） |

**不重编号会静默出错**：R1–R13 不查 id 唯一性，同 id 的两条关系会直接流进下游。

### 实测（19 篇）

| 指标 | 值 |
| --- | --- |
| 论文 | **19 / 19** 全部产出 |
| 实体 | 2059 |
| 关系 | 1916 |
| 其中 CITES | 1654 |
| 送校验器 | **error 0 / warning 252** |
| warning 构成 | 全部 `R10:category_missing`（自建 Method 未填分类） |
| 人工基线 sha256 | 前后一致（`cdd58eab…`） |

| 篇 | 实体 | 关系 | CITES |
| --- | --- | --- | --- |
| P001 | 59 | 58 | 48 |
| P002 | 83 | 82 | 66 |
| P003 | 95 | 87 | 66 |
| P004 | 125 | 124 | 100 |
| P008 | **572** | 553 | 546 |
| P017 | 255 | 215 | 201 |
| 其余 13 篇 | 45–102 | 42–77 | 31–63 |

P008 是 573 条参考文献的综述，被引实体全建，所以体量远超其他篇——这是真实数据，
不是重复建节点。

### 三条完成判据

| 判据 | 结果 |
| --- | --- |
| 19 篇全产出 | ✅ 19/19，error 0 |
| `P001_graph.json` 字节不变 | ✅ sha256 前后一致 |
| `PROPOSES` 集合与基线一致 | ✅ 均为 `{Dense Passage Retrieval}` |
| 对照报告含 CITES IoU ≥ 0.8 | ✅ **1.0000**（48/48，交集 48） |

`test_p001_shadow.py` **8 项**：基线字节不变、PROPOSES 集合、IoU ≥0.8、关系/review id 唯一
（合并层回归）、合并产物 0 error、summary 计数一致、19 篇产物 id 唯一。

全量 `pytest` **257 passed**。

### 必须一起读的三条

1. **252 条 warning 全是 R10**，来自自建 Method 未填 `method_category`。它是「待补分类」
   的度量，不是缺陷指标——S18 的健康信号应看 **error 与 R10 之外的 warning**，
   这两项都是 0。
2. **R12 对 A 通道没有检验力**（`Paper` 端豁免 + Method 名取自 quote 本身），
   所以 0 error 不等于「方法关系语义成立」。
3. **66.4% 的 Method 主名带中文**，已补 284 条英文别名缓解检索，但「同一方法两种中文
   说法该不该合并」仍未解决，仍比人工对齐版多 3 个实体（P001 对照）。

---

## S19 检索衔接实测（2026-12-14）

### 开工前体检（先确认前置无关键缺陷）

| 项 | 结果 |
| --- | --- |
| 全量 `pytest` | **257 passed** |
| 切块产物 | 子块 6423 / 父块 1372，`ACTIVE=v3` |
| 可检索子块缺父块 | **0 / 4412** |
| 子块正文是否为父块子串（前 500 抽样） | **0 例外** |
| 索引块 | 4412 / 6423；`reference_entry`/`heading`/`formula` 命中 **0** |
| 索引文本 | `标题 > 章节`（表格加题注）+ 原文，`content` 仍是原文 |

结论：S11 已实现的 `filter_indexable` / `render_index_text` 确实接在
`build_vector_index.py` 与 `BM25Searcher` 上，**没有**「索引收参考文献」的旧缺陷，
S19 只需补父块链路。

### 发现的真实缺陷（已修）

**检索结果丢父块关联**：`vector_search` / `bm25_search` 只把 `rank/section/page/block_type`
写进 `RetrievalResult.metadata`，子块的 `parent_id` 在检索出口被丢掉。
父块表加载了 1372 条、`expand_to_parents` 也接上了，但运行时 25/25 命中全部
`parent=None`——链路「看起来通了、实际没通」。已让两路检索把 `parent_id` 带进 metadata，
并加了运行时断言（`test_runtime_retrieve_returns_matched_without_replacing_child`）。

这类缺陷不会被「函数返回非空」发现：`_retrieve` 一直返回 5 条结果，只是上下文全空。

### 实现

| 文件 | 变更 |
| --- | --- |
| `src/schemas/retrieval.py` | 新增 `Matched{child, parent, context_index}`；`score/channel/result_id/chunk_id/content` 为只读代理 |
| `src/retrieval/parent.py` | 新增 `expand_to_parents` / `collect_contexts` / `parent_index` |
| `src/generation/prompt_builder.py` | 两段渲染（证据 / 上下文），D-3：无父块时整段不出；父块超限按句界截断并留标记 |
| `src/generation/citation_validator.py` | 收 `Matched` 或 `RetrievalResult`，内部只取 `child` |
| `src/pipeline/qa_pipeline.py` | `_retrieve -> list[Matched]`；`_load_or_build_chunks` 返回 `(子块, 父块)`；`QAPipeline(parents=...)` |
| `src/config/settings.py` + `config.yaml` | `retrieval.parent_context{enabled, dedup_by_parent, max_contexts, parent_max_chars}` |
| `tests/test_search_parent.py` | **16 项**：不覆盖 content、同父块去重、顺序、`max_contexts` 只截上下文、父块缺失、关闭开关、两段渲染、D-3、截断标记、citations 指子块、运行时 top_k 不降额 |

**与设计文档的差异（1 处，显式记录）**：FINAL §5.10 写的是 `max_children`，语义是
「父块去重后送生成的子块上限」，即命中超过 6 条就截断结果。实现改为 `max_contexts`：
超限只丢上下文、子块一条不丢并记 warning。理由是截断子块等于**静默降 top_k**，
与 S20 第 5 条判据直接冲突；而 token 增量的主体本来就是上下文（父块 1300 字符
vs 子块 350 字符），截上下文已达到同样的控 token 目的。

配置放在 `retrieval` 而不是 `chunking`：`chunking` 的 `model_dump()` 是切块产物指纹，
多一个键就会让 `check_artifacts` 判「参数与产物不一致」而拒绝建索引。

### 实测（5 问 × 3 模式 = 15 次检索）

| 模式 | 命中 | 带父块 | 上下文数 | 关闭上下文（字符） | 开启（字符） | 倍率 |
| --- | --- | --- | --- | --- | --- | --- |
| `vector` | 25 | 25 | 24 | 11109 | 41986 | 3.78× |
| `hybrid` | 25 | 25 | 23 | 9595 | 38776 | 4.04× |
| `hybrid_kg` | 25 | 25 | 23 | 9595 | 38776 | 4.04× |

- 子块命中 75 条 → 上下文 70 份：**5 份被同父块去重省掉**，子块一条没丢；
- 单次提示词 6.2–9.8k 字符（父块上限 1800 × 最多 5 份），未触 `max_contexts=6`；
- `enabled=false` 与旧版 `result_id` 序列**逐条一致**，`AnswerResult` 字段无嵌套变化；
- `top_k=5` 不降额，仍返回 5 条。

### 已知限制

1. **父块上下文让提示词涨到 3.8–4.0 倍**。这是 FIX-4 的既定代价（子块仍是唯一引用单位），
   要压只能调 `parent_max_chars` / `max_contexts`，不能靠降 `top_k`。
2. **运行时图谱仍是空图**（只按题录建 Paper 节点，无关系），所以 `hybrid_kg` 目前
   ≡ `hybrid`。父块覆盖率 25/25 只证明向量/BM25 侧；图谱通道要等 S25 导入
   `entities.jsonl` / `relations.jsonl` 后才真正有贡献。
3. 全库仅 1 个父块越过 `parent_max_chars`（`P014:p0018`，1806 字符），截断到 1620 并留
   `[上下文按 parent_max_chars=1800 截断]`；其余 1371 个原样输出。
4. 图谱关系结果（`chunk_id=None`）没有父块，`Matched.parent` 为 `None`——它本来就没有
   可回溯的块，不能拿别的块硬凑。

全量 `pytest` **272 passed**。

---

## S20 客户端语义不变（验收，2026-12-14）

命令：`pytest tests/test_search_parent.py tests/test_pipeline.py -q` → **23 passed**（16 + 7）。

| 判据 | 结果 | 依据 |
| --- | --- | --- |
| `Matched.child.content` 未被父块替换 | ✅ | `test_matched_keeps_child_content_and_parent_separate`；运行时断言 `child.content in parent.content` |
| 同父块多子块命中 → 只带 1 份上下文 | ✅ | 单测两份子块共享 `C1`；实测 75 命中 / 70 上下文（去重 5 份） |
| `AnswerResult.citations` 仍指 `child.chunk_id` | ✅ | `test_citations_point_to_child_chunk_id`、`test_runtime_answer_with_parent_still_cites_child`（全部 `:c`） |
| `enabled:false` 与旧版逐字段一致 | ✅ | `test_disabled_parent_context_is_field_identical_to_legacy_pipeline`：`AnswerResult.model_dump()` 整份相等 |
| `top_k` 保持 5（不降额） | ✅ | `test_runtime_top_k_not_reduced`；`_retrieve` 只在 expand 阶段挂上下文，不裁剪命中 |

补充锁死项：

- `enabled:false` 与开启状态下的 `result_id` 序列逐条相同（15 次检索 × 3 模式）；
- 纯 `RetrievalResult` 调用 `build_prompt` 与 `Matched(child=...)` 输出**逐字一致**（D-3 的零副作用前提）；
- `max_contexts` 超限只丢上下文（4 命中 2 上下文场景），子块顺序与条数不变。

---

## S21 LLM 通道 / 缓存 / Pipeline 装配实测（2026-12-14）

### 开工前基线（只读核验）

| 项 | 实测 |
| --- | --- |
| 版本控制 | **无 Git 仓库**（`fatal: not a git repository`），改前无法靠 commit 回滚 |
| 全量 pytest | **273 passed** |
| `llm_channel` | **不存在**；`src/extraction/llm_channel.py` 也不存在（那是计划里 M5 的抽取通道） |
| 可复用客户端 | `src/generation/llm_client.py`：`BaseLLM` / `MockLLM` / `OpenAICompatibleLLM`（urllib，无重试、无状态码分类） |
| 缓存 | **完全不存在**（`grep cache src/` 为空） |
| 配置加载 | `config.yaml` + `.env` 覆盖；Key 只进内存，`redacted()` 已遮挡 |
| `retrieval.parent_context` | `{enabled: true, dedup_by_parent: true, max_contexts: 6, parent_max_chars: 1800}` |
| `hybrid_kg` 实际状态 | 客户端 `mock://reviewed-corpus`，19 个 Paper 实体、**0 条关系** → 图谱检索恒空 |
| Key 状态 | 存在且非空（未读取内容、未打印长度/前后缀） |

### 命名冲突（已按提示词处理，未合并两套）

`docs/IMPLEMENTATION_PLAN.md` 的 S21 指**抽取层**通道（`prompts/extract-v1.md`、
`schema_version` / `chunking_version` 缓存键）；本轮提示词的 S21 指**运行时生成**通道。
两者同名不同物。本轮只做运行时通道（`src/generation/llm_channel.py` + `llm_cache.py`），
抽取层通道不建、不改，留给 M5，避免用一个名字盖住两条不同生命周期的链路。

### 实际修改文件

| 文件 | 变更 |
| --- | --- |
| `src/exceptions.py` | 新增 `LLMCallError` 及 7 个子类（认证/限流/超时/网络/服务端/响应/空响应/未配置），带 `retryable` |
| `src/generation/llm_client.py` | `OpenAICompatibleLLM.generate` 按 401/403、429、408、5xx、4xx、超时、URLError 分类抛错；拒绝空正文；不回显响应体与请求头 |
| `src/generation/llm_channel.py`（新） | `LLMStatus` / `LLMCallResult` / `LLMChannel` / `scrub`；有限指数退避重试 |
| `src/generation/llm_cache.py`（新） | `cache_key` / `prompt_digest` / `LLMResponseCache`（JSON 文件、原子替换、FIFO 淘汰） |
| `src/generation/prompt_builder.py` | `PROMPT_VERSION`；EVIDENCE / CONTEXT 分区与约束文字；上下文头去方括号（不可引用外观） |
| `src/generation/answer_parser.py` | 新增 `is_json_payload()`（缓存只收可解析 JSON） |
| `src/knowledge_graph/status.py`（新） | `KGCapability` + `kg_capability(client)`，按实际装载量判定 |
| `src/knowledge_graph/neo4j_client.py` | 新增 `relation_count()`（Mock 返回 `len(_relations)`，真实驱动返回 `None`） |
| `src/schemas/runtime.py`（新）+ `answer.py` | `RuntimeStatus`；`AnswerResult.runtime` 可选字段 |
| `src/config/settings.py` + `config.yaml` | `cache.*`、`llm.max_retries` / `retry_base_delay` / `retry_max_delay`，含范围校验 |
| `src/pipeline/qa_pipeline.py` | 装配通道与缓存；`_answer` 固定顺序；`_runtime` / `_failed` / `_notice`；兜底异常脱敏 |
| `scripts/check_llm.py`（新） | 最小连通性检查（不打印密钥） |
| `tests/conftest.py`（新） | 所有测试的缓存重定向到临时目录，避免替身答案写进正式缓存 |
| 测试 | `test_llm_channel.py`(23) / `test_llm_cache.py`(13) / `test_pipeline_runtime.py`(15) / `test_evidence_boundary.py`(8) / `test_api_safety.py`(7) |

### 调用链

```
answer_question(question, mode, top_k)
  ├─ _retrieve()           向量 / BM25 / 图谱 → RRF → 去重 → [:top_k] → expand_to_parents
  ├─ build_prompt()        EVIDENCE（子块，可引用）+ CONTEXT（父块，不可引用，D-3 无则不输出）
  ├─ cache_key() ──get──▶  命中：raw = cache，llm_called=False
  │                    └─ 未命中：llm_channel.complete() → 状态分类 + 有限重试
  ├─ parse_answer()        模型文本 → 草稿（不直接当答案）
  ├─ validate_citations()  每次必跑：引用只能落子块，编造 id 丢弃
  ├─ cache.put()           仅当 ok + 未命中 + 可解析 JSON
  └─ AnswerResult + runtime（模式 / 通道 / 图谱条数 / 能力 / 模型状态 / 缓存 / 降级）
```

### 缓存键与失效

键 = `sha256(schema, model, endpoint_digest, temperature, max_tokens, prompt_version, prompt_sha256)`。
`prompt_sha256` 是**完整 messages** 的哈希，所以问题、证据子块、父块上下文、父块开关
全都隐式进键，不需要再单独拼字段。实测失效项（`test_llm_cache.py` 11 项键断言）：

| 变化 | 是否换键 |
| --- | --- |
| 问题 | ✓（`test_question_evidence_context_change_the_key`） |
| 证据子块正文 | ✓ |
| 父块上下文（有/无、内容不同） | ✓（三态互不相同） |
| `prompt_version` | ✓ |
| 模型名 / 端点 / temperature / max_tokens | ✓ |
| messages 顺序 | ✓ |
| 仅检索模式不同、但提示词相同 | 不换键（输入真的一样，复用是对的） |

只写「成功 + 有正文 + 可解析 JSON」；空响应、异常、无 Key 降级、非 JSON 兜底一律不入库。
命中后仍跑 `parse_answer` + `validate_citations`（`test_cache_hit_still_runs_citation_validation`）。

修过的一个真缺陷：`self.cache = cache or LLMResponseCache(...)`——
`LLMResponseCache` 定义了 `__len__`，**空缓存是 falsy**，注入的临时缓存会被静默换成默认文件缓存，
测试替身的假答案因此写进了 `storage/cache/llm_responses.json`（键里带着 glm-4.7-flash）。
改为 `is None` 判断，删掉被污染的文件，并加 `tests/conftest.py` 全局隔离。

### 父块 Evidence / Context 边界

| 检查 | 结果 |
| --- | --- |
| 父子分区 | 证据区含 `EVIDENCE（唯一可引用区域）`，上下文区含 `CONTEXT（不可引用区域）`，父块独有事实不出现在证据区 |
| 父块不可引用 | 上下文头改为 `CONTEXT C1 \| parent=…`，无方括号；`[C1]` 不再出现 |
| 拿 `C1` 当证据 | `validate_citations` 丢弃 → `insufficient_evidence`，无 citation |
| 子块仍可引用 | `vector:P001:c0087` → citation 落 `P001:c0087` |
| 截断留痕 | `[上下文按 parent_max_chars=N 截断]` |
| 来源元数据 | 证据头保留 `section` / `page` / `context=C1`；上下文头保留 `parent` / `paper` / `section` / `hits` |
| S20 五条判据 | 全过（含 `enabled:false` 与「无父块表」逐字段一致，比较时用关闭的缓存排除命中差异） |

### KG 实际运行状态

`kg_capability` 按 `relation_count()` 判定，不看请求模式：

| 场景 | 状态 | 实测 |
| --- | --- | --- |
| 当前运行时（19 Paper、0 关系） | `KG_EMPTY` | `channels=["vector","bm25","graph"]`、`graph_results=0`、`degraded=True`、notice 明写「只有向量 + BM25 两路」 |
| 无客户端 | `KG_UNAVAILABLE` | 单测覆盖 |
| 有关系 | `KG_READY` | 需要 S25 导入后才会出现 |
| 部分装载 | `KG_PARTIAL` | 预留（`client.partial_load`），当前不可达，不假装可达 |

### 真实 API 连通性（一次受控）

| 项 | 结果 |
| --- | --- |
| 配置加载 | ✓ Key 由 `.env` → `load_config()` → 客户端内存；报告不打印任何密钥信息 |
| 首次请求 | **HTTP 429 限流**（不是 401/403，说明认证与端点均正常） |
| 第 2 次请求（退避后） | **HTTP 200**，`status=ok`、`attempts=2`、`latency_ms=5029`、正文 `"连通"`（2 字符） |
| 单次直连复核 | 暂停 20s 后单发：HTTP 200 / 1716ms / `usage.completion_tokens=64` |
| 推理模型特性 | `max_tokens=64` 时 **63 个 token 用于 reasoning**，`content=""` → 通道判 `empty_response` 并拒绝当答案；给到 512 才产出正文 |
| 端到端单问（`hybrid_kg`, top_k=3） | `status=insufficient_evidence`、`attempts=3`（两次 429 后成功）、`latency_ms=10032`、`kg_capability=KG_EMPTY`、`degraded=true`、重复提问 `cache_hit=true` |
| 缓存落盘 | 1 条真实响应（93 字符），文件内无 `bearer` / `sk-` / `api_key` |
| 日志 | 只有 `status/model/attempt`，无密钥、无请求头 |

### 测试

| 项 | 值 |
| --- | --- |
| 修改前 | 273 passed |
| 修改后 | **339 passed / 0 failed**（新增 66） |
| 通道 | 23 项：9 类状态、只对 4 类瞬态故障重试、退避序列 `[0.5, 1.0]`、上限 3 次、脱敏、状态码映射 |
| 缓存 | 13 项：键区分度 6 组、miss→hit、空文本拒写、关闭不建文件、FIFO 淘汰、损坏文件不崩、无凭据 |
| Pipeline | 15 项：三模式、父块开关不改子块、无父块表、命中缓存省调用、命中仍校验、失败结构化、失败不入缓存、证据不足、序列化往返与旧载荷兼容 |
| 证据边界 | 8 项：分区、父块独有事实不越界、无方括号 id、元数据、`C1` 不被当证据、截断标记、无父块不出段 |
| 安全 | 7 项：源码无硬编码、`.env` 密钥不出现在仓库文件、日志/异常/缓存无密钥、`redacted()` 无明文 |

### 尚存问题与风险

1. **429 是常态**。同一分钟内连发会被限流，单问最坏耗时 10s。当前退避 `1s→2s→4s`、
   最多 3 次；S22 批量试跑必须串行并留间隔，否则会把限流计入失败率。
2. **推理模型吃 token**。`max_tokens=2000` 下正文够用，但短额度调用会得到空 `content`；
   通道已拒绝空响应，不会产出假答案，代价是这一次调用记为失败。
3. **真实模型对首个问题答「无法确定」**（`insufficient_evidence`）。装配无误，
   但这是 S22 需要正视的质量信号：要么检索没给到可回答的片段，要么提示词约束过紧。
   本轮不调参（不得为通过而放宽）。
4. **KG 仍为空图**，`hybrid_kg` 目前等价于 `hybrid`；状态字段已如实标注，等 S25 导入。
5. 无 Git 仓库：本轮改动没有 commit 级回滚点，只能靠文件级回退。

### S22 准入判断

| 条件 | 状态 |
| --- | --- |
| 通道可初始化、可调用、状态可区分 | ✅ |
| 真实 API 最小连通性通过 | ✅（429→退避→200） |
| 无 Key 降级正确（不伪造答案、不缓存） | ✅ |
| 缓存命中/失效规则正确，异常不入缓存 | ✅ |
| 父块不能冒充独立证据，引用只指子块 | ✅ |
| Pipeline 装配含引用校验，失败结构化 | ✅ |
| KG 状态不虚报（`KG_EMPTY` 已如实标注） | ✅ |
| S19/S20 回归 + 全量通过 | ✅ 339 passed |
| 密钥未泄漏（源码/日志/缓存/异常） | ✅ |

**结论：S21 COMPLETE（运行时通道部分）。** 计划文档里同名的「抽取层 S21」仍未开始，
S22 的 P002 全量试跑可以进入，但需先解决限流节奏与「真实模型拒答」这两条质量风险。

---

## S22 P002 端到端试跑（2026-12-14）

对象：**P002 = Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks（Lewis et al., 2021）**，
216 行结构清晰（2 Methods / 3 Experiments / 4 Results），适合作单篇试跑。

### 准入检查（只做必要项，不重复 S19–S21 全量验收）

| 项 | 实测 |
| --- | --- |
| ACTIVE 切块版本 | `v3`；全库 6423 子块 / 1372 父块 |
| P002 在 ACTIVE 中 | 212 子块（paragraph 119 / reference_entry 68 / table 11 / table_caption 7 / figure_caption 4 / formula 3）、51 父块 |
| P002 可检索子块 | **140**（118 paragraph + 11 table + 7 table_caption + 4 figure_caption）；68 引用条目、3 公式不进索引 |
| 父块关联 | 可检索子块缺父块 **0 / 140** |
| `page` | 140/140 为 `None`（切块产物本身无页码，S19 已记录） |
| 向量索引 | 4412 条，P002 140；块类型与可检索集一致 |
| BM25 | 4412 条，P002 140 |
| LLM 通道 | `glm-4.7-flash`、temperature 0.2、timeout 60s；Key 由 `.env` 加载（只判存在） |
| 正式缓存 | 1 条历史真实响应（93 字符，`insufficient_evidence`）——**无替身假答案** |

### 检索层探针（不花 API 额度）

同一问题在「不点题名」与「点名论文」两种问法下的 P002 占比：

| 问句 | 模式 | P002 命中 | 实际给到的章节 |
| --- | --- | --- | --- |
| 数据集（中文，无题名） | vector / hybrid | **1/5** | A Implementation Details / 1 Introduction(其他论文) / … |
| 数据集（英文） | vector / hybrid | **0/5** | 全是 P001（DPR）的章节，含 Acknowledgments |
| 数据集（点名题名） | hybrid | 5/5 | 含 `3.1`，但同题在 vector 下给 `4.1`+`A`+`1 Introduction` |
| 方法使用（点名题名） | hybrid | 5/5 | 标题块 / `4.4` / `D` / `4.5` —— **应有 `2.2 DPR` / `2.3 BART`，0/2 命中** |
| 评价指标（点名题名） | vector | 4/5 | `B Human Evaluation` / 标题块 / **`9.1 Infrastructure Graph`** |
| 实验结论（点名题名） | hybrid | 4/5 | `4.1`（命中）+ 标题块 + `4.4 Organizer`(其他论文) + Acknowledgments |

根因（两条，都是设计层而非笔误）：

1. 每个子块的索引文本都前缀**完整论文标题（且重复两次）**：`标题 > 标题 > 章节 > 原文`。
   BM25 因此被题名词淹没——点名题名后任意 P002 块都能进前五，章节相关度反而下降。
2. 向量是**确定性哈希**（64 维，非语义），既无跨语言能力也无同义泛化；中文问句只能靠问句里的
   拉丁术语（`RAG-Sequence`）碰巧命中，英文问句反而被 P001 整篇占满。

附带发现：**53 字符的作者名残片 `P002:c0001`（"Patrick Lewis…, Ethan Perez…,"）仍可被检索并排第 1**，
说明短残渣过滤阈值偏松（S11 的 `filter_indexable` 只挡了 98 条标题/残渣）。

### 真实调用（5 问 × `hybrid` × 父块开启，串行）

调用总量（日志按 `model=glm-4.7-flash` 过滤，本轮窗口）：**真实请求 67 次** ——
429 **47**、超时 **10**、空正文 **3**、成功拿到正文 **7**；缓存命中 **1**（Q3 第二次调用）。

| # | 类型 | 尝试 | 最终状态 | 命中(P002) | 引用 | 评价 |
| --- | --- | --- | --- | --- | --- | --- |
| Q1 | 研究方法（RAG-Sequence vs RAG-Token） | 4 轮 15 次 | `error` / `rate_limited` | 5/5 | 无 | **RUNTIME_ERROR**（全程被 429 挡住，一次正文都没拿到） |
| Q2 | 方法使用（检索器/生成器基于什么） | 2 轮 8 次 | `insufficient_evidence` | 5/5 | 无 | **INSUFFICIENT_EVIDENCE**（合规拒答：命中块经离线核对**不含** DPR/BART） |
| Q3 | 数据集 | 3 轮 11 次 | `answered` | 5/5 | `P002:c0043` | **PARTIAL**：答案正确（NQ/TQA/WQ/CT），但 WQ/CT 不在任何命中块，引用块连数据集名都没有 |
| Q4 | 评价指标 | 2 轮 6 次 | `answered` | 4/5 | `c0092`, `c0071` | **UNSUPPORTED**：称 ODQA 指标含 `B-1/R-L`（那是生成任务指标），两个引用块无任何指标字样 |
| Q5 | 实验结论 | 3 轮 7 次 | `answered` | 4/5 | `P002:c0057` | **UNSUPPORTED**：定性结论有据，但「11.8%」不在任何命中块（在未召回的 `c0058`），引用块也不含该数字 |

分类汇总：`CORRECT 0 / PARTIAL 1 / UNSUPPORTED 2 / INCORRECT 0 / INSUFFICIENT_EVIDENCE 1 / FALSE_REFUSAL 1 / RUNTIME_ERROR 1`
（`FALSE_REFUSAL` 是 Q3 的第 2 轮：同一份证据、同一提示词，这一轮拒答、下一轮答对 → 拒答不稳定，非稳定特征）。
样本 5 题，只能算初步验证，不能当统计结论。

### 本轮修复（3 处程序/配置 + 1 处提示词）

| # | 问题 | 证据 | 修改 |
| --- | --- | --- | --- |
| 1 | **`max_tokens` 与推理模型不匹配**（3/5 首轮失败的直接原因） | 同一提示词：2000 → `finish_reason=length`、`reasoning_tokens=1994`、正文 **0 字符**；4000 → `stop`、正文 611；6000 → `stop`、`reasoning_tokens=1455`；但 4000 下仍出现过截断 | `llm.max_tokens` 8000（`config.yaml` / `settings.py` / `llm_client.py` 默认值同步）；空正文异常带 `finish_reason` 与 `reasoning_tokens`，`finish_reason=length` 不再与「模型真空回答」混为一谈 |
| 2 | **429 退避节奏不合理** | 429 为服务端拥塞 `{"code":"1305","message":"该模型当前访问量过大"}`，响应头**无 `Retry-After`**；1s/2s/3s 逐级重试在 4 次内全部失败 | `max_retries` 3、`retry_base_delay` 10.0、`retry_max_delay` 60.0（10/20/40s，仍为有限重试，最坏累计 70s） |
| 3 | **提示词未约束「数字落地」** | Q5 写出 `11.8%` 而引用块不含该数字 | `PROMPT_VERSION` → `qa-answer-v3-strict-number`：数字/指标/结论须在所引 EVIDENCE 原文中逐字可见；有直接依据必须作答。**实测未能阻止泄漏**（Q5 在 v3 下仍复现），故列为后续任务 |
| 4 | 空正文不可诊断 | 首轮 3 次 `empty_response` 无法区分截断与真拒答 | 新增 `_empty_hint()` 与 2 项测试 |

**没有做的事**（按本轮边界）：未改语料、未重建切块/索引、未动图谱、未放宽引用校验、未降 `top_k`。

### 未解决（后续任务；任一项动手前须先报告）

1. **引用保真度**（最严重）：模型用参数记忆补全数字/指标，引用 ID 合法但不支撑结论。
   `validate_citations` 只验「id 存在且指向子块」，抓不到语义不支撑。可行方向：
   ① 数字/指标落地检查（答案中的数字必须出现在所引块原文）；② 生成侧逐句引用；③ 引入小模型做支撑判定。
2. **检索相关性**：题名淹没 + 哈希向量无语义 + 跨语言缺失。需语义 embedding（S23/S24）与索引文本重配权，
   后者**必须重建索引**，本轮禁止。
3. **短残渣入库**（53 字符作者片排第 1）：需收紧 `filter_indexable` 阈值，同样**必须重建索引**。
4. **429 拥塞**非本机可解：批量试跑只能串行 + 长间隔，或换额度/模型。

### 结论

**S22_COMPLETE_WITH_WARNINGS**：端到端链路（检索 → 父块上下文 → Prompt → 真实 LLM → 解析 →
引用校验 → `AnswerResult` → 运行状态）跑通且失败可结构化归因；但 P002 单篇问答的**引用保真度不达标**
（3/5 有据可查的回答里，引用均存在程度不同的不支撑），检索相关性也受占位向量拖累。
不满足 `S22_COMPLETE`（关键回答与引用质量达到预期）。
