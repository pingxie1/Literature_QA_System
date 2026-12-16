# 阶段 C 验收报告：知识图谱离线质量收口（不连接 Neo4j）

日期：2026-12-17。分支：`opt/phase-c`，起点 `7bc1703343ed726a0b3feee8e3eaf7401f68ba62`（父分支 `codex实施上文里阶段123的优化`）。
代码/测试提交：`acf1d67`（解析/审计修复）、`79248bd`（测试）；本报告与 `docs/OPT_LOG.md` 随最终文档提交入库。
**状态：PASS_WITH_OPEN_ITEMS**（C1–C3 离线交付完成；剩余人工判断事项已完整登记、不自动确认，且原 shadow 图谱未回写/未重生成）。

约束确认：未安装/启动/连接 Neo4j，未执行生产导入；未调用在线 LLM；未修改任何模型权重、gold 数据、语料、切块产物、正式向量索引或 `data/graph/v2/_shadow` 图谱产物；未修改任何 `verified=false` / 人工 verdict，未伪造人工结论；未放宽关系证据、引用校验或名称匹配门槛；`human_decision` 全部保持 `null`、`machine_verified=false`；未提交 `docs/CONVERSATION_SUMMARY.md`（保持未跟踪）；未提交权重/索引/日志/缓存/临时脚本；未触碰 `main`、未改写历史、未对任何分支 force push。

## 1. 完成情况总览

| 子项 | 内容 | 结果 | 提交/产物 |
| --- | --- | --- | --- |
| C1 | 只读盘点 19 篇 1810 条 `reference_entry`，修复可复现的解析/规范化缺陷；208 条 `citation_matching` review_items 四类分类 | 完成；机器内存复跑 matched **1654→1691**，review_items **208→146**；208 条分类为 66/97/42/3 | `acf1d67`：`src/extraction/references_parser.py`、`src/extraction/cites_channel.py`、`src/knowledge_graph/phase_c_audit.py` |
| C2 | 10 条已知名称红旗统一清单；14 组同篇重复目标名与 12 组跨论文相同参考条目文本归因 | 完成；10 条红旗 ID 与旧审计完全一致；14 组分类 8/5/1；12 组全部为 P014+P015 共享参考条目；仅登记不合并不删除 | 同上；输出 `shadow_phase_c_name_red_flags.*`、`shadow_phase_c_duplicates.*` |
| C3 | 全量人工复核包（7 焦点 + 73 候选 + 10 红旗 + 14 重复组 + 12 跨论文组 + 208 分类 + 271 其他 review_items） | 完成；479 条 review_items 对账一致；全部 `human_decision=null`、`machine_verified=false`；0 条人工决定已记录 | `shadow_phase_c_review_package.*`（本机 `storage/logs/`，gitignore 不入库） |
| C4 | 回归/审计测试、全量 pytest、日志与报告 | 完成；**471 passed, 0 failed, 0 skipped, 0 errors（83.98 s）**（旧基线 445 + 新增 26） | `79248bd`；本报告 + `docs/OPT_LOG.md` |
| CLI | `scripts/audit_shadow_cites_review.py` 新增 `--phase-c`（默认行为不变） | 完成；旧输出 `AUDIT_COMPLETE_PENDING_HUMAN_DECISION ... s31_matches_report=True blind_spot_relations=10` 保持；新增输出 8 个阶段 C 文件 | `acf1d67` |

## 2. 修改文件清单

- 代码（`acf1d67`）：
  - `src/extraction/references_parser.py`：出版年份候选排除 URL/www/arXiv 标识/DOI 与页码范围；修复机构作者（`LangChain (2024)` / `OpenAI. 2023`）、姓名介词前缀（`Van der Maaten` / `De Cao` / `Le Scao`）、姓名缩写（`W.-t. Yih` / `P.-S. Huang` / `Quoc V. Le`）、`et al.`、作者段判定与反向格式续块（`P016#62` 仍取 Yih 2016，不把 GPT-3 续块当作者）。`parse_reference` 仍是严格解析，解析不到就返回 `None` 落 review，不硬补。
  - `src/extraction/cites_channel.py`：引用姓氏正则支持介词前缀并增加姓名边界（防 `while Ram` 被截成 `le Ram`）；纯年份 narrative 分支保留多词姓氏（`Van der Maaten and Hinton 2008`）。
  - `src/knowledge_graph/phase_c_audit.py`（新增）：C1 分类、C2 红旗注册表与重复归因、C3 复核包汇总、内存 `build_cites` 复跑对比、Markdown/JSON 输出与 `run_phase_c_audit`/`write_phase_c_outputs`。
  - `scripts/audit_shadow_cites_review.py`：仅新增 `--phase-c` 可选分支，默认输出不变。
- 测试（`79248bd`）：
  - `tests/test_cites_numeric.py`：P002 数字引用基线 66→68（解析修复后 `[7]`/`[25]` 两条参考文献可解析并匹配）；新增 arXiv/页码/URL 年份、arXiv-only 不胡猜、机构/多词姓氏/缩写、反向续块、多作者匹配等正反例测试。
  - `tests/test_cites.py`：新增多词介词姓氏与词边界反例测试。
  - `tests/test_phase_c_audit.py`（新增）：208 分类计数与样本证据、10 红旗固定 ID/flags、14 重复组/12 跨论文组与不合并断言、C3 复核包汇总与 `human_decision=null`、只读 SHA 不变、输出落盘与 CLI `--phase-c` 测试。
- 文档：`docs/OPT_PHASE_C_REPORT.md`（本文件）、`docs/OPT_LOG.md`（追加阶段 C 记录）。

## 3. 前后数量对比（原 shadow 未回写；新数字为内存复跑）

- 原 shadow 图谱（`data/graph/v2/_shadow`）保持原样：CITES 关系合计 1654、`citation_matching` review_items 合计 208；SHA 在校验前后一致。
- 解析修复后内存复跑 `build_cites` 全 19 篇：matched 合计 **1691**（+37），review 数合计 **146**（-62）；1810 条参考文献中旧解析失败 32 条、身份年份/姓氏错误约 183 条，修复后无法解析/歧义/未被引用项均落 review，不建边。

| 论文 | 旧 shadow CITES | 内存复跑 matched | 变化 | 旧 shadow citation_matching | 新复跑 review 数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| P001 | 48 | 48 | 0 | 0 | 0 |
| P002 | 66 | 68 | +2 | 3 | 1 |
| P003 | 66 | 72 | +6 | 18 | 12 |
| P004 | 100 | 100 | 0 | 1 | 1 |
| P005 | 48 | 48 | 0 | 3 | 3 |
| P006 | 31 | 40 | +9 | 20 | 2 |
| P007 | 48 | 51 | +3 | 14 | 8 |
| P008 | 546 | 549 | +3 | 27 | 24 |
| P009 | 32 | 32 | 0 | 3 | 3 |
| P010 | 66 | 78 | +12 | 41 | 17 |
| P011 | 57 | 57 | 0 | 0 | 0 |
| P012 | 62 | 62 | 0 | 0 | 0 |
| P013 | 44 | 44 | 0 | 6 | 6 |
| P014 | 49 | 49 | 0 | 3 | 3 |
| P015 | 43 | 43 | 0 | 1 | 1 |
| P016 | 63 | 64 | +1 | 7 | 5 |
| P017 | 201 | 201 | 0 | 45 | 45 |
| P018 | 37 | 38 | +1 | 4 | 3 |
| P019 | 47 | 47 | 0 | 12 | 12 |
| **合计** | **1654** | **1691** | **+37** | **208** | **146** |

说明：
- 新复跑 review 数包含未被引用/无法解析/同姓同年歧义等所有 review，口径不完全等同于旧 `citation_matching`；表仅作机器复跑对比，原 shadow 未重新生成。
- P010 旧 2 条已匹配边（`P010_CITED010` Clark 2018、`P010_CITED069` Richardson 2013）在修复后因同姓同年重复条目（Clark 2018 两条、Richardson 2013 两条）被识别为歧义而改落 review，同时新增 14 条可确定匹配，净 +12。歧义项不硬连边，留待人工核对。
- P017 的旧 2 条 `, OpenReview.net` 目标名不会因 C1 被自动修正；它们登记于 C2 红旗并留待人工。

## 4. C1：208 条 citation_matching 只读分类

| 类别 | 数量 | 说明 |
| --- | ---: | --- |
| `resolvable_parser_or_normalization` | **66** | 有明确对应，解析/规范化修复后可匹配并建边（仅内存验证，未回写 shadow） |
| `reference_exists_body_match_failed` | **97** | 参考条目存在但正文匹配失败（不硬补；含 P017 39 条、P010 旧未引用项等） |
| `unresolvable_external_missing_or_noise` | **42** | 外部引用/缺编号/参考缺条/PDF 切块缺失/日期或方法名等非引用噪声 |
| `needs_human_semantic_judgment` | **3** | 同姓同年多候选，需人工语义判断 |
| **合计** | **208** | 与旧 shadow citation_matching 总数一致 |

可证明的修复证据（`resolvable_parser_or_normalization=66` 的子类型）：
- `missing_number_entry_recovered` **6**：如 P002_REV003→`P002_R007`（`[7]` Clark 2017）、P002_REV004→`P002_R025`（`[25]` Joulin 2015）、P018_REV005→`P018_R009`（第 10 条）。
- `identity_key_corrected` **31**：如 P003_REV009→`P003_R034`（旧键错，新姓氏 `Microsoft` 2023）。
- `reference_entry_now_matched` **27**：如 P010_REV006→`P010_R011`（`Fink, 2005`）、P016_REV006→`P016_R049`（`Van der Maaten and Hinton 2008`）。
- `surname_normalized_with_particles_or_org` **2**：如 P016_REV008→`P016_R049`（`Van der Maaten` 2008）。
- 需人工语义判断 3 条：`P005_REV004`（Li 2024 两候选）、`P019_REV011`（Ren 2020 两候选）、`P019_REV013`（Mihaylov 2018 两候选）。

## 5. C2：10 条名称红旗与重复归因

- 统一红旗清单共 **10** 条关系（全部 `review_flag_status=ISOLATED_PENDING_HUMAN_REVIEW`，仅隔离/待审，不自动拒绝/改名/合并；不改变旧 `machine_screen` 的 73 条 `NEEDS_HUMAN_REVIEW` 统计）：
  - `author_year_surname` 4：`P003_R044`（Kuratov 2024）、`P008_R179`（Jiang 2023）、`P013_R048`（Saad-Falcon 2023）、`P015_R017`（Das 2017）。
  - `single_token_name` 1：`P004_R026`（Ghazvininejad）。
  - `url_in_name` 1：`P008_R406`（`Code Link: https://github.com/juexinwang/scGNN`）。
  - `edge_punctuation_fragment` 4：`P017_R040`、`P017_R193`（`, OpenReview.net`）、`P017_R068`（`, Virtual Event / Ljubljana, ...`）、`P017_R145`（`, 21330–21341`）。
- 同篇重复目标名 **14 组 / 28 条关系**：
  - `source_data_duplicate` **8**：P002_R032/R033、P008_R134/R135、P008_R222/R223、P008_R444/R445、P008_R471/R472、P011_R038/R039、P012_R037/R038、P012_R058/R059。
  - `identity_unclear` **5**：P008_R205/R206、P008_R455/R456、P012_R030/R031、P015_R013/R014、P016_R040/R041。
  - `parser_duplicate_or_misattribution` **1**：P017_R040/R193（实为 Das 2018 与 Yu 2023 两篇被旧解析器都截成 `, OpenReview.net`）。
- 跨论文完全相同参考条目文本 **12 组**，全部为 `P014+P015` 共享条目；按共享来源重复登记，保留各论文独立 CITED 实体，不自动跨论文合并。
- 所有重复组 `human_decision=null`、`machine_verified=false`、`auto_merged=false`、`auto_deleted=false`；无确定性依据不合并/不删除。

## 6. C3：全量人工复核包

| 项目 | 数量 |
| --- | ---: |
| P002 焦点 `NEEDS_HUMAN_REVIEW` 关系 | 7（P002_R025/R034/R042/R043/R050/R051/R071） |
| 候选关系（名称形似作者列表/DOI） | 73 |
| 10 条名称红旗关系 | 10 |
| 同篇重复目标名组 | 14 |
| 跨论文相同参考条目组 | 12 |
| `citation_matching` review_items 分类 | 208 |
| 其他 review_items（元数据/命名/未映射） | 271 |
| review_items 合计（与 reconciliation 对账） | 479 / 479 |
| 已记录人工决定 | **0** |

每项均包含 `relation_id`/`entity_id`（或组内条目）、论文、源/目标实体或文本、引用标记与参考文献条目证据、当前机器判断、建议核对问题；全部 `human_decision=null`、`machine_verified=false`。shadow 证据 `page` 为 null，复核包未补造 PDF 页码，使用 block_id/chunk_ids/quote_anchor 定位。原图谱数据未修改。

## 7. 测试与验证

- 全量：`python -m pytest` → **471 passed, 0 failed, 0 skipped, 0 errors（83.98 s）**；旧基线 445，新增 26 项测试，1 项旧断言按解析修复后的真实行为更新（P002 66→68）。
- 阶段 C 定向：`tests/test_cites.py`、`tests/test_cites_numeric.py`、`tests/test_p001_shadow.py`、`tests/test_shadow_cites_review_audit.py`、`tests/test_phase_c_audit.py` 全部通过。
- 只读审计 CLI：
  - `python scripts/audit_shadow_cites_review.py`（旧行为）→ `AUDIT_COMPLETE_PENDING_HUMAN_DECISION papers=['P001', 'P002', 'P003'] relations=227 mock_pass=227 needs_human=7 unreviewed=220 human_confirmed=0 candidate_relations=73 review_items=479 overlap=0 s31_matches_report=True blind_spot_relations=10`。
  - `python scripts/audit_shadow_cites_review.py --phase-c` → `PHASE_C_AUDIT_COMPLETE_PENDING_HUMAN_DECISION classifications=208 categories={...66/97/42/3} red_flags=10 flag_counts={...4/1/1/4} duplicate_target_groups=14 cross_paper_identical_reference_groups=12 review_package={...7/73/10/14/12/208/271/479/479/0}`；输出 8 个文件到 `storage/logs/shadow_phase_c_*`（gitignore，不入库）。
  - 运行前后 `data/graph/v2/_shadow/*` SHA-256 全部一致。
- 既有 shadow 审计断言（227 关系、73 候选、479 review_items、10 blind spots）保持不变，`test_shadow_cites_review_audit.py` 未修改且通过。

## 8. 仍待人工项（不在本轮自动确认）

- P002 焦点 7 条 `NEEDS_HUMAN_REVIEW` 关系（3 条作者列表名、1 条 DOI 名、1 条截断作者名等）。
- 73 条候选关系（66 条作者列表名 + 7 条 DOI 名）。
- 10 条名称红旗关系（隔离待审）。
- 14 组同篇重复目标名（8 组数据源重复、5 组实体身份不清、1 组解析误归）与 12 组 P014/P015 跨论文相同参考条目。
- 208 条 citation_matching 分类中：97 条参考存在但正文匹配失败、42 条无法补齐/噪声、3 条同姓同年歧义；66 条规则修复项需确认后在未来重新生成 shadow 时才会生效。
- 271 条其他 review_items（252 元数据分类缺失、18 命名/别名、1 未映射抽取条目）。
- 尚未有人工 verdict，`docs/CONVERSATION_SUMMARY.md` 未提交。

## 9. NOT_RUN

- Neo4j 真实连接/启动/导入与生产导入（阶段 C 明确不连接 Neo4j）。
- 在线 LLM 调用（未调用任何在线模型）。
- Hybrid+KG 端到端检索评测（阶段 C 范围外）。
- 用 PDF 真实页码补全 shadow 证据（shadow `page` 为 null，本轮不补造）。
- 重新生成或回写 `data/graph/v2/_shadow` 图谱（解析修复只做内存复跑验证）。
- 人工裁决/填写 `human_decision`（全部留待人工）；gold 48 题（dev 34 / heldout 14）`verified=false` 未改动。
- 未修改模型权重/gold/语料/切块/正式向量索引/引用规则门槛确认：本轮仅修改 `src/extraction/references_parser.py`、`src/extraction/cites_channel.py` 的解析/引用姓名边界，新增只读 `src/knowledge_graph/phase_c_audit.py` 与 CLI 可选分支；`parse_reference` 严格失败即返回 `None`，C 通道仍必须正文引用与参考文献身份键一致才建边，没有放宽证据、引用校验或名称匹配门槛。
