# S30：切块与索引专项（离线、可复现）

分支：`exp/s30-retrieval-index`（自 `main@a714a3e17ec8fd49aacc92322d6fb7eafaed8b31` 拉出）。
未修改模型权重、语料与人工金标；未调用任何在线 LLM/API。
验收结论：**PASS（按门槛 1 的「明确修复 c0028」条款）**，仅保留方案 A1（`substantive90`），方案 B 未过线。

## 结论摘要

| 项 | 基线（S29 / v3_s24） | S30（A1 / v3_s30） | 判定 |
| --- | ---: | ---: | --- |
| dev gold Recall@5 | 9/13 | 9/13 | 持平 |
| dev 事实点覆盖 | 12/13 | 12/13 | 持平 |
| dev MRR | 0.7400 | 0.7400 | 持平（门槛 ≥0.7400） |
| held-out gold Recall@5 | 4/5 | 4/5 | 持平 |
| held-out 事实点覆盖 | 9/10 | 9/10 | 持平 |
| held-out MRR | 0.8333 | 0.8333 | 持平（门槛 ≥0.8333） |
| 合并 10 题（Recall / 事实点 / MRR） | 13/18、21/23、0.7867 | 13/18、21/23、0.7867 | 持平（门槛 ≥0.7867） |
| 19 篇 38 题 top5 / top30 / MRR | 33/38、36/38、0.6544 | 33/38、36/38、0.6545 | 不回归 |
| `P002:c0028` | `indexable=False`，不在 BM25 池 | `indexable=True`，BM25 第 7，Q1 重排后第 18 | **修复达标** |
| `P002:c0055` | Q4 重排第 30（0.1087） | 同左 | 未解决（方案 B 无过线变体） |
| 全量测试 | 404 passed | **410 passed** | 通过（+6 项） |

改动前/后全量测试均 0 failed；基线文件 `v3_s24` 与旧根索引 `storage/vector_db/vector_index.json` 未被覆盖（md5 与 `storage/logs/s30_baseline_hashes.txt` 一致）。

## 1. 诊断事实（只读，`scripts/probe_s30_index_diag.py`）

诊断输出：`data/evaluation/s30_index_diag.json`。

- `v3_s24` 共 6423 块（子块 4613 + 引用条目 1810），父块 1372，可索引 3493。
- 被 `min_indexable_chars=180` 挡在索引外的子块 1120 个：按类型 paragraph 966 / formula 103 / table_caption 31 / figure_caption 19 / table 1。
- 966 个 paragraph 的分类：`substantive_short_prose 168`、`appendix_boilerplate_or_appendix_text 517`、`non_sentence_fragment 157`、`url 79`、`short_prose_below_90 76`、`footnote_or_affiliation_note 57`、`author_or_affiliation 37`、`email 25`、`too_few_words 4`；zone 分布 body 353 / appendix 493 / footnotes 120。
- **c0028**：102 字符，zone=body，block `P002:B0024`，章节 `2.2 Retriever: DPR`，父块 `P002:p0010`（1216 字符）。原文：
  `The retrieval component $p _ {\eta}(z|x)$ is based on DPR [26]. DPR follows a bi-encoder architecture:`
  是完整定义句，仅因长度不足被丢弃，不是噪声。
- **c0055**：487 字符，3 个片段，含 99 字符重叠前缀，章节 `3.4 Fact Verification`；句尾承载「In both cases we report label accuracy.」。Q4 基线 top5 为 `c0093 0.9499 / c0084 0.9018 / c0062 0.8823 / c0094 0.8669 / c0045 0.8484`，c0055 排第 30、分数 0.1087。
- **19 篇 38 题 5 条未进 top5**：`P010:datasets`（gold c0145，rank30 无）、`P018:datasets`（c0054，rank30 无）、`P011:metrics`（c0056，第 7）、`P013:metrics`（c0082，第 28）、`P018:metrics`（c0074，第 8）。其中 P010/P018 的自动 gold 块文本不含题面实体名（MMLU/CRAG），属自动 gold 构造问题，不是切块/索引缺陷。

## 2. 方案 A1（保留）：`substantive_short_min_chars: 90`

**变量**：`src/chunking/packer.py::is_substantive_short_paragraph` + 配置 `chunking.substantive_short_min_chars=90`。
仅当同时满足以下条件时，正文区 paragraph 可低于 180 入索引：

1. `zone == "body"`（附录/脚注/作者区一律排除）；
2. 长度 ≥ `min_chars`（默认 90，仍满足原 `min_indexable_chars=180` 的优先路径）；
3. 无 `@`、无 `http`；
4. 以 `. ! ? :` 结尾（非残片）且以大写/`$•-–—`/数字开头；
5. 英文词（`[A-Za-z]{2,}`）≥6 且小写词 ≥3；
6. 含实体/技术锚点：缩写 `[A-Z]{2,}` 之一、`$`、数字 `\d`、或句中的首字母大写专名。

**效果**：`v3_s30` 与 `v3_s24` 的 chunk id、正文、父块完全一致，仅 129 个 body paragraph 由 `indexable=False` 翻为 `True`（3622 可索引，+3.69%），没有删除或改写任何块。129 块中 P002 占 4 个（c0028、c0036、c0072、c0073），其余分布在 18 篇；全部为 paragraph、zone=body，长度 90–180（中位 143）。

**c0028 修复证据**：
- 旧 `v3_s24`：不在可索引集合，BM25 top60 无命中；
- 新 `v3_s30`：BM25 查询扩展后 **第 7 名**（池内 60 条），Q1 hybrid 重排后进入 top30 **第 18 名**（此前不在结果中）；
- 人工核对：内容为 RAG 检索器使用 DPR 双编码器的完整定义句；新增 129 块中无任何块进入 dev/held-out/19 篇 48 次评估的 top5（仅 c0028 以 gold 身份出现在 Q1 top30 第 18）。
- 人工抽查的边界样本：P001 c0009/c0053/c0054/c0055（开放域 QA 与数据集定义句）、P003 c0078–c0080（LLM 评估维度 bullet）、P002 c0036（测试时近似方式定义句）均为实质内容；保留 2 个 `Document 1/2:` 示例片段（P002 c0072/c0073）与 bullet 句，属于正文例句，未进入任何 top5、未造成回退。

## 3. 方案 B（未保留）：c0055 定义句切块变体

`scripts/probe_s30_c0055.py` 在 Q4 上用同一重排器对 5 个变体打分（门槛为基线 top5 第 5 名 0.8484；输出 `data/evaluation/s30_c0055_screen.json`）：

| 变体 | 字符数 | 重排分数 | 相对门槛 |
| --- | ---: | ---: | --- |
| V0 原 c0055 | 487 | 0.1087 | 低于 |
| B1 去 99 字符重叠前缀 | 388 | 0.0066 | 低于 |
| B2 段尾 1 句（含 label accuracy） | 40 | 0.0458 | 低于 |
| B3 段尾 2 句 | 213 | 0.0111 | 低于 |
| B4 段尾 3 句 | 388 | 0.0066 | 低于 |

所有变体均远低于门槛，修改切块无法修复 c0055；按要求不保留，并将「c0055 仍为 Q4 第 30 名」列为未解决项。S29 已否定的重排输入/融合/窗口方向不再重试。

## 4. 版本化索引与运行性能

- 切块：`data/chunks/v3_s30/{chunks.jsonl,parents.jsonl,build_report.json}`，`ACTIVE=v3_s30`；`v3_s24` 保留。
- 向量索引：`storage/vector_db/indexes/v3_s30/vector_index.json`（3622 条，83 MiB = 86,661,260 字节；旧根索引 80 MiB = 83,612,470 字节，+3.6%）；旧 `storage/vector_db/vector_index.json` 保持基线内容未动。
- manifest：`chunk_count=3622`，与当前 `load_config()` 计算的 expected manifest 完全相等；运行时日志无「内存中重建」，确认复用版本化索引。
- 父子块：v3_s30 4613 个 child 的 `parent_id` 全部命中父块且反向 `child_ids` 包含对应子块（异常 0）；父块 `parents.jsonl` md5 与 v3_s24 相同（`4a2934a870e934cd202460154563a528`）；`build_report.checks`：reconstruct_failures 0、child_without_parent 0。
- 耗时：`build_chunks.py --version v3_s30` 约 3 s；`build_vector_index.py --version v3_s30` 重新编码 3622 条 **1167 s**（19.5 min，227 批）；评估脚本复用 3493 条基线向量 + 编码 129 条新块，加载 22.84 s（基线 23.35 s）。
- 单题检索（hybrid、candidate_k=30、top5）：dev 均值 34.41 s（基线 34.49 s）、held-out 36.85 s（基线 36.60 s）、19 篇 39.49 s；未数量级恶化。
- 重建命令：
  `E:/anaconda/python.exe scripts/build_chunks.py --version v3_s30`
  `E:/anaconda/python.exe scripts/build_vector_index.py --version v3_s30`
- 回滚命令（不删产物）：`echo v3_s24 > data/chunks/ACTIVE`；新代码在 `indexes/v3_s24/` 不存在时自动回退读取旧根索引 `storage/vector_db/vector_index.json`。

## 5. 测试与脚本

- 新增 `tests/test_s30_short_index_policy.py` 6 项：c0028 真实文本接受、噪声/非 body 区拒绝、89/90 长度边界、`pack_children` 仅正文实质短段入索引且索引文本含章节路径、父子块/索引文本未改写、manifest 一致性与旧配置被 `check_artifacts` 拒绝、版本化索引路径与配置默认值。
- 全量：`E:/anaconda/python.exe -m pytest -q` → **410 passed, 0 failed**（基线 404 + 6）。
- 评估脚本：`scripts/probe_s30_index_diag.py`（只读诊断）、`scripts/probe_s30_index_eval.py`（三组离线 A/B）、`scripts/probe_s30_c0055.py`（B 变体筛选）；结果文件在 `data/evaluation/`（git 忽略）。

## 6. 未解决项与下一步建议

1. **c0055**：Q4 仍缺 label accuracy 定义句，切块变体与 S29 重排变体均失败；建议后续考虑段落级/多向量检索或对指标定义句做专门的块级摘要索引（需另立方案，不在本轮范围）。
2. **19 篇 2 题未进 top30**（P010:datasets、P018:datasets）：自动 gold 的实体名未出现在 gold 块文本中，建议修订自动评测集构造而非改切块。
3. 新增可索引块仅使 c0028 进 top30 第 18，未进 top5；若要让「检索器」类问题引用 c0028，需要重排/生成侧方案（受本轮约束不能放宽 rerank）。
