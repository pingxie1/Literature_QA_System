# 图谱入库前关系质量修复（第一步）：

# P001–P003 试点与全量 609 条 mock 导入拒绝诊断

日期：2026-12-16。分支：`codex实施上文里阶段123的优化`。本轮只做离线调查、adapter 修复与 mock 导入复核；**未连接 Neo4j、未导入生产图谱、未修改 shadow/人工/extraction 产物、未推送或合并分支**。

## 1. 结论摘要

- 全量 19 篇 shadow 图谱（2059 entities、1916 relations）在修复前的 mock 导入中：1307 条写入、**609 条被运行时拒绝**，重复导入保持幂等但同样拒绝 609 条。
- 609 条拒绝**全部是 `CITES` 关系**，根因是 `graph_artifact_to_models` 适配器固定取第一条证据：CITES 的 artifact 有两条证据——正文引用标记（如 `$[1]$`、`Kulis, 2013`，长度 3–11 字符）和完整参考文献条目（长度 38–832 字符）。适配器把引用标记放进 `Relation.evidence`，后一条参考条目只留在 metadata，导致运行时 `validate_relation` 以「证据过短」或「CITES 必须带有明确引用证据」拒绝。属于 **adapter 字段映射缺陷**，不是源 shadow 关系缺少证据，不需要放宽阈值、删关系或补造证据。
- 修复方式：`graph_artifact_to_models` 对 CITES 优先从原始多条证据中选择 **参考文献条目原文**（`source_field=references` 或 `section=References`，多条取最长；无参考条目时才取满足 12 字符的原证据），其它关系类型维持取第一条非空证据；`Relation.metadata.evidence` 保留全部原始证据与定位。运行时校验规则、阈值（`<8`、CITES `<12`）未做任何修改。
- 修复后：全量 19 篇 **1916/1916 条关系写入 mock、0 拒绝**，重复导入 2059 entities / 1916 relations 全部 unchanged、0 新建、0 拒绝。
- P001–P003 试点：227 条关系中修复前 57 条被拒（结构校验 0 error/0 warning），修复后 **227/227 通过 mock**；其中 50 条为纯 adapter 映射问题（`FIXED_BY_ADAPTER`），**7 条仍标记 `NEEDS_HUMAN_REVIEW`**（目标 Paper 实体名是作者串或 DOI，机器无法确认语义/命名，不计作已通过）。
- 全量测试：**419 passed, 0 failed**（原 410 + 新增 9）。

## 2. 609 条全量拒绝分类（修复前）

数据来源：`storage/logs/shadow_mock_import_baseline.json` 与 `shadow_mock_import_baseline_rejections.json`（新脚本 `--legacy-evidence-first` 诊断模式复跑；与原始脚本 `phase123_shadow_mock_import.json` / 本轮保存的 `shadow_mock_import_baseline_original.json` 的 1307 写入 / 609 拒绝完全一致）。

### 2.1 计数口径

- 每条被拒关系在 `primary_categories` 中**只计 1 次**：按 `relation_processor.validate_relation` 的校验错误顺序，并叠加端点存在性与证据定位检查，按优先级 `关系端点不存在 > 证据过短或缺失 > CITES 证据不满足专门约束 > 证据无法定位或来源信息不足 > 其他校验或映射问题` 归入首个命中类别。
- 同一关系命中多个原因时，另在 `overlap_categories` 中分别累计，因此 overlap 各项之和可大于拒绝总数；`primary_categories` 各项之和必须等于 `rejected_total`。
- 本轮 609 条：`primary_categories_sum = 609`，`overlap` 中 CITES 约束 609、证据过短 514；514 条同时命中两个原因。

### 2.2 原因分布（全量 609）

| 原因类别 | 主分类计数（每条计 1 次） | 重叠命中计数（可多因） | 说明 |
|---|---:|---:|---|
| 证据过短或缺失 | 514 | 514 | 所选证据为引用标记，长度 < 8 字符（占位文本 0、证据列表为空 0） |
| CITES 证据不满足专门约束 | 95 | 609 | 全部 609 条为 CITES；其中 95 条长度 8–11 字符，只触发 CITES `<12` 约束；514 条 <8 同时触发两条 |
| 证据无法定位或来源信息不足 | 0 | 0 | 609 条所选证据均带 section / block_id / source_location / quote_anchor 等定位字段；仅 page 为空（shadow 产物原状） |
| 关系端点不存在 | 0 | 0 | 所有被拒关系两端实体均存在于所在 shadow 文档 |
| 其他校验或映射问题 | 0 | 0 | 无 PROPOSES/USES 角色冲突、同端点点等问题 |
| **合计** | **609** | — | 主分类合计 609；类型全部为 CITES |

### 2.3 按关系类型

| 关系类型 | 总关系数 | 被拒 | 通过 |
|---|---:|---:|---:|
| CITES | 1654 | 609 | 1045 |
| USES | 243 | 0 | 243 |
| PROPOSES | 19 | 0 | 19 |
| **合计** | **1916** | **609** | **1307** |

### 2.4 按论文

| 论文 | 关系总数 | 被拒 | 主分类：证据过短或缺失 | 主分类：CITES 专门约束 |
|---|---:|---:|---:|---:|
| P001 | 58 | 1 | 0 | 1 |
| P002 | 82 | 53 | 40 | 13 |
| P003 | 87 | 3 | 0 | 3 |
| P004 | 124 | 27 | 21 | 6 |
| P005 | 64 | 4 | 0 | 4 |
| P008 | 553 | 279 | 234 | 45 |
| P011 | 67 | 31 | 25 | 6 |
| P012 | 74 | 25 | 20 | 5 |
| P014 | 61 | 1 | 0 | 1 |
| P016 | 75 | 2 | 0 | 2 |
| P017 | 215 | 161 | 153 | 8 |
| P018 | 48 | 22 | 21 | 1 |
| 其余 7 篇（P006/P007/P009/P010/P013/P015/P019） | 408 | 0 | 0 | 0 |
| **合计** | **1916** | **609** | **514** | **95** |

## 3. 根因确认与 adapter 修复

- 逐条检查 609 条被拒关系：每条 `evidence` 均为 2 项，第 1 项为正文引用标记（`$[1]$`、`Kulis, 2013` 等），第 2 项为 `source_field=references` 的完整参考文献条目，长度全部 ≥ 12（最短 38，中位 207 字符），且标题/编号与目标 Paper 实体对应。不存在缺少可用证据的拒绝。
- 修复文件：`src/knowledge_graph/graph_artifact_adapter.py`
  - 新增 `select_relation_evidence(evidence_rows, relation_type)`：CITES 优先选参考文献条目（多条取最长）；无参考条目时选满足 12 字符的原证据项；非 CITES 维持首条非空证据。
  - `graph_artifact_to_models` 使用该选择函数；`metadata.evidence` 仍保存全部原始证据；未改 `Relation` 模型、`relation_processor` 阈值和 `validators` R1–R13。
  - 示例：`P002_R017` 旧值为 `$[1]$`（5 字符，被拒），修复后为 `[1] Payal Bajaj, ... MS MARCO: ... arXiv:1611.09268.`（375 字符），为原始证据逐字引用。

## 4. P001–P003 试点逐篇结果

结构校验命令：`scripts/validate_shadow_graphs.py --papers P001,P002,P003 --output storage/logs/shadow_graph_validation_pilot_p001_p003.json`
结果：3 篇、237 entities、227 relations、**0 errors、0 warnings**。

| 论文 | entities | relations（PROPOSES/USES/CITES） | 结构校验 | 修复前 mock（写入/拒绝） | 拒绝拆分（主分类） | 处理结论 | 修复后 mock（写入/拒绝） | 待人工复核 |
|---|---:|---|---|---|---|---|---:|---:|
| P001 | 59 | 58（1/9/48） | 0/0 | 57 / 1 | CITES 专门约束 1 | 1 `FIXED_BY_ADAPTER` | 58 / 0 | 0 |
| P002 | 83 | 82（1/15/66） | 0/0 | 29 / 53 | 证据过短 40；CITES 专门约束 13 | 46 `FIXED_BY_ADAPTER` + 7 `NEEDS_HUMAN_REVIEW` | 82 / 0 | 7 |
| P003 | 95 | 87（1/20/66） | 0/0 | 84 / 3 | CITES 专门约束 3 | 3 `FIXED_BY_ADAPTER` | 87 / 0 | 0 |
| **合计** | **237** | **227（3/44/180）** | **0/0** | **170 / 57** | **40 + 17 = 57** | **50 FIXED + 7 NEEDS_HUMAN_REVIEW** | **227 / 0** | **7** |

（P001 修复前写入 57 条、拒绝 1 条；三篇合计写入 170、拒绝 57。）

逐条拒绝记录保存在本机 `storage/logs/shadow_mock_import_pilot_before_rejections.json`（57 条，每条含 paper_id、relation_id、relation_type、源/目标实体、原始完整证据、证据定位、拒绝原因、原因类别、是否需人工复核）；修复后 `shadow_mock_import_pilot_after_rejections.json` 为 0 条。

## 5. 人工复核清单（NEEDS_HUMAN_REVIEW）

试点中 57 条拒绝经 adapter 修复后均可通过 mock 运行时，但以下 **7 条**的目标 Paper 实体 `canonical_name` 形似作者列表或 DOI，未能作为被引文献标题与参考文献条目对应，属于语义/实体命名问题，**不由 adapter 自动修复，也不判定为通过**：

| # | paper_id | relation_id | 目标实体 canonical_name（问题） | 参考文献条目要点 | 状态 |
|---|---|---|---|---|---|
| 1 | P002 | P002_R025 | `Ugur Guney, Volkan Cirik, and Kyunghyun Cho`（作者串） | [10] SearchQA 论文条目 | NEEDS_HUMAN_REVIEW |
| 2 | P002 | P002_R034 | `doi: 10.1162/tacl _ a _ 00030`（DOI 串） | [19] Generating sentences by editing prototypes | NEEDS_HUMAN_REVIEW |
| 3 | P002 | P002_R042 | `Kingma and Jimmy Ba`（作者串） | [28] Adam: A method for stochastic optimization | NEEDS_HUMAN_REVIEW |
| 4 | P002 | P002_R043 | `Toutanova, Llion Jones, ...`（作者串） | [29] Natural Questions（Kwiatkowski et al.） | NEEDS_HUMAN_REVIEW |
| 5 | P002 | P002_R050 | `Liu*, Mohammad Saleh*, ...`（作者串） | [36] Generating Wikipedia by Summarizing Long Sequences | NEEDS_HUMAN_REVIEW |
| 6 | P002 | P002_R051 | `Malkov and D`（作者串） | [37] Malkov & Yashunin（HNSW 论文） | NEEDS_HUMAN_REVIEW |
| 7 | P002 | P002_R071 | `Thorne and Andreas Vlachos`（作者串） | [57] Thorne & Vlachos | NEEDS_HUMAN_REVIEW |

- 清单（机器）：`storage/logs/shadow_graph_pilot_review_checklist.json`
- 清单（阅读）：`storage/logs/shadow_graph_pilot_review_checklist.md`
- 字段：`status`（固定 `NEEDS_HUMAN_REVIEW`）、`paper_id`、`relation_id`、`relation_type`、`source_entity`、`target_entity`、`raw_evidence`（原始完整证据）、`evidence_location`（定位字段）、`rejection_reasons`（旧证据选择下拒绝原因）、`rejection_category`、`human_review_reason`、`reference_text`、`adapter_after_fix_accepted`、`suggested_action`、`machine_verified=false`、`human_decision=null`、`human_note=null`。
- 报表口径：`human_review.counted_as_imported_pass=false`、清单 `counted_as_passed=false`；7 条不计入已通过，也不从 shadow 中删除。
- 说明：按同一启发式，全量 19 篇当前有 73 条候选语义复核标记（`shadow_mock_import_after_full.json` 的 `human_review.needs_human_review=73`）；本轮只对 P001–P003 试点生成清单，其余 66 条不在试点范围，不视为已通过或已处理。
- 现有 shadow 的 `review_items` 未被改动：全量仍为 479 条，试点 61 条（P001 1、P002 20、P003 40）。

## 6. 修复前后导入统计与幂等性

全量 19 篇：

| 指标 | 修复前（原始/旧证据选择） | 修复后（当前 adapter） |
|---|---:|---:|
| papers | 19 | 19 |
| entities_input | 2059 | 2059 |
| relations_input | 1916 | 1916 |
| 首次导入 entities_created | 2059 | 2059 |
| 首次导入 relations_created | 1307 | 1916 |
| 首次导入 relations_rejected | 609 | 0 |
| 二次导入 entities_unchanged | 2059 | 2059 |
| 二次导入 relations_unchanged | 1307 | 1916 |
| 二次导入 relations_created / rejected | 0 / 609 | 0 / 0 |
| 导入后 mock relation_count | 1307 | 1916 |
| unresolved review_items | 479 | 479 |
| needs_human_review（不计为通过） | 73 | 73 |

试点 P001–P003：实体 237 → 237；关系首次写入 170 → 227，拒绝 57 → 0；二次导入 unchanged 170 → 227，新建 0，拒绝 0；`review_items_unresolved=61` 不变；7 条 `NEEDS_HUMAN_REVIEW` 不计为通过。

所有运行均使用 `Neo4jClient(uri="mock://shadow-import-dry-run")`，报告 `production_import_performed=false`；shadow 文件只读，未覆盖。

## 7. 代码、命令与本机产物

代码改动：
- `src/knowledge_graph/graph_artifact_adapter.py`：CITES 证据选择修复。
- `src/knowledge_graph/shadow_import_audit.py`（新增）：论文筛选、拒绝分类、逐条记录、汇总、人工复核判定与清单渲染。
- `scripts/import_shadow_graph_mock.py`：新增 `--paper`、`--papers`、`--rejections-output`、`--review-checklist`、`--legacy-evidence-first`（仅诊断），保留全量默认模式与原有输出字段，新增分类/人工复核字段。
- `scripts/validate_shadow_graphs.py`：支持 `--paper` / `--papers`，其余默认行为不变。
- `tests/test_shadow_import_audit.py`（新增，9 项）。

复现命令：

```bash
# 试点结构校验
python scripts/validate_shadow_graphs.py --papers P001,P002,P003 \
  --output storage/logs/shadow_graph_validation_pilot_p001_p003.json

# 修复后试点导入 + 逐条拒绝（0 条）+ 人工复核清单
python scripts/import_shadow_graph_mock.py --papers P001,P002,P003 \
  --output storage/logs/shadow_mock_import_pilot_after.json \
  --rejections-output storage/logs/shadow_mock_import_pilot_after_rejections.json \
  --review-checklist storage/logs/shadow_graph_pilot_review_checklist.json

# 复现修复前 57 / 609 条拒绝分类（只读诊断，不用于正式导入）
python scripts/import_shadow_graph_mock.py --papers P001,P002,P003 --legacy-evidence-first \
  --output storage/logs/shadow_mock_import_pilot_before.json \
  --rejections-output storage/logs/shadow_mock_import_pilot_before_rejections.json
python scripts/import_shadow_graph_mock.py --legacy-evidence-first \
  --output storage/logs/shadow_mock_import_baseline.json \
  --rejections-output storage/logs/shadow_mock_import_baseline_rejections.json

# 修复后全量
python scripts/import_shadow_graph_mock.py \
  --output storage/logs/shadow_mock_import_after_full.json \
  --rejections-output storage/logs/shadow_mock_import_after_full_rejections.json
```

本机机器报告（`storage/logs/`，均被 `.gitignore` 忽略，不提交大体积 shadow 数据）：
- `shadow_mock_import_baseline_original.json`：修复前原始脚本全量结果。
- `shadow_mock_import_baseline.json` / `shadow_mock_import_baseline_rejections.json`：全量 609 条分类与逐条记录。
- `shadow_mock_import_after_full.json` / `shadow_mock_import_after_full_rejections.json`：修复后全量结果。
- `shadow_graph_validation_pilot_p001_p003.json`：试点结构校验。
- `shadow_mock_import_pilot_before.json` / `shadow_mock_import_pilot_before_rejections.json`：试点修复前 57 条拒绝。
- `shadow_mock_import_pilot_after.json` / `shadow_mock_import_pilot_after_rejections.json`：试点修复后结果。
- `shadow_graph_pilot_review_checklist.json` / `.md`：试点 7 条 `NEEDS_HUMAN_REVIEW` 清单。

## 8. 测试结果

- 新增测试：`tests/test_shadow_import_audit.py` 9 项，覆盖 adapter CITES 证据选择与 metadata 保留、证据不补造、拒绝原因分类与多因重叠计数、论文筛选解析与文件过滤、端点/证据定位映射、人工复核启发式与清单字段、校验脚本论文筛选、mock 导入幂等与 CLI 修复前后行为。
- 定向测试：`E:/anaconda/python.exe -m pytest tests/test_shadow_import_audit.py -q` → **9 passed**。
- 全量测试：`E:/anaconda/python.exe -m pytest -q` → **419 passed, 0 failed**（日志：`storage/logs/phase_graph_review_pytest.log`）。
- 图谱相关既有测试（`tests/test_knowledge_graph.py`、`tests/test_p001_shadow.py`）随全量通过。

## 9. 剩余阻塞项与下一步

1. **P002 有 7 条 `NEEDS_HUMAN_REVIEW`**：目标 Paper 实体名为作者串/DOI 等（见 §5 清单）。需人工确认是否对应参考文献条目并修正实体 canonical_name/aliases 或关系端点；在人工裁决前不计为已通过，不应进入生产图谱。
2. **全量 19 篇还有 66 条同启发式候选语义复核项**（全量 73 条减去试点 7 条），待后续扩大到全量复核时逐篇生成清单。
3. **shadow 原有 479 个 review_items（试点 61 个）未处理**：本轮只处理 mock 导入拒绝关系，未改 shadow 复核项与人工产物。
4. **未连接 Neo4j、未做生产导入、未做 Hybrid+KG 消融**；仍受本地未配置 Neo4j 与人工复核未完成阻塞。
5. 分支改动未推送、未合并；模型权重、索引、数据产物、`.env` 未进入 Git。
