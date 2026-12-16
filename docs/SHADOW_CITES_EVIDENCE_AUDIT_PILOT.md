# P001–P003 CITES 证据规则审计（S32）

- 日期：2026-12-16
- 分支：`codex实施上文里阶段123的优化`（HEAD `29c82b2`；S31 改动仍在工作区未提交，本轮未修改 S31 代码）
- 终态：`AUDIT_COMPLETE_PENDING_HUMAN_DECISION`
- 边界：只读 shadow/clean/extraction/元数据；**未连接 Neo4j、未导入生产图谱、未修改 shadow、未修改人工结论、未修改模型/索引/阈值、未自动将任何关系标为 CONFIRMED、未推送或合并分支**。
- 机器报告（`storage/logs/`，均被 `.gitignore` 忽略）：
  - `shadow_cites_review_p001_p003.json` / `.md`
  - `shadow_review_items_reconciliation.json` / `.md`
  - `s32_input_manifest.json`（33 个输入文件的可读性、大小与 SHA-256）
  - `s32_pytest.log`

## 1. 执行前核对与 S31 核验

- 分支/工作区：当前分支 `codex实施上文里阶段123的优化`，HEAD `29c82b2`；工作区有 S31 的未提交改动（`scripts/import_shadow_graph_mock.py`、`scripts/validate_shadow_graphs.py`、`src/knowledge_graph/graph_artifact_adapter.py` 已修改；`src/knowledge_graph/shadow_import_audit.py`、`tests/test_shadow_import_audit.py`、`docs/SHADOW_GRAPH_RELATION_REVIEW_PILOT.md` 未跟踪；另有既有的 `docs/CONVERSATION_SUMMARY.md`）。本轮未改动这些文件。
- 所有输入可读取（见 `s32_input_manifest.json`，missing=0）；shadow 关键文件 SHA-256：
  - `P001_auto.json`：`e1dfa9b00752a5c19feaafa34998acfcd45a15c80065acd1b373247351b1bafe`
  - `P002_auto.json`：`d6d15ef261f9c8f4cfbcb3f421c2a6d37fd141b30950d4ece87a5a65399f04c2`
  - `P003_auto.json`：`3f916c9539a9ebb2aaad9335049d0582eea63aeba22392308ec20bbe93dfd110`
- 审计前后 shadow 文件 md5/内容哈希一致（`storage/logs/s32_shadow_md5_before.txt` 校验通过），未覆盖或清理任何已有报告。
- 按 S31 代码重新计算（只读内存）：
  - 全量 19 篇 1916 条关系：当前 adapter 通过 **1916 / 拒绝 0**；旧「固定取第一条证据」行为通过 1307 / 拒绝 **609**（全部 CITES）。
  - 逐篇与 S31 报告一致（P001 1、P002 53、P003 3……P018 22）；S31 修复行为与报告描述**一致，无差异**。
  - `Relation.evidence` 选中的均为原始 References 条目原文；`Relation.metadata.evidence` 保留全部原始证据项（1916/1916）。

## 2. CITES 证据链审计

### 2.1 原始证据字段的实际结构

全量 1654 条 CITES 的关系结构完全一致（每关系恰好 2 项证据，无例外）：

| 证据项 | `source_field` | `section` / `source_location` | 文本 | 长度 | 定位字段 |
|---|---|---|---|---|---|
| 第 1 项（正文引用标记） | 无（`None`） | 正文章节 / `正文引用标记` | `$[10]$`、`[28]`、`Kulis, 2013` 等 | 3–81，中位 16 | `block_id`、`chunk_ids`、`parent_id`、`quote_anchor`、`representation=raw_md` |
| 第 2 项（References 条目） | `references` | `References` / `参考文献第N条` | `[10] Matthew Dunn, ... SearchQA: ...` 等 | 38–1558，中位 205 | `block_id`、`quote_anchor`、`page=null` |

- 目标 Paper 实体字段：`entity_id=Pxxx_CITEDnnn`、`entity_type=Paper`、`aliases` 为正文引用标记（如 `$[10]$`）、`description` 为「被引论文，References 第N条。」、`canonical_name` 为被引文献名称（部分为作者串/DOI，见 §4）。
- 所有 1654 条 CITES 的证据 `page` 字段均为 `null`（`page_non_null_cites=0`）。原始 PDF 目录 `语料库准备_V2/原文/原始pdf` 仅有快捷方式 `.lnk`，本机无法直接读取 PDF，因此本轮**未补造 PDF 页码**，改用 `block_id` / `chunk_ids` / `quote_anchor` 与 `section` 定位。
- 正文引用标记风格（全量）：数字方括号 1057 条、作者-年份或其它 597 条；编号标记与参考条目首编号 100% 匹配（1057/1057），作者-年份标记无编号可比（597 条记 `not_applicable`）。

### 2.2 当前选择规则（`graph_artifact_adapter.py`）

`select_relation_evidence(evidence_rows, relation_type)` 的实际行为：

1. 收集所有文本非空的证据项（文本优先 `evidence_text`，其次 `quote`）。
2. 若 `relation_type == "CITES"`：
   - 先筛选 `is_reference_entry(item)`：`source_field`（小写去空白）为 `references`，或 `section`（小写去空白）为 `references`；
   - 有候选时按 `(文本长度, -原始顺序)` 取**最长**一条；
   - 没有参考条目时，退到所有长度 ≥12 字符的文本，仍取**最长**一条；
   - 如果仍为空，返回 `{}`，上层抛 `no quotable evidence`，不补造文本。
3. 非 CITES 直接返回第一条非空证据。
4. `graph_artifact_to_models` 把选中项文本放入 `Relation.evidence`，把 `section`、`page` 放入关系字段；`Relation.metadata` 保留 `confidence`、`source_channel` 与**全部**原始证据列表 `evidence`。
5. 运行时 `relation_processor.validate_relation` 只检查：占位词、长度 <8、CITES 长度 <12、PROPOSES/USES 同端点、角色冲突；**不检查引用语义**。

### 2.3 能否保留完整证据链

- 模型层只有一个 `evidence: str` 字段，传输时只承载选中的一条文本；但 `metadata.evidence` 保存完整两条原始证据（含定位、标记、参考条目、quote_anchor），关系字段保留选中条目的 `section`/`page`。因此**完整证据链没有丢失**，只存在于 metadata 中，下游若只读 `Relation.evidence` 会看不到正文引用标记。
- 本轮 227 条 P001–P003 关系已逐条导出 `evidence`、`raw_evidence`、`evidence_location`（block/section/source_location/chunk_ids/quote_anchor），全部 227 条有非空 `block_id` 和 `section`。

### 2.4 多条参考文献同时存在时的风险

- **当前语料没有多条参考条目**：1654 条 CITES 中，`reference_entry_count` 全为 1；`multi_reference_relations=[]`。因此当前不存在「多条参考文献时选错条目」的实际发生案例。
- **规则本身有潜在缺陷**：若未来某条关系带有多个 `source_field=references` 的证据项，当前规则只按「最长」选择，不核对正文引用编号、标题、DOI 或作者年份，可能选到不对应目标 Paper 的条目。这是潜在规则风险，本轮按边界**只报告、不修改**。
- 类似地，CITES 无参考条目时的 fallback 只按长度 ≥12 取最长正文片段，也未做语义校验；当前 0 条命中该分支。

### 2.5 DOI / 标题 / 作者 / 年份匹配的实际规则

- **Adapter 当前不做任何 DOI/标题/作者/年份匹配**；它只做证据选择。`relation_processor.validate_relation` 也没有这些规则。
- 实际存在的是 S31 审计模块 `shadow_import_audit.assess_cites_human_review` 的**机器筛选启发式**，用于把「机器无法核对名称」的关系标成 `NEEDS_HUMAN_REVIEW`：
  1. 目标 `canonical_name` 以 `doi:` 开头 → `target_name_is_doi`；
  2. 按 `,` / `and` 切分后得到 ≥2 段且每段 1–3 个词 → `target_name_looks_like_author_list`；
  3. 否则把目标名去掉末尾年份（`(19|20)\d{2}` 可选逗号）后，做「小写、去非字母数字、去空白」的规范化，若结果不是参考条目同法规范化文本的子串 → `target_title_not_found_in_reference_entry`。
- 该启发式**没有** DOI 等值比较、标题抽取、作者/年份解析或条目标题定位；它只是「名称是否作为子串出现」。
- 全量筛选结果：`NEEDS_HUMAN_REVIEW=73`（作者列表型 66、DOI 型 7、标题未找到型 0），其余 1581 条仅通过名称子串筛选（不是语义通过）。
- 未通过筛选的 1581 条中，审计还发现 **10 条红旗漏检**（见 §4.3），说明该启发式不能当作语义确认。

### 2.6 自动匹配与人工复核的实际边界

- 目前能自动确定的只有：结构字段合法、证据长度 ≥8/≥12、CITES 存在 References 条目原文、目标实体/端点存在、关系编号与参考条目编号可对上（数字型标记）。
- 名称筛选通过 ≠ 语义正确；`semantic_review_status=UNREVIEWED` 的 1581 条（其中 P001–P003 220 条）未被人工确认。
- 以下情况必须人工复核：目标实体名称是作者串/DOI（73 条已标 `NEEDS_HUMAN_REVIEW`）；名称筛选漏检的红旗 10 条（建议后续补筛）；同篇重复目标名 14 组/28 条；任何多条参考条目/无编号标记/无参考条目的未来样本。
- 本轮**没有**任何关系被自动标为 `CONFIRMED`；目标关系的语义支持度不由机器判定。

## 3. P002 七条待人工复核关系

七条的参考文献条目均存在、仅 1 条，且条目前编号与正文引用标记中的编号一致（`marker_number_matches_reference=True`）。目标实体名均为作者子串或 DOI，不含标题，统一归为 **C 类：当前目标 Paper 名称错误，需要进一步查找正确节点**。候选标题均逐字来自对应 References 条目原文（`title_found_in_reference_entry=True`），仅作为人工核对候选，**不是自动确认**。

| relation_id | 当前目标 canonical_name | 正文标记 | 参考文献条 | 候选标题（年份） | 匹配观察 | 分类 |
|---|---|---|---|---|---|---|
| P002_R025 | `Ugur Guney, Volkan Cirik, and Kyunghyun Cho` | `$[10]$` | [10] | SearchQA: A New Q&A Dataset Augmented with Context from a Search Engine（2017） | 当前名仅为条目作者子串；含 arXiv:1704.05179；无 DOI | C |
| P002_R034 | `doi: 10.1162/tacl _ a _ 00030` | `$[19, 27]$` | [19] | Generating sentences by editing prototypes（2018） | 当前名为 DOI；归一化后与条目 DOI 一致；需改标题并保留 DOI 别名 | C |
| P002_R042 | `Kingma and Jimmy Ba` | `[28]` | [28] | Adam: A method for stochastic optimization（2015） | 当前名仅为条目作者子串；无 DOI；含 arXiv:1412.6980 | C |
| P002_R043 | `Toutanova, Llion Jones, Ming-Wei Chang, Andrew Dai, Jakob Uszkoreit, Quoc Le, and Slav Petrov` | `$[29]$` | [29] | Natural Questions: a Benchmark for Question Answering Research（2019） | 当前名是条目作者列表中段子串；需人工核对标题 | C |
| P002_R050 | `Liu*, Mohammad Saleh*, Etienne Pot, Ben Goodrich, Ryan Sepassi, Lukasz Kaiser, and Noam Shazeer` | `$[36]$` | [36] | Generating wikipedia by summarizing long sequences（2018） | 当前名是带 `*` 的作者串；需人工核对标题 | C |
| P002_R051 | `Malkov and D` | `$[37]$` | [37] | Efficient and robust approximate nearest neighbor search using hierarchical navigable small world graphs（2016） | 当前名是截断作者串；无 DOI | C |
| P002_R071 | `Thorne and Andreas Vlachos` | `[57]` | [57] | Avoiding catastrophic forgetting in mitigating model biases in sentence-pair classification with elastic weight consolidation（2020） | 当前名是作者串；无 DOI；含 arXiv:2004.14366 | C |

- 七条共同情况：`semantic_review_status=NEEDS_HUMAN_REVIEW`、`human_decision=null`、`human_note=null`、`machine_verified=false`；`pdf_page=null`（证据字段原为空，原始 PDF 不可读）。
- 每条完整材料（paper_id、source/target、完整两条原始 evidence、正文 citation_marker、References 条目、block/chunk/quote_anchor 定位、source_location、候选标题/年份/DOI/arXiv、匹配字段、建议动作）见 `storage/logs/shadow_cites_review_p001_p003.json` 的 `focus_review_items` 及同名 `.md` 第 3 节。
- 人工可执行动作（建议）：核对候选标题与正文引用标记/References 条目 → 如对应正确，修正目标 Paper 实体 `canonical_name` 为被引文献标题并保留作者/DOI aliases，再在后续复核记录中填写决定；如不对应则改映射或拒绝。**本轮不修改实体名、不改关系、不写 CONFIRMED。**

## 4. 发现的问题与建议

### 4.1 S31 适配器潜在问题（当前语料未触发）

- **多条参考条目选择**：当前 0 条多参考条目；但规则「多条取最长」不可靠。建议后续最小修复：按正文引用标记中的编号匹配 References 条目编号；无编号时按候选标题/DOI/作者核对；无法唯一匹配时保持 `NEEDS_HUMAN_REVIEW`，不要任意取最长。
- **参考条目识别**：`is_reference_entry` 只识别英文 `references`（`source_field` 或 `section`）；未来若出现中文「参考文献」或其它标签会识别失败。建议后续扩展别名并加测试（当前 1654/1654 均能被识别，无实际影响）。
- **无参考条目 fallback**：当前 0 条；建议改为不自动通过，交人工或记录风险。

**上述均未在本轮修改**；当前 adapter 对本轮 1916 条数据通过且与 S31 描述一致，不需要在本轮回滚或改规则。

### 4.2 机器筛选启发式的漏检（10 条红旗，本轮未改）

以下关系当前通过名称子串筛选（`UNREVIEWED`），但目标名明显不是完整标题，说明「去掉年份后剩余姓氏/符号仍在参考条目中出现」会漏检：

| 红旗类型 | 数量 | 关系与目标名（示例/全部） |
|---|---:|---|
| `author_year_surname`（姓+年份） | 4 | `P003_R044` Kuratov 2024；`P008_R179` Jiang 2023；`P013_R048` Saad-Falcon 2023；`P015_R017` Das 2017 |
| `single_token_name`（单 token） | 1 | `P004_R026` Ghazvininejad |
| `url_in_name`（名称含 URL） | 1 | `P008_R406` Code Link: https://github.com/juexinwang/scGNN |
| `edge_punctuation_fragment`（标点/会议信息残片） | 4 | `P017_R040` , OpenReview.net；`P017_R068` , Virtual Event / Ljubljana, Slovenia, April 19-23, 2021 (2021), pp；`P017_R145` , 21330–21341；`P017_R193` , OpenReview.net |

建议在后续专门修复轮扩展 `shadow_import_audit.py` 的启发式（识别作者-年份、URL/DOI、标点/会议残片、单 token 等）并重跑审计；本轮只报告，不修改 S31 代码。

### 4.3 数据侧观察（未修改）

- **同篇重复目标名**：14 组 / 28 条 CITES 关系，每组内两个关系指向不同 `reference_entry` 文本（非同一关系重复）；分布在 P002（1 组）、P008（6 组）、P011（1 组）、P012（3 组）、P015（1 组）、P016（1 组）、P017（1 组，`, OpenReview.net`）。需后续人工核对是否为参考文献列表重复条目/重复实体。
- **跨论文相同参考条目文本**：12 组，全部出现在 `P014` 与 `P015` 之间，文本完全一致，需核对源数据是否复制/共享参考文献列表。
- **PDF 页码缺失**：1654 条 CITES 的 `page` 均为 `null`；本轮不补造。

## 5. 自动化测试与验证

- 新增只读审计模块：`src/knowledge_graph/shadow_cites_audit.py`
- 新增 CLI：`scripts/audit_shadow_cites_review.py`（默认读 `data/graph/v2/_shadow`，写 `storage/logs/`）
- 新增测试：`tests/test_shadow_cites_review_audit.py` 共 6 项，覆盖：
  - 证据结构/编号匹配/启发式漏检红旗；
  - 7 条焦点关系的 C 类判定、候选标题、DOI/作者/年份字段与不自动确认；
  - mock 通过、旧行为拒绝、语义未复核/待人工状态的区分；
  - 73/479 显式关系外键匹配与去重并集、分类；
  - 本机全量审计（1916/609/227/73/479/0 重叠/7 待审/10 红旗）与只读哈希不变；
  - CLI 写出四份报告且 shadow 未被修改。
- 命令与结果：
  - `E:/anaconda/python.exe -m pytest tests/test_shadow_cites_review_audit.py -q` → **6 passed**。
  - `E:/anaconda/python.exe -m pytest -q` → **425 passed, 0 failed**（`storage/logs/s32_pytest.log`，收集 425）。
  - 审计命令：`E:/anaconda/python.exe scripts/audit_shadow_cites_review.py` → 输出 `AUDIT_COMPLETE_PENDING_HUMAN_DECISION ... relations=227 mock_pass=227 needs_human=7 unreviewed=220 human_confirmed=0 candidate_relations=73 review_items=479 overlap=0 s31_matches_report=True blind_spot_relations=10`。

## 6. 下一步人工裁决

1. 按 `storage/logs/shadow_cites_review_p001_p003.md` §3 逐条审阅 7 条 `NEEDS_HUMAN_REVIEW`：确认候选标题/DOI 是否对应，决定修正名称/别名或改映射；本轮不自动改。
2. 另行批准后扩展机器筛选启发式，覆盖 §4.2 的 10 条红旗并重跑审计。
3. 对 14 组重复目标名与 P014/P015 跨论文相同参考条目做数据源核对。
4. 479 条 `review_items` 与 73 条候选关系是两套不同问题：本轮未合并、未改状态；后续单独处理（见 `storage/logs/shadow_review_items_reconciliation.md`）。
