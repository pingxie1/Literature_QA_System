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

### 关系抽查

下表按 **Agent 预审** 统计，未独立人工复核关系样本。每类按名称键固定种子抽 40 条，PROPOSES、APPLIED_TO 全抽。样本未发现 PROPOSES 与 USES 混淆。95% Wilson 下界仅反映样本量，不涵盖审阅者的系统性偏差。

| 类别 | 正确 / 样本 | 人工确认 | 仅 Agent | 预审准确率 | Wilson 下界 |
| --- | ---: | ---: | ---: | ---: | ---: |
| PROPOSES | 56 / 56 | 0 | 56 | 100% | 0.9358 |
| APPLIED_TO | 68 / 68 | 0 | 68 | 100% | 0.9465 |
| USES | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| USES_DATASET | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| EVALUATES_WITH | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| AUTHORED_BY | 40 / 40 | 0 | 40 | 100% | 0.9124 |
| CITES | 40 / 40 | 0 | 40 | 100% | 0.9124 |

共 370 行，人工确认 6 行（均为引用提示），仅 Agent 预审 364 行，待确认 0 行。回写脚本首次应用 6 行，再次执行应用 0 行，冲突 0 行。人工结论优先，未解决的不确定样本不计为正确。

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
