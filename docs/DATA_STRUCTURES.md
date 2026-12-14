# 数据结构

模块之间只传递下面这些对象。字段定义在 `src/schemas/`。

## Paper

| 字段 | 含义 |
| --- | --- |
| paper_id | 文献编号 |
| title / authors / year / abstract | 题录 |
| source_file | 正文位置，不把正文塞进对象 |
| review_status | `unreviewed`、`FAIL`、`PASS_WITH_REVIEW`、`PASS` |
| dataset | `formal` 或 `mock` |

`review_status` 对齐质量复核说明，不另造“已审核”之类的状态。

- `FAIL`：自动检查失败或仍有 A 级项，不能下游处理。
- `PASS_WITH_REVIEW`：自动检查未失败，但仍有 B 级待办。本系统按需求将其作为可进入正式流程的结论。
- `PASS`：A 级为 0 且没有待处理 B 级项。
- `formally_admissible()` 要求 `dataset == formal` 且复核结论为 `PASS` 或 `PASS_WITH_REVIEW`。

门禁集合定义在 `src/schemas/paper.py` 的 `FORMAL_REVIEW_STATUSES`，可按质量规范收紧。
没有任何函数会把状态改成 `PASS`。抽取 JSON 里的 `quality_report` 也不能代替复核结论；适配器默认写成 `unreviewed`。

## Chunk

`chunk_id`、`paper_id`、`content`、`section`、`page`、`block_type`、`metadata`。

`block_type`：`paragraph`、`heading`、`table`、`figure_caption`、`formula`、`reference`、`other`。

表格、图注、公式、参考文献不会并进普通段落。

## Entity / Relation

实体类型：`Paper`、`Author`、`Method`、`Task`、`Dataset`、`Metric`。

关系类型：`AUTHORED_BY`、`PROPOSES`、`USES`、`APPLIED_TO`、`USES_DATASET`、`EVALUATES_WITH`、`CITES`。

`PROPOSES` 与 `USES` 不能混用。每条关系都要有可追溯证据。`CITES` 的证据不能是“见原文”这类占位语。名称相近的实体不会被自动合并，只按 `entity_id` 对齐。同一 `relation_id` 若换了证据，导入会拒绝覆盖，以便保留多条证据。

## RetrievalResult / AnswerResult

`source_type`：`vector`、`bm25`、`graph`。图谱结果的 `chunk_id` 可以为空。

答案状态：`answered`、`insufficient_evidence`、`error`。

`citations` 由程序按证据生成，包含证据 ID、文献 ID、章节和页码。页码只来自证据元数据。模型文本里的“第 99 页”或伪造文献编号不会被采纳。
