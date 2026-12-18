# K1 人工复核：实现计划与提示词（WorkBuddy 判定 + CodeBuddy 工程）

> 日期：2026-12-18　范围：先 P001+P002（K1 建议），再扩到 P003 及全量 19 篇
> 原则：**AI 只给建议，`human_decision` 只能由人填写**；`shadow` 原文件一律只读；未决项保持 `null`。

## 0. 现有输入（都在本机，且是只读材料）

| 文件 | 内容 | 条数 |
|---|---|---|
| `storage/logs/shadow_cites_review_p001_p003.json` | `relations`（227 条，P001–P003）、`focus_review_items`（7 条） | 227 / 7 |
| `storage/logs/shadow_graph_pilot_review_checklist.json` | 7 条焦点项的复核清单（含原始证据、建议人工动作） | 7 |
| `storage/logs/shadow_review_items_reconciliation.json` | `candidates.items`（73 条候选，全 19 篇） | 73 |
| `data/graph/v2/_shadow/P0xx_auto.json` | `review_items`（schema_issue / citation_matching） | 479 |
| `docs/SHADOW_CITES_EVIDENCE_AUDIT_PILOT.md` 等 | 审计结论（只读参考） | — |

分批建议（按条数，控制单批规模）：

| 批次 | 内容 | 条数 | 说明 |
|---|---|---|---|
| B0 | 焦点 7 条（P002_R025/R034/R042/R043/R050/R051/R071） | 7 | 一次做完，最先要的 |
| B1 | 73 条候选按论文分：P002 7、P004 9、P005 2、P006 3、P007 2、P008 12、P010 3、P016 4、P017 26、P018 5 | 73 | P017 拆 2 批（≤15/批） |
| B2 | 479 条 review_items 按论文分（P001 1、P002 20、P003 40、P004 26、P005 20、P006 39、P007 36、P008 35、P009 14、P010 53、P011 11、P012 13、P013 19、P014 16、P015 14、P016 20、P017 60、P018 16、P019 26） | 479 | 每批 ≤20 条；P001–P002 先做（21 条） |

## 1. 五步计划（S1–S5）

### S1 导出复核工作表（脚本，CodeBuddy / Loomy）
产出 `scripts/export_review_worksheet.py`，只读 4 个输入，输出到 `storage/logs/review_worksheets/`：
- `<批次>.md`（人读：每条一个小标题 + 字段表 + 证据原文引用块）
- `<批次>.json`（回填骨架：`human_decision` / `human_note` / `reviewer` / `reviewed_at` 全为 `null`）
- `manifest.json`：输入文件 sha256、生成时间、条数

每条必含字段：
`paper_id, relation_id（review_item 用 item_id）, relation_type, source_entity{entity_id,canonical_name,aliases}, target_entity{…}, evidence（≤600 字）, block_id, section, reference_entry（CITES 才有）, machine_screen_status, suggestion:null, suggestion_reason:null, human_decision:null, human_note:null, reviewer:null, reviewed_at:null`

**验收**：md 与 json 的 id 集合、顺序一致；条数 = 输入条数；运行前后 shadow 文件 sha256 不变。

### S2 WorkBuddy 判定初判（AI 建议，不写结论）
设置：工作目录 `D:\毕设\Literature_QA_System`｜模式 **自主工作**｜模型 **DeepSeek-V4-Pro**（次选 GLM-5.2）｜档位 **均衡**（争议大再切极致）｜思考强度 **高**｜上下文 **超长**。
输出到 `storage/logs/review_suggestions/<批次>.suggestions.jsonl`（+ `.md` 摘要）。

建议枚举（`suggestion`）：
- `CONFIRM` — 证据支持，关系成立（若目标名有误，`target_should_be` 写正确标题）
- `REJECT` — 证据不支持 / 不对应
- `NEEDS_MORE_EVIDENCE` — 现有材料不够判断
- `UNSURE` — 材料互相矛盾

**验收**：每条只出现这四值之一；`reason` 必须带原文片段/条号/block_id；`human_decision` 字段没有被写入；处理后的 id 清单齐全。

### S3 人工裁决（你本人）
在工作表 `.json` 里逐条填：
`human_decision ∈ {CONFIRMED, REJECTED, HOLD}`、`human_note`、`reviewer="你的名字"`、`reviewed_at="2026-12-18T…"`。
**只能看工作表 + 原文证据**，不许让 AI 代填。未看的保持 `null`。

### S4 回填 + 校验（脚本，CodeBuddy / Loomy）
产出 `scripts/merge_review_decisions.py`：
- 读 `review_worksheets/*.json` 里已填的 `human_decision`
- 强校验（不通过就报错退出）：`reviewer`、`reviewed_at` 非空；枚举合法；`human_decision` 为空但 `suggestion` 非空 → 直接报错（**防 AI 代判**）
- 输出 `storage/logs/review_decisions_v1.json` + 统计（按 paper：CONFIRMED / REJECTED / HOLD / null）
- 幂等：重复运行结果一致

### S5 产出 curated 产物 + 文档
- 新建 `data/graph/curated/v1/`：只收 `CONFIRMED` 的关系（+ 其端点实体），附 `manifest.json`（来源 shadow sha256、决策统计、生成时间）
- 更新/新增审计字段：`semantic_review_status` 仅在人工判定后改为 `HUMAN_CONFIRMED` / `HUMAN_REJECTED`，其余仍是 `UNREVIEWED`
- 更新 `docs/`：写 `REVIEW_K1_REPORT.md`（统计 + 未决项），同步 `docs/UNIMPLEMENTED.md` 的「尚未形成可导入图谱」表述
- 回归：`pytest -q` 全绿；`git status` 不含 shadow 改动

## 2. 提示词（可直接粘贴）

### 提示词 A · CodeBuddy（写导出/回填脚本）

```
项目工作目录：D:\毕设\Literature_QA_System（Windows，Python 用 E:\anaconda\python.exe）

任务：为「图谱关系人工复核」写两个脚本，只读 shadow 与审计产物，绝不改它们。
先用计划模式出方案，我确认后再切标准模式写代码跑测试。

【脚本 1】scripts/export_review_worksheet.py
只读输入：
  1) storage/logs/shadow_cites_review_p001_p003.json  → 字段 focus_review_items（7 条）、relations（227 条）
  2) storage/logs/shadow_graph_pilot_review_checklist.json → items（7 条）
  3) storage/logs/shadow_review_items_reconciliation.json → candidates.items（73 条，全 19 篇）
  4) data/graph/v2/_shadow/P*_auto.json → review_items（479 条）
输出（只写 storage/logs/review_worksheets/ 下）：
  · 每批一份 <批次>.md（人读：每条一个小标题 + 字段表 + 证据原文引用块，带 block_id 方便 Ctrl+F）
  · 同名 <批次>.json（回填骨架）
  · manifest.json（输入文件 sha256、生成时间、每批条数）
分批：
  B0 = P002_focus（7 条）
  B1 = candidates_<Pxxx>（按 paper 分；P017 26 条拆两批 ≤15 条/批）
  B2 = reviewitems_<Pxxx>（按 paper 分，每批 ≤20 条）
每条字段（json）：
  paper_id, relation_id（review_item 用 item_id）, relation_type, source_entity{entity_id,canonical_name,aliases},
  target_entity{entity_id,canonical_name,aliases}, evidence（≤600 字）, block_id, section,
  reference_entry（CITES 才有）, machine_screen_status,
  suggestion: null, suggestion_reason: null, human_decision: null, human_note: null, reviewer: null, reviewed_at: null
要求：md 与 json 的 id 集合与顺序完全一致；条数与输入完全一致；脚本不得打开任何文件写入 shadow 目录。

【脚本 2】scripts/merge_review_decisions.py
读 storage/logs/review_worksheets/*.json 的 human_decision（只接受 CONFIRMED / REJECTED / HOLD，其他值报错）
强校验：reviewer 非空、reviewed_at 可解析；human_decision 为空但 suggestion 非空 → 报错退出（防 AI 代判）
输出 storage/logs/review_decisions_v1.json（按 relation_id 汇总 + 按 paper 的统计）与 review_decisions_v1.md
幂等：重复运行结果一致

验收：
- pytest -q 全绿；新增单测覆盖：① human_decision 为空但 suggestion 非空 → 报错 ② 非法枚举 → 报错 ③ 重复运行幂等 ④ 导出脚本运行后 shadow 文件 sha256 不变
- 运行 export 后 git status 不得出现 data/graph/v2/_shadow 下任何改动
- 汇报：每批条数、文件路径、耗时、pytest 结果
```

### 提示词 B · WorkBuddy（B0 焦点 7 条，最先跑）

```
你在做「文献知识图谱关系的人工复核初判」。只给建议，不替人拍板。

工作目录：D:\毕设\Literature_QA_System
输入：storage/logs/review_worksheets/P002_focus.md（或同名 .json）
输出：storage/logs/review_suggestions/P002_focus.suggestions.jsonl（每行一条）+ 同名 .md 摘要

任务：逐条判断这 7 条 P002 的 CITES 关系。
背景：审核已发现目标实体 canonical_name 是作者串或 DOI，不是被引文献标题；证据里给出正文引用标记和参考文献条目原文。
你的判断：这条引用关系是否成立？若成立，被引文献的正确标题是什么？

每条输出 JSON：
{"relation_id":"…","suggestion":"…","reason":"…","target_should_be":"…或null","confidence":"high|medium|low"}

suggestion 只许四选一：
  CONFIRM             证据能确认引用成立（target_should_be 写被引论文正确标题）
  REJECT              证据不支持（标记与条号不对应），或目标根本不是被引文献
  NEEDS_MORE_EVIDENCE 有疑点、现有材料不足以判断
  UNSURE              材料互相矛盾

硬约束（违反即失败）：
1) 不得读写 data/graph/v2/_shadow/ 下任何文件；不得写入 human_decision 字段
2) 不得补造证据或页码；page 为 null 就写 null
3) reason 不超过 80 字，必须引用原文片段 / 条号 / block_id
4) 不确定就写 UNSURE，不要猜
5) 结尾列出「已处理 relation_id 清单」，与我核对有没有漏
```

### 提示词 C · WorkBuddy（B1 候选关系，按 paper 一批）

```
（前置同上：工作目录、只读、输出目录）

输入：storage/logs/review_worksheets/candidates_<Pxxx>.md
任务：这些是启发式筛出的「目标实体名可疑」候选关系（作者列表型 / DOI 型）。
逐条按给出的证据（evidence / reference_entry / block_id）判断引用是否成立、被引文献标题是什么。
输出：storage/logs/review_suggestions/candidates_<Pxxx>.suggestions.jsonl，格式同上一条提示词。
这 73 条里有 7 条与 P002_focus 重叠：直接沿用你看过的结论，不要重复劳动（但要在 reason 里注明）。
若一条目标的名字在参考文献条目里找不到对应标题，写 REJECT 并说明缺什么。
```

### 提示词 D · WorkBuddy（B2 review_items 479 条，按 paper 一批 ≤20 条）

```
（前置同上：工作目录、只读、输出目录）

输入：storage/logs/review_worksheets/reviewitems_<Pxxx>.md
这些不是「关系判定」，是抽取产物的复核项（issue_type = schema_issue / citation_matching）。
逐条给 suggestion：
  CONFIRM_KEEP        当前写法可保留
  CONFIRM_FIX         需修正，并在 proposed_fix 写清修法（例：canonical_name 去中文括注；合并同一实体的两种说法改 alias）
  REJECT              该条目本身无效
  NEEDS_MORE_EVIDENCE 材料不够
输出 jsonl：{"item_id":"…","suggestion":"…","reason":"…","proposed_fix":"…或null"}

硬约束同上：不改 shadow、不写 human_decision；reason 必须落到原文/字段；不确定写 UNSURE。
先做 reviewitems_P001 + reviewitems_P002（共 21 条），做完汇报再继续。
```

### 提示词 E · CodeBuddy（验收与报告）

```
项目：D:\毕设\Literature_QA_System
读 storage/logs/review_decisions_v1.json，做只读校验并写报告：
1) 统计按 paper 的 CONFIRMED / REJECTED / HOLD / 未复核 数，以及全量合计
2) 断言：所有非空 human_decision 都有 reviewer 与 reviewed_at；没有任何 suggestion 被当成 decision
3) 断言：data/graph/v2/_shadow 下文件 sha256 与 storage/logs/s32_shadow_md5_before.txt 相同（未被改动）
4) 产出 docs/REVIEW_K1_REPORT.md（草稿）：口径、统计表、未决项清单（逐条列 id）
5) 检查 docs/UNIMPLEMENTED.md 中「尚未形成可直接导入的人工复核图谱」的表述是否需同步更新，指出具体行
不要修改任何数据文件；只写报告。
```

## 3. 判完之后的登记口径（别搞混）

- 7 条焦点项 + 73 条候选 = **关系级**复核 → 填 `human_decision` ∈ {CONFIRMED, REJECTED, HOLD}
- 479 条 review_items = **抽取项级**复核 → 填 `human_decision` ∈ {CONFIRMED, REJECTED, HOLD}（与关系级分开，**不能相加**）
- 只有 `CONFIRMED` 的才进 `data/graph/curated/v1/`；`HOLD` 与 `null` 一律不进，原 shadow 不变

内容由AI生成

---
AIGC:
  Label: "1"
  ContentProducer: 001191340100MA8QP9WJ5400000
  ProduceID: 77abebc4-3c5f-4b7e-8bb7-214eca5610b9:ee390753-0812-4c2c-aee5-a1ecf35c16ac
  ReservedCode1: ""
  ContentPropagator: 001191340100MA8QP9WJ5400000
  PropagateID: 77abebc4-3c5f-4b7e-8bb7-214eca5610b9:ee390753-0812-4c2c-aee5-a1ecf35c16ac
  ReservedCode2: ""
---
