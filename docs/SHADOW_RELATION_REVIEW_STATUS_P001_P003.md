# P001–P003 Shadow 关系复核状态盘点（S32）

- 日期：2026-12-16；分支：`codex实施上文里阶段123的优化`
- 终态：`AUDIT_COMPLETE_PENDING_HUMAN_DECISION`
- 范围：P001–P003 全部 227 条关系（58 + 82 + 87），并交叉核对全量 19 篇的 73 条候选关系与 479 条 review_items。
- 边界：只读盘点；未改 shadow/clean/extraction、未改人工结论、未连接 Neo4j、未导入生产图谱、未改模型/索引/阈值、未推送/合并。
- 完整逐条清单（227 条，含完整 `evidence`、`raw_evidence`、`evidence_location`、`raw_evidence` 全部字段）：
  - `storage/logs/shadow_cites_review_p001_p003.json`
  - `storage/logs/shadow_cites_review_p001_p003.md`
- 证据规则审计与 7 条待审材料：`docs/SHADOW_CITES_EVIDENCE_AUDIT_PILOT.md`。
- 73/479 对账：`storage/logs/shadow_review_items_reconciliation.json` / `.md`。

## 1. 状态口径（严格区分）

| 状态字段/取值 | 含义 |
|---|---|
| `mock_import_status=PASS` | 当前 adapter 映射后能通过 `relation_processor.validate_relation`（仅结构/证据长度/端点） |
| `legacy_mock_status=REJECTED_BEFORE_S31` | 修复前固定取第一条证据会被拒绝；不等于源关系无证据 |
| `adapter_fix_applied=true` | 旧行为被拒、当前 adapter 修复后通过（S31 证据选择修复） |
| `semantic_review_status=NEEDS_HUMAN_REVIEW` | 机器无法核对目标 Paper 名称/语义，必须人工裁决；**不计为通过** |
| `semantic_review_status=UNREVIEWED` | 通过 mock 且未被机器标记，但**尚无任何人工证据**，不得视为已确认 |
| `HUMAN_CONFIRMED` / `HUMAN_REJECTED` | 仅当人工填写决定并留证后使用；本轮均为 **0** |

本轮没有找到任何已存在的人工关系裁决记录；没有将 mock 通过、adapter 修复或 `NEEDS_HUMAN_REVIEW` 计为人工通过。

## 2. 汇总

| 论文 | 关系总数（PROPOSES/USES/CITES） | mock 通过 | 修复前被拒 | S31 adapter 修复 | 待人工 | 已人工 CONFIRMED | 已人工 REJECTED | 尚未人工复核 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P001 | 58（1/9/48） | 58 | 1 | 1 | 0 | 0 | 0 | 58 |
| P002 | 82（1/15/66） | 82 | 53 | 53 | 7 | 0 | 0 | 75 |
| P003 | 87（1/20/66） | 87 | 3 | 3 | 0 | 0 | 0 | 87 |
| **合计** | **227（3/44/180）** | **227** | **57** | **57** | **7** | **0** | **0** | **220** |

- 逐类型：PROPOSES 3、USES 44、CITES 180；全部 227 条当前 mock 通过、0 拒绝。
- 57 条旧行为被拒全部是 CITES（P001 1、P002 53、P003 3）；S31 修复后全部可被 mock 接受，其中 7 条仍为 `NEEDS_HUMAN_REVIEW`（不计入通过）。
- 证据与定位完整性：227/227 条 `evidence` 非空（最短 49、最长 663 字符）；227/227 条选中证据含 `block_id`、`section`、`quote_anchor`；47/227 条选中证据含 `chunk_ids`（非 CITES 关系；CITES 选中的 References 条目 `chunk_ids` 为空，正文标记的 `chunk_ids` 仍保存在对应 `raw_evidence` 项中）。所有关系 `page=null`（shadow 原状），未补造页码。
- 关系原始证据：CITES 关系每条 2 项原始证据（正文引用标记 + References 条目）；非 CITES 关系每条 1 项原始证据（47 条）。

## 3. P002 七条 `NEEDS_HUMAN_REVIEW`（均不计为通过）

| # | relation_id | 目标实体 canonical_name | 待审原因 | 参考文献条目/候选标题 | 分类 | 状态 |
|---|---|---|---|---|---|---|
| 1 | P002_R025 | `Ugur Guney, Volkan Cirik, and Kyunghyun Cho` | 目标名为作者串 | [10] SearchQA: A New Q&A Dataset Augmented with Context from a Search Engine（2017） | C（名称错误，需确认节点） | NEEDS_HUMAN_REVIEW |
| 2 | P002_R034 | `doi: 10.1162/tacl _ a _ 00030` | 目标名为 DOI 串 | [19] Generating sentences by editing prototypes（2018） | C（名称错误，需确认节点） | NEEDS_HUMAN_REVIEW |
| 3 | P002_R042 | `Kingma and Jimmy Ba` | 目标名为作者串 | [28] Adam: A method for stochastic optimization（2015） | C（名称错误，需确认节点） | NEEDS_HUMAN_REVIEW |
| 4 | P002_R043 | `Toutanova, Llion Jones, Ming-Wei Chang, ...` | 目标名为作者串 | [29] Natural Questions: a Benchmark for Question Answering Research（2019） | C（名称错误，需确认节点） | NEEDS_HUMAN_REVIEW |
| 5 | P002_R050 | `Liu*, Mohammad Saleh*, Etienne Pot, ...` | 目标名为作者串 | [36] Generating wikipedia by summarizing long sequences（2018） | C（名称错误，需确认节点） | NEEDS_HUMAN_REVIEW |
| 6 | P002_R051 | `Malkov and D` | 目标名为作者串 | [37] Efficient and robust approximate nearest neighbor search using hierarchical navigable small world graphs（2016） | C（名称错误，需确认节点） | NEEDS_HUMAN_REVIEW |
| 7 | P002_R071 | `Thorne and Andreas Vlachos` | 目标名为作者串 | [57] Avoiding catastrophic forgetting in mitigating model biases in sentence-pair classification with elastic weight consolidation（2020） | C（名称错误，需确认节点） | NEEDS_HUMAN_REVIEW |

七条的正文引用编号均与 References 条目编号一致、候选标题均逐字出现在条目原文中；但当前目标实体名不是标题，**机器不据此自动确认关系**，`human_decision` 均为 `null`，需人工逐条核对后修正实体名/别名或映射并记录决定。

## 4. 与 73 条候选关系、479 条 review_items 的关系

- 候选关系（全量 19 篇，按论文）：P002 7、P004 9、P005 2、P006 3、P007 2、P008 12、P010 3、P016 4、P017 26、P018 5，合计 **73**（作者列表型 66、DOI 型 7）。P001–P003 内的 73 中 7 条即上表七条。
- 原 shadow `review_items`（全量 19 篇）共 **479** 条：`schema_issue` 271（其中 252 条 `R10 category_missing`、18 条 `self_named_entities`、1 条 `unmapped`）；`citation_matching` 208（205 条无候选、3 条有候选标题）。按论文 P001 1、P002 20、P003 40。
- 对账键 `paper_id + relation_id`：252 条 review_items 有 `related_relation_ids` 字段但全部为 `[]`，其余 227 条无该字段；所有 479 条的 JSON 文本中**没有任何** `Pxxx_Rxxx` 关系编号；关系级重叠 **0**，73 条候选均无对应 review_item，479 条 review_items 均无候选关系外键，去重并集 **552 条记录**（73 + 479 − 0；不是 552 条待复核关系）。
- 语义归类：与已建关系语义直接相关 0；与引用覆盖（缺 CITES 边）相关 208；实体/字段/别名 271（其中别名/命名 18、字段补全 252、未映射条目 1）；证据定位问题 0。重复 `item_id` 0，未发现记录重复或状态冲突（源 review_items 无 `human_decision` 状态字段）。
- 不将 73 与 479 相加为待复核关系数，两组分别由不同复核流程处理。

## 5. 下一个门（仍需人工/后续轮）

1. 人工裁决 7 条 `NEEDS_HUMAN_REVIEW`（补正目标实体名/别名/映射，填写 `human_decision` 与证据）；在此之前不计为通过。
2. 后续扩展机器筛选启发式，覆盖审计发现的 10 条名称红旗（P003_R044、P008_R179、P013_R048、P015_R017、P004_R026、P008_R406、P017_R040、P017_R068、P017_R145、P017_R193），并重跑审计。
3. 对 14 组同篇重复目标名与 P014/P015 的 12 组完全相同参考条目文本做数据源核对（本轮未改）。
4. 479 条 review_items（含 208 条缺失引用边）单独进入后续人工复核/解析修复，不与关系级 73 条合并。
5. 未连接 Neo4j、未生产导入、未做 Hybrid+KG 消融。

## 6. 本轮验证

- 新增测试 6 项：`tests/test_shadow_cites_review_audit.py`；定向 `6 passed`；全量 `425 passed, 0 failed`（`storage/logs/s32_pytest.log`）。
- 审计前后 shadow `P001_auto.json` / `P002_auto.json` / `P003_auto.json` md5 校验一致；输入哈希清单 `storage/logs/s32_input_manifest.json`。
