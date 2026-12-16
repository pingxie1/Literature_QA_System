# 阶段 1–3 优化基线记录

运行日期：2026-12-16。运行时模型：本地 BAAI/bge-m3 与 BAAI/bge-reranker-v2-m3；模型权重只在本地，未上传 Git。离线评测未调用 LLM。

## 阶段 1：输入快照

评测集使用现有 P002 开发集（5 题）与 held-out（5 题），未将 held-out 用于调参。输入 SHA-256：

| 文件 | SHA-256 |
|---|---|
| `s24_gold.json` | `8188a4e24524fc3c6d841d6f8dc91b6c511640a148270ea17e06fea7f9d86e8e` |
| `s29_heldout.json` | `0146c913e572b26544b51e1b08c40456a09b1a1ed6ec4fd57856fd32c8d7a965` |

切块版本为 `v3_s30`。本机索引 `storage/vector_db/indexes/v3_s30/vector_index.json` SHA-256 为 `a015120dfce032a7dbb70155858fc06d694d567a0e6af1e543a8f16459e9e9f4`（86,661,260 bytes）。逐题 top-30、gold rank、耗时、摘要和输入哈希保存在本机忽略目录 `storage/logs/phase123_retrieval_dev_heldout.json`；包含本地运行产物的目录不会提交。

## 阶段 2：真实检索对比

Recall 分母沿用金标 chunk 数（dev 13、held-out 5）；nDCG 为二元相关性 NDCG@10；MRR 使用首个 gold 排名；耗时为单题端到端检索耗时，CPU 及本机环境，不应直接与其他机器比较。

| 集合 | 方法 | Recall@5 | Recall@10 | MRR | nDCG@10 | 平均耗时 |
|---|---|---:|---:|---:|---:|---:|
| dev | BM25 | 5/13 | 7/13 | 0.5248 | 0.4934 | 0.020 s |
| dev | BGE-M3 vector | 7/13 | 10/13 | 0.7167 | 0.7030 | 0.722 s |
| dev | Hybrid (RRF) | 5/13 | 7/13 | 0.6400 | 0.5243 | 0.419 s |
| dev | Hybrid + reranker | 8/13 | 9/13 | 0.7400 | 0.6916 | 28.744 s |
| held-out | BM25 | 3/5 | 4/5 | 0.5393 | 0.5893 | 0.016 s |
| held-out | BGE-M3 vector | 3/5 | 5/5 | 0.5422 | 0.6442 | 0.380 s |
| held-out | Hybrid (RRF) | 5/5 | 5/5 | 0.5800 | 0.6809 | 0.388 s |
| held-out | Hybrid + reranker | 4/5 | 5/5 | 0.8333 | 0.8712 | 30.261 s |

这是 10 题的小样本基线，不是总体显著性结论。Reranker 在 dev 提高 top-5 gold 数，在 held-out 降低一个 gold 命中；MRR/nDCG 提高但推理耗时高。因此保留为可配置阶段，不能据此断言所有场景都优于 Hybrid。所有模式按同一查询扩展实现；检索限定到题目对应论文。S30/旧报告的金标诊断仍指出个别自动 gold 需要人工复核。

重跑命令：

```bash
python scripts/evaluate_retrieval_modes.py --sets dev,heldout --output storage/logs/phase123_retrieval_dev_heldout.json
```

脚本每个 query/mode 都原子写盘；中断后用相同参数追加 `--resume` 可从已完成行续跑。续跑会校验数据集、chunk version、索引哈希和模型标识。

扩到 19 篇自动题集时可运行 `--sets 19`；应先人工核验 gold 题目与证据块，再把该结果作为正式留出评测。

## 阶段 3：shadow 图谱校验

对本机 `data/graph/v2/_shadow/P*_auto.json` 执行 R1–R13 auto profile：**19 篇、2059 entities、1916 relations、0 errors、0 validator warnings**。逐文件 SHA-256 和具体问题在本机 `storage/logs/phase123_shadow_validation.json`。生成报告记录 479 个 review item；其中 252 是抽取生成时 warning 数，不等同于当前 validator warnings。

重跑命令：

```bash
python scripts/validate_shadow_graphs.py
```

随后用 `scripts/import_shadow_graph_mock.py` 运行适配与内存导入演练：2059 个实体通过，1916 条关系中 1307 条写入 mock、609 条被运行时 `validate_relation` 拒绝；再次导入时 2059 个实体和 1307 条关系保持 unchanged。拒绝条目主要涉及证据不足/无法定位及 CITES 证据约束，逐项原因保存在本机 `storage/logs/phase123_shadow_mock_import.json`。这表明结构 validator 与运行时关系校验仍存在口径差异。

校验通过不等于关系已由人确认。479 个 review item 仍待复核，Neo4j 未配置；因此本轮没有将 shadow 图谱导入生产库，也没有运行 Hybrid vs Hybrid+KG 问答消融。图谱阶段完成了可追溯自动抽取、逐篇结构校验、schema 转换和 mock 幂等性演练；人工审查、修复 609 条拒绝原因、Neo4j 导入和 KG 增益实验仍是下一步。
