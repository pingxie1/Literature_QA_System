# 定义与术语检索通道验收记录

2026-12-24 · [实施计划](DEFINITION_CHANNEL_PLAN.md)

## 使用方式

默认关闭。将 `config.yaml` 下的 `retrieval.definition_channel.enabled` 设为 `true` 并重建运行时，即可在 `hybrid` 和 `hybrid_kg` 中使用本地索引。仅需要单次试用时可以保留配置原值，调用下列接口。

```python
from src.pipeline.qa_pipeline import build_runtime

pipe = build_runtime()
try:
    hits = pipe.retrieve("RAG 使用什么检索器和生成器？", "hybrid", 5, "P002",
                         definition_channel=True, record_stages=True)
    for hit in hits:
        print(hit.result_id, hit.child.metadata.get("pdf_pages"))
    print(pipe.last_definition_decision)
finally:
    pipe.close()
```

图谱复用需要在本机选择 `NEO4J_DATASET_ID=curated_v3`、`NEO4J_CURATED_DIR=data/graph/curated/v3`，同时启用 `use_kg_defined_as`。本次验收通过进程内配置选择 v3，保留用户原有配置。仅在图谱就绪且条目、原文与页码均匹配时优先采用图证据。断库、空库和缺边时保留本地候选。启用通道但本地索引缺失、版本错配、文件哈希或原文锚点失效时，启动会报错。

`max_slots` 默认 2。单术语占 1 个位置，多个组件按角色各取一条。指标补位保留原首位。原先已进入前五的定义沿用原编号，合并检索来源。新插入的块使用 `def:<chunk_id>`。图谱回指的定义也按文本原子块计分，可通过 `graph_relation_id` 与 `retrieval_paths` 查看图谱贡献。引用显示使用项目原有的 400 字符摘录，检索结果的 `content` 与 `evidence` 保留完整原文。

## 离线构建

| 切块版本 | 论文数 | 定义条数 | 方法 | 检索器和生成器 | 指标 | 原文与页码核验通过 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `v3_s30_pages`，当前激活 | 19 | 121 | 42 | 2 | 77 | 121 |
| `v3_s30_pages_p020`，图谱构建 | 20 | 132 | 44 | 2 | 86 | 132 |

用原始解析块重新执行 `locate_quote`，两套产物的证据均由单个原子块覆盖。20 篇版本连续两次重建的 JSONL SHA-256 均为 `67c921b8d3c56ad1a00e2a0fa46fd8ad67224ac8aa885fcf37fddaf25c5b51a3`。跨块、缺页码等候选的明细保存在各自的 `build_report.json` 中。定位验证只证明证据来自原文，不能代替对定义语义的人工复核。尤其是只报告指标名称的原句，不足以支持补写计算公式。

### 本机 Neo4j

20 篇抽取通过图谱校验，错误 0，警告 0。独立投影 `curated_v3` 回读 2,443 个逐篇实体和 2,456 条业务关系，冲突 0。另有 278 个全局概念节点及 370 条 `INSTANCE_OF`。导入后只读复验了原有 v1（81 个实体、71 条关系）和 v2（2,441 个实体、2,454 条关系），均与各自的清单一致。当前只有以下两个高置信组件定义同时满足方法实体绑定及同句独立共现要求。

| 关系 | 源方法 | 架构 | 原文块 | PDF 页码 |
| --- | --- | --- | --- | ---: |
| `P002_R118` | DPR | Bi-Encoder | `P002:c0028` | 3 |
| `P002_R119` | BART-large | seq2seq transformer | `P002:c0032` | 3 |

在本机 `litqa-local` 实例上，`hybrid_kg` 两条命中均携带对应图关系编号。关闭客户端再检索，前五个块编号与连接时一致。当前激活版本仍是 19 篇，第 20 篇未进入在线文本索引。

## 检索实验

按 `eval/gold.json` 的 `split` 分组，以题为单位计算平均值。使用本机 BGE-M3、bge-reranker-v2-m3、`hybrid`、每路候选深度 30、Top-5。开发集对真实重排后的全候选快照复算插槽，另用完整流程复核首题。留出集直接调用两次 `retrieve`，对同一问题的相同候选复用重排分数。

| 数据与配置 | Recall@5 | nDCG@5 |
| --- | ---: | ---: |
| 开发集 34 题，关闭 | 0.7882 | 0.6812 |
| 开发集，仅方法与组件 | 0.7956 | 0.6932 |
| 开发集，含指标 | 0.8544 | 0.7303 |
| 留出集 14 题，关闭 | 1.0000 | 0.7887 |
| 留出集 14 题，含指标 | 1.0000 | 0.7887 |

- 开发集 20 道非定义题的前五名全部不变。34 题中没有单题 Recall@5 或 nDCG@5 下降。额外探针 17 道正例意图正确，14 道负例误触发 0 次。
- `s24:Q1` 中 `P002:c0028` 原排第 18，重排分数为 0.12255。开启后 DPR 和 BART-large 的原句分别排第 1 和第 2。原第 5 位的金标块 `P002:c0021` 被替换，此题金标覆盖由 2/4 增至 3/4。
- 留出集完成 5 题后，已有命中的来源合并遇到 RRF 字典无法哈希，评测中断。修复只改变来源去重方式，保留原始分数和名次。复核 34 条开发集排序及决策均与此前一致，再从第 6 题恢复。原始记录保存在 `storage/logs/definition_interrupted.json`，续跑记录保留首次代码签名。每题只保留一次完整对比，未以留出题调整规则或阈值。
- 留出集最终有 14 个不同的题目编号。前 5 条与中断前记录逐项一致。1 题的前五个块编号发生变化，14 题的两项指标均无退化。

## 在线问答复核

仅在问答验收阶段调用在线大模型，禁用缓存。首轮双组件问题的回答引用了两条额外证据，程序校验通过，但未满足最小引用要求。为此仅在命中定义时增加分句作答、每个事实选一条直接证据的提示。复验时，架构题遇到上述来源合并异常，修复后接续执行。最终 3 题均正常作答，引用校验无错误、无警告，全部引用均落在 PDF 第 3 页。

| 提问 | 最终答复要点 | 引用编号 |
| --- | --- | --- |
| RAG 使用什么检索器和生成器？ | 检索器基于 DPR，生成器使用 BART-large | `def:P002:c0028`、`def:P002:c0032` |
| DPR 是什么架构？ | bi-encoder | `vector:P002:c0028` |
| 什么是 BART-large？ | 4 亿参数的预训练 seq2seq Transformer | `vector:P002:c0032` |

后两题沿用已进入前五的向量命中编号。以上为小样本实测，未评估所有定义或在线模型多次采样的一致性。

## 复现及核查

```powershell
$env:PYTHONUTF8 = '1'
python -X utf8 scripts/build_definitions.py --export-review
python -X utf8 scripts/build_definitions.py --chunks-version v3_s30_pages_p020
python -X utf8 scripts/extract_graph.py --version v3 --all --chunks-version v3_s30_pages_p020
# 首次构建及首次写库时执行下列两条，已有投影可直接验证
python -X utf8 scripts/build_curated_graph.py --version v3
python -X utf8 scripts/import_curated_graph.py --version v3 --execute
python -X utf8 scripts/build_curated_graph.py --version v3 --validate-only
python -X utf8 scripts/import_curated_graph.py --version v3 --verify-only
python -X utf8 scripts/evaluate_definition_channel.py --split dev --top-k 5
python -X utf8 -m pytest -o addopts= -q --tb=short
```

核验表使用 `--apply-review storage/logs/definition_review.csv` 回写，`verified_by` 取 `none`、`Agent`、`human` 或 `reject`。重建后需要重新核对该版本的清单。切块、生成的索引、图谱和日志都保存在本机。

留出集脚本检测到已有完整记录时拒绝重复运行，`--resume` 只适用于配置和题序一致的未完成记录。在线问答脚本 `python -X utf8 scripts/verify_definition_answers.py --execute` 会使用项目配置的真实模型，禁用回答缓存。其余构建和检索评测不调用在线模型。

最终全量测试通过 859 项。对照执行前保存的 SHA-256，`data/graph/curated/v1`、`data/graph/curated/v2`、`data/graph/v2/_shadow` 和 `data/chunks/ACTIVE` 共 29 个文件未发生变化。`ChunkingConfig` 保持原样。

本地日志位于 `storage/logs/`，包括 `definition_dev.json`、`definition_dev_no_metrics.json`、`definition_heldout.json`、`definition_answers.json`、`definition_live.log`、`definition_verify.log`、`definition_final_pytest.log`。