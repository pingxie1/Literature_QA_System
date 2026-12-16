# 阶段 B 验收报告：检索诊断、RRF 修复与向量检索加速

日期：2026-12-16。分支：`opt/phase-b`（自合并后的 `53ec0c5` 拉出）。
串行基线运行时 `git_head=53ec0c5dab70059039714c70f0cb46d87758fcec`、`git_dirty=false`；之后阶段 B 提交为 `4f59084`（B2）与 `84d8f93`（B6），本报告、`docs/OPT_LOG.md` 与 `eval/baselines/retrieval_*_phase_b_serial.*` 随最终文档提交入库。
未调用真实 LLM，未连接 Neo4j，未修改任何模型权重；未触碰 `main`、`opt/phase-a`、`exp/*`；未提交 `docs/CONVERSATION_SUMMARY.md`（保持未跟踪）；未提交权重/索引/存储/日志/缓存；未进入阶段 C/E；未合并 `opt/phase-b`。

## 1. 完成情况总览

| 任务 | 内容 | 结果 | 提交/产物 |
| --- | --- | --- | --- |
| B0/B5 | dev/heldout × global/paper × 4 模式串行干净延迟基线（含 embed/vector_search/bm25/graph/fuse/rerank/parent_expand 拆分） | 完成；指标与阶段 A 一致，延迟不受并行争用影响 | `eval/baselines/retrieval_global_phase_b_serial.json/.csv`、`eval/baselines/retrieval_paper_phase_b_serial.json/.csv`；逐题明细在本机忽略目录 `storage/logs/retrieval_{global,paper}_phase_b_serial.full.json` |
| B1/H1 | vector vs hybrid 逐题/逐论文诊断、配对 bootstrap、等权 BM25 噪声机制核查、dev-only 融合变体模拟 | 完成；确认 BM25 等权融合在部分题上引入噪声，但 dev 变体无一通过质量门槛，默认 RRF 保持不变 | 本报告 §3；无生产默认变更 |
| B2 | 修复 `rrf_fusion` 合并 `entity_ids` 时重复读取 `chosen[identity]` 的缺陷 + 回归测试 | 完成；旧行为丢实体 ID，新行为按各路并集去重 | `4f59084`：`src/fusion/rank_fusion.py`、`tests/test_fusion.py`（新增 3 测试） |
| B6 | 优化 `InMemoryVectorStore` 纯 Python 余弦检索，保持 top-k 顺序/分数/并列处理 | 完成；真实索引 192 行 top30 0 偏差、分数最大差异 0.0；`vector_search` 约 90× 加速 | `84d8f93`：`src/embedding/vector_store.py`、`tests/test_embedding.py`（新增 5 测试） |
| 验证 | 全量 pytest、权重清单校验 | 全绿 | **445 passed（84.47 s）**；`freeze_model_manifest.py --verify` OK 21/21 |

## 2. 串行基线（B0/B5）

### 2.1 运行方式与元数据

两次评测串行独占运行，期间未运行 pytest 或其他重任务；不覆盖阶段 A 的 `eval/baselines/retrieval_*_phase_a.*` 文件。

```bash
python scripts/evaluate_retrieval_modes.py --sets dev,heldout --scope global --modes bm25,vector,hybrid,hybrid_rerank --output eval/baselines/retrieval_global_phase_b_serial.json --summary-only
python scripts/evaluate_retrieval_modes.py --sets dev,heldout --scope paper  --modes bm25,vector,hybrid,hybrid_rerank --output eval/baselines/retrieval_paper_phase_b_serial.json --summary-only
```

- 耗时：global 39m50s，paper 32m48s；`runtime_load_seconds`：global 24.358，paper 25.753。
- 两份报告元数据一致：`schema=2`、`git_head=53ec0c5dab70059039714c70f0cb46d87758fcec`、`git_dirty=false`、`scope=global/paper`、`sets=[dev, heldout]`、`modes=[bm25, vector, hybrid, hybrid_rerank]`、`task_ids=null`、`chunk_version=v3_s30`、`embedding_model=bge-m3`、`reranker_model=BAAI/bge-reranker-v2-m3`、`top_k=30`、`bootstrap_seed=20261216`、`bootstrap_samples=10000`。
- 输入哈希：`models_manifest_sha256=8bfb0220c3aa8a396f2bd3db03399571d92a47f34feb35f535e6ec2fbd1e0205`、`config_sha256=264affe07f824051ce2d984306084370ce862c02a3091c2b431b8e63389b323d`、`index_sha256=a015120dfce032a7dbb70155858fc06d694d567a0e6af1e543a8f16459e9e9f4`、`eval_gold_sha256=ecec1ba06ffa31771cbc9b43a5f12a70c7c5be3903a0be83260b34ef45f49194`、`eval_splits_sha256=a6f823eaa0f5b304d6ef46884fc34edd2fc62bf2dc088196d8f6e815fe697adb`、`gold_sha256=391e75671c41fcd217e1a60fae87bf3c4e26b4378f896b5ed708cb4b8a9437f5`。
- 评测集：dev 34 题 / 42 gold，heldout 14 题 / 14 gold；全部题 `verified=false`，`summary_verified` 为空（无人工复核 verdict，未伪造）。留出集仍为 14 题且已被部分看过（H5 成立，见阶段 A 报告），距 30 题目标缺 16 题。
- 报告为 summary-only：JSON/CSV 只含元数据、汇总、置信区间、配对 bootstrap、分论文结果；逐题 rows/top30 在本机忽略目录 `storage/logs/retrieval_{global,paper}_phase_b_serial.full.json`。

### 2.2 指标结果（与阶段 A 相同口径，全部题）

括号内：R@5/R@10 为 Wilson 95% 区间（按 gold chunk 命中比例）；MRR/nDCG 为 10000 次 bootstrap 95% 区间。

**global（跨 19 篇）**

| 集合 | 方法 | R@5（Wilson 95%） | R@10（Wilson 95%） | MRR（CI 95%） | nDCG@10（CI 95%） | 平均耗时 |
| --- | --- | --- | --- | --- | --- | ---: |
| dev | bm25 | 14/42 (0.2101–0.4845) | 21/42 (0.3553–0.6447) | 0.2739 (0.1680–0.3916) | 0.3209 (0.2047–0.4437) | 0.0212 s |
| dev | vector | 18/42 (0.2912–0.5779) | 22/42 (0.3772–0.6664) | 0.3653 (0.2364–0.5042) | 0.3939 (0.2583–0.5307) | 1.3700 s |
| dev | hybrid | 21/42 (0.3553–0.6447) | 25/42 (0.4449–0.7296) | 0.3818 (0.2552–0.5191) | 0.4221 (0.2949–0.5523) | 1.3933 s |
| dev | hybrid+rerank | 23/42 (0.3995–0.6878) | 28/42 (0.5155–0.7899) | 0.3854 (0.2617–0.5211) | 0.4477 (0.3237–0.5758) | 45.4629 s |
| heldout | bm25 | 5/14 (0.1634–0.6124) | 5/14 (0.1634–0.6124) | 0.2454 (0.0835–0.4385) | 0.2594 (0.0714–0.4736) | 0.0232 s |
| heldout | vector | 8/14 (0.3259–0.7862) | 10/14 (0.4535–0.8828) | 0.4437 (0.2490–0.6531) | 0.4955 (0.2873–0.7018) | 1.4189 s |
| heldout | hybrid | 6/14 (0.2138–0.6741) | 10/14 (0.4535–0.8828) | 0.3559 (0.1769–0.5569) | 0.4270 (0.2401–0.6210) | 1.4615 s |
| heldout | hybrid+rerank | 10/14 (0.4535–0.8828) | 13/14 (0.6853–0.9873) | 0.5203 (0.3210–0.7214) | 0.6165 (0.4491–0.7838) | 47.2735 s |

**paper（限定题目所属论文）**

| 集合 | 方法 | R@5（Wilson 95%） | R@10（Wilson 95%） | MRR（CI 95%） | nDCG@10（CI 95%） | 平均耗时 |
| --- | --- | --- | --- | --- | --- | ---: |
| dev | bm25 | 24/42 (0.4221–0.7088) | 29/42 (0.5397–0.8093) | 0.5203 (0.3871–0.6555) | 0.5609 (0.4275–0.6900) | 0.0208 s |
| dev | vector | 25/42 (0.4449–0.7296) | 33/42 (0.6406–0.8829) | 0.5508 (0.4206–0.6864) | 0.5981 (0.4670–0.7233) | 0.4394 s |
| dev | hybrid | 26/42 (0.4681–0.7500) | 30/42 (0.5643–0.8283) | 0.5693 (0.4380–0.7048) | 0.5943 (0.4672–0.7199) | 0.4524 s |
| dev | hybrid+rerank | 32/42 (0.6147–0.8652) | 36/42 (0.7216–0.9328) | 0.6678 (0.5393–0.7949) | 0.7143 (0.5951–0.8260) | 39.0490 s |
| heldout | bm25 | 10/14 (0.4535–0.8828) | 11/14 (0.5241–0.9243) | 0.3924 (0.2267–0.5805) | 0.4763 (0.3033–0.6543) | 0.0201 s |
| heldout | vector | 13/14 (0.6853–0.9873) | 14/14 (0.7847–1.0000) | 0.6710 (0.4889–0.8452) | 0.7508 (0.6120–0.8880) | 0.4320 s |
| heldout | hybrid | 11/14 (0.5241–0.9243) | 13/14 (0.6853–0.9873) | 0.5984 (0.4055–0.7946) | 0.6735 (0.5000–0.8401) | 0.4509 s |
| heldout | hybrid+rerank | 14/14 (0.7847–1.0000) | 14/14 (0.7847–1.0000) | 0.7167 (0.5595–0.8595) | 0.7887 (0.6739–0.9035) | 39.0067 s |

### 2.3 干净串行延迟拆分（秒/题）

阶段 A 的基线受并行评测 CPU 争用影响；下表为阶段 B 串行基线（`git_dirty=false`）的均值拆分，`total` 为 retrieve 内分项之和，`elapsed` 为评测包裹耗时（含极少量调度开销）。

| 口径 | 集合 | 方法 | embed | vector_search | bm25 | fuse | rerank | parent_expand | total |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| global | dev | bm25 | 0.000000 | 0.000000 | 0.018431 | 0.002101 | 0.000000 | 0.000493 | 0.021029 |
| global | dev | vector | 0.389704 | 0.977505 | 0.000000 | 0.002136 | 0.000000 | 0.000527 | 1.369884 |
| global | dev | hybrid | 0.402053 | 0.969146 | 0.017903 | 0.003522 | 0.000000 | 0.000507 | 1.393143 |
| global | dev | hybrid_rerank | 0.430392 | 0.969621 | 0.018031 | 0.003608 | 44.040498 | 0.000481 | 45.462644 |
| global | heldout | bm25 | 0.000000 | 0.000000 | 0.020435 | 0.002046 | 0.000000 | 0.000523 | 0.023008 |
| global | heldout | vector | 0.395432 | 1.020670 | 0.000000 | 0.002172 | 0.000000 | 0.000488 | 1.418771 |
| global | heldout | hybrid | 0.432183 | 1.006447 | 0.018750 | 0.003434 | 0.000000 | 0.000530 | 1.461357 |
| global | heldout | hybrid_rerank | 0.418261 | 1.006689 | 0.018913 | 0.003295 | 45.825467 | 0.000528 | 47.273166 |
| paper | dev | bm25 | 0.000000 | 0.000000 | 0.018369 | 0.001882 | 0.000000 | 0.000447 | 0.020702 |
| paper | dev | vector | 0.377990 | 0.058390 | 0.000000 | 0.002408 | 0.000000 | 0.000496 | 0.439295 |
| paper | dev | hybrid | 0.371458 | 0.058723 | 0.018316 | 0.003137 | 0.000000 | 0.000545 | 0.452191 |
| paper | dev | hybrid_rerank | 0.370745 | 0.058946 | 0.018332 | 0.003238 | 38.596983 | 0.000498 | 39.048756 |
| paper | heldout | bm25 | 0.000000 | 0.000000 | 0.017857 | 0.001693 | 0.000000 | 0.000394 | 0.019947 |
| paper | heldout | vector | 0.376795 | 0.052157 | 0.000000 | 0.002394 | 0.000000 | 0.000495 | 0.431852 |
| paper | heldout | hybrid | 0.378040 | 0.051704 | 0.017435 | 0.003083 | 0.000000 | 0.000495 | 0.450767 |
| paper | heldout | hybrid_rerank | 0.369107 | 0.051793 | 0.017775 | 0.003242 | 38.563995 | 0.000509 | 39.006433 |

结论：重排主导端到端延迟（约 38.6–45.8 s/题）；不含重排时，global 下 vector 的主要可控耗时为纯 Python `cosine`（约 0.97–1.02 s/题），paper 下由于先按论文过滤仅约 0.05–0.06 s/题；embed 约 0.37–0.43 s/题。B6 针对该瓶颈优化。

## 3. B1/H1 诊断：vector vs hybrid 与 BM25 等权融合噪声

### 3.1 配对 bootstrap（delta = 前者 − 后者，按题配对，95% 区间）

来源：两份串行基线 JSON 的 `paired_bootstrap`。

| 口径 | 集合 | 指标 | `vector − hybrid` delta | 95% CI | 描述 |
| --- | --- | --- | ---: | --- | --- |
| global | dev | R@5 macro | −0.0750 | [−0.1985, 0.0353] | hybrid 方向更高，区间跨 0 |
| global | dev | R@10 macro | −0.0662 | [−0.1544, 0.0000] | hybrid 方向更高，区间含 0 边界 |
| global | dev | MRR | −0.0164 | [−0.1051, 0.0772] | 区间跨 0 |
| global | dev | nDCG@10 | −0.0281 | [−0.1052, 0.0523] | 区间跨 0 |
| global | heldout | R@5 macro | +0.1429 | [−0.1429, 0.4286] | vector 方向更高，区间跨 0 |
| global | heldout | R@10 macro | 0.0000 | [0.0000, 0.0000] | 无差异 |
| global | heldout | MRR | +0.0878 | [−0.0878, 0.2851] | 区间跨 0 |
| global | heldout | nDCG@10 | +0.0685 | [−0.0684, 0.2249] | 区间跨 0 |
| paper | dev | R@5 macro | −0.0765 | [−0.1941, 0.0118] | hybrid 方向更高，区间跨 0 |
| paper | dev | R@10 macro | +0.0162 | [−0.1074, 0.1412] | 区间跨 0 |
| paper | dev | MRR | −0.0185 | [−0.1002, 0.0704] | 区间跨 0 |
| paper | dev | nDCG@10 | +0.0038 | [−0.0756, 0.0897] | 区间跨 0 |
| paper | heldout | R@5 macro | +0.1429 | [0.0000, 0.3571] | vector 方向更高，区间含 0 边界 |
| paper | heldout | R@10 macro | +0.0714 | [0.0000, 0.2143] | 区间含 0 边界 |
| paper | heldout | MRR | +0.0726 | [−0.0160, 0.2087] | 区间跨 0 |
| paper | heldout | nDCG@10 | +0.0774 | [−0.0031, 0.1894] | 区间跨 0 |

所有区间均跨 0 或触及 0，且方向在 dev/heldout、global/paper 间不一致；结合 heldout n=14 且已被部分看过（H5 成立），**这些差异只能作方向性描述，不支持统计显著性或总体泛化结论**。

### 3.2 逐题/逐论文稳定性与机制

逐题对比（MRR，hybrid vs vector）：

| 口径 | 集合 | 改善 | 受损 | 持平 | 改善题中 gold 在 BM25 top30 | 受损题中 gold 在 BM25 top30 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| global | dev (n=34) | 10 | 6 | 18 | 10/10 | 4/6 |
| global | heldout (n=14) | 3 | 7 | 4 | 3/3 | 4/7 |
| paper | dev (n=34) | 10 | 7 | 17 | 10/10 | 5/7 |
| paper | heldout (n=14) | 1 | 5 | 8 | 1/1 | 5/5 |

BM25 是否命中 gold（top30）：global dev 24/34、heldout 10/14；paper dev 30/34、heldout 14/14。

- **改善机制**：所有 MRR 改善的题，gold 均在 BM25 top30 内；BM25 与 vector 共同抬高了 gold 的名次（例如 global dev `s24:Q1` rank 9→5、`P004:metrics` rank 4→1、`P006:datasets` rank 3→1、`P009:datasets` rank 11→3）。
- **受损机制**：当 gold 只被 vector 命中（BM25 缺席）或 BM25 名次很低时，RRF 对“双路均命中但非 gold”的块求和，使其压过 vector rank1 的 gold。典型例子（global dev `s24:Q3`）：gold `P002:c0045` vector rank 1、BM25 缺席，hybrid 变为 rank 8；前 7 名全部是同时出现在 vector 与 BM25 的块（如 rank1 `P018:c0051` 为 vector 15 + BM25 2，得分 `1/75 + 1/62 = 0.02946` > vector-only rank1 的 `1/61 = 0.01639`）。同样见 global dev `P004:datasets`（gold vector 1 / BM25 9 → hybrid 3）与 heldout `P011:datasets`（1/13 → 6）。
- **逐论文方向**（平均 MRR 下降的论文）：
  - global dev：P002（0.490→0.469）、P007（0.417→0.350）、P010（0.250→0.167）；改善：P001/P004/P005/P006/P008/P009。
  - global heldout：P011、P012、P015、P016、P019 下降；P017 改善。
  - paper dev：P002、P003、P004、P005、P013、P018 下降；P001/P006/P008/P009/P011 改善。
  - paper heldout：P011、P012、P015、P017、P019 下降；P014 改善。
- 结论：H1 部分成立——等权 BM25 融合在“BM25 漏召回/低名次或错配”的题上会引入排名噪声，但在“BM25 正确命中”的题上提供增益；两相抵消后整体差异区间跨 0，且不同口径/集合方向不稳定。单题收益不能作为默认切换依据。

### 3.3 dev-only 假设驱动变体（仅用于候选判断）

方法：用串行基线保存的逐题 top30（vector 与 bm25）离线模拟 `rrf_fusion`，先验证默认权重/`k=60` 在 global/paper × dev/heldout 上对基线 hybrid top30 **0 偏差复现**，再只在 dev 34 题上评估以下变体；heldout 不参与选择。

| 变体 | global dev R@5 | global dev MRR | global dev nDCG@10 | paper dev R@5 | paper dev MRR | paper dev nDCG@10 | 结论 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 基线（w_b=1.0, BM25 top30） | 21/42 | 0.3818 | 0.4221 | 26/42 | 0.5693 | 0.5943 | 基准 |
| w_b=0.75, top30 | 21/42 | 0.3811 | 0.4223 | 25/42 | 0.5831 | 0.5966 | paper dev R@5 回退，拒绝 |
| w_b=0.5, top30 | 21/42 | 0.3854 | 0.4254 | 24/42 | 0.5722 | 0.5889 | paper dev R@5/nDCG 回退，拒绝 |
| w_b=0.25, top30 | 21/42 | 0.3840 | 0.4293 | 24/42 | 0.5686 | 0.5896 | paper dev R@5/MRR/nDCG 回退，拒绝 |
| 仅 vector（w_b=0） | 18/42 | 0.3653 | 0.3939 | 25/42 | 0.5508 | 0.5981 | 多项回退，拒绝 |
| w_b=1.0, BM25 top10 | 20/42 | 0.3769 | 0.4018 | 25/42 | 0.5623 | 0.5783 | 回退，拒绝 |
| w_b=1.0, BM25 top5 | 17/42 | 0.3634 | 0.3910 | 24/42 | 0.5653 | 0.5978 | 回退，拒绝 |
| w_b=1.0, BM25 top3 | 18/42 | 0.3470 | 0.3884 | 27/42 | 0.5702 | 0.6048 | global dev 明显回退，拒绝 |
| w_b=0.5, BM25 top10 | 21/42 | 0.3786 | 0.4130 | 24/42 | 0.5655 | 0.5814 | 回退，拒绝 |
| w_b=0.5, BM25 top5 | 17/42 | 0.3659 | 0.4010 | 23/42 | 0.5596 | 0.5911 | 回退，拒绝 |

质量门槛（默认排序/融合变更不得使 dev R@5/MRR/nDCG@10 回退且至少一项改善，并且不得在另一口径明显回退）：**无变体通过**。例如 `w_b=0.5` 在 global dev MRR/nDCG 略升但 paper dev R@5 由 26/42 降到 24/42、nDCG 由 0.5943 降到 0.5889；BM25 top3 在 paper dev 三项改善但 global dev 明显回退。因此 **不改默认 RRF**，全部变体仅作为诊断记录，不进入生产默认；未引入按题硬编码或单题特判。

## 4. B2：`rrf_fusion` 合并 `entity_ids` 修复

**旧实现问题**（`src/fusion/rank_fusion.py`）：

```python
entity_ids = list(result.entity_ids)
for contributor in paths[identity]:
    other = chosen[identity]          # 每轮都读 chosen，而不是 contributor 对应结果
    if other.entity_ids:
        entity_ids.extend(other.entity_ids)
```

`paths[identity]` 只保存 contributor 字典，旧循环每轮重复读 `chosen[identity]`，导致其他召回路结果上的 `entity_ids` 被丢弃（重复追加后去重也无效果）。

**修复**（提交 `4f59084`）：按 identity 记录各路 contributor `RetrievalResult`，合并时遍历所有 contributor 的 `entity_ids` 并保持首次出现顺序去重；`scores`、排序、`retrieval_paths`/`rrf_score` metadata 逻辑均未改动。

**修复前后行为对比（回归测试核心场景）**：

| 场景 | 旧逻辑输出 | 新逻辑输出 |
| --- | --- | --- |
| vector `entity_ids=['entity:vector']` + bm25 `['entity:bm25']` | `['entity:vector']` | `['entity:vector', 'entity:bm25']` |
| chosen（vector）无 entity_ids，bm25 有 `['entity:bm25']` | `[]` | `['entity:bm25']` |
| vector 无 evidence + `['entity:vector']`，bm25 有 evidence + `['entity:bm25','entity:shared','entity:shared']`（chosen 切到 bm25） | `['entity:bm25', 'entity:shared']` | `['entity:bm25', 'entity:shared', 'entity:vector']` |

新增 3 项测试位于 `tests/test_fusion.py`：`test_rrf_merges_entity_ids_from_every_contributor`、`test_rrf_keeps_contributor_entity_ids_when_chosen_has_none`、`test_rrf_merges_entity_ids_after_evidence_preference_switch`。修复不改变排序与分数；在 B6 的真实索引验证中，hybrid top30 与串行基线 0 偏差，说明本修复未引起任何指标变化。

## 5. B6：向量余弦检索优化

### 5.1 实现

提交 `84d8f93` 修改 `src/embedding/vector_store.py`：

- `InMemoryVectorStore` 首次检索时按 `_items` 插入顺序构建缓存（chunk 列表、向量矩阵、向量范数）；`add_documents`、`delete_by_paper_id`、`_load` 均使缓存失效，保证新增/覆盖/删除/重载后结果正确。
- 有 numpy 时：以 `float64` 矩阵缓存，查询向量点积一次矩阵乘完成，范数缓存复用，按原语义处理零范数与维度不一致；最终仍用 Python 稳定 `sort(key=lambda item: item[1], reverse=True)` 排序，保持并列时原始插入顺序。
- 无 numpy 时自动回退纯 Python：缓存向量与预计算范数，点积优先 `math.sumprod`（无则逐项乘加），不新增必装依赖（与项目“可选加速器 + 自动回退”约定一致）。`cosine()` 公共纯函数保留原实现。
- 保持 `VectorSearcher.last_timings` 与 `QAPipeline.last_retrieve_timings` 的计时字段和拆分不变；`QAPipeline.retrieve` 公开接口与 `answer_question` 契约未改。

### 5.2 微基准（索引 3622 向量 × 1024 维，单查询，随机查询向量）

| 实现 | 每次查询耗时 | 首查缓存构建 | 与参考 `cosine` 最大绝对差 |
| --- | ---: | ---: | ---: |
| 旧实现（逐条 `cosine`） | 0.6739 s | — | 0 |
| `math.sumprod` + 预计算范数回退 | 0.0600 s | 0.3015 s（Python 预计算范数） | 6.94e-18 |
| numpy 矩阵缓存 | 0.0090 s | 0.1961 s（构建矩阵+范数） | 1.21e-16 |

### 5.3 真实索引一致性验证

用完成 B2/B6 的代码在真实索引上重跑 48 题（dev+heldout）× 2 口径（global/paper）× 2 模式（vector/hybrid，rerank=False），与阶段 B 串行基线逐行对比：

- 192 行 top30 chunk ID 顺序：**0 不一致**。
- 逐项分数最大绝对差：**0.0**（完整 top30 分数与基线完全相同）。
- 说明 B6 数值实现（float64 矩阵乘 + 稳定排序）在当前数据上未改变任何排名、分数与并列处理。
- 验证中测得平均耗时（同机串行，含首查缓存构建）：

| 口径 | 集合 | 模式 | 旧平均总耗时 | 新平均总耗时 | 旧 vector_search | 新 vector_search | 旧 embed | 新 embed |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| global | dev | vector | 1.3700 s | 0.3997 s | 0.9775 s | 0.0105 s | 0.3897 s | 0.3863 s |
| global | dev | hybrid | 1.3933 s | 0.4041 s | 0.9691 s | 0.0054 s | 0.4021 s | 0.3758 s |
| global | heldout | vector | 1.4189 s | 0.3574 s | 1.0207 s | 0.0044 s | 0.3954 s | 0.3505 s |
| global | heldout | hybrid | 1.4615 s | 0.3758 s | 1.0064 s | 0.0049 s | 0.4322 s | 0.3494 s |
| paper | dev | vector | 0.4394 s | 0.3753 s | 0.0584 s | 0.0020 s | 0.3780 s | 0.3704 s |
| paper | dev | hybrid | 0.4524 s | 0.3950 s | 0.0587 s | 0.0020 s | 0.3715 s | 0.3709 s |
| paper | heldout | vector | 0.4320 s | 0.3861 s | 0.0522 s | 0.0019 s | 0.3768 s | 0.3810 s |
| paper | heldout | hybrid | 0.4509 s | 0.4029 s | 0.0517 s | 0.0021 s | 0.3780 s | 0.3790 s |

不含重排时，优化后 `vector_search` 已不再是瓶颈（embed 约 0.35–0.39 s/题成为主要耗时）；`hybrid_rerank` 端到端仍由 rerank 主导（约 39–47 s/题），其检索输入 top30 已证明与基线一致，**本轮未重新全量运行 `hybrid_rerank` 耗时**（标记为 NOT_RUN）。

### 5.4 新增 B6 测试（`tests/test_embedding.py`，5 项）

1. `test_vector_store_search_matches_reference_cosine_with_tolerance`：随机 40 块 × 16 维，global 与 paper 过滤下 top10 顺序与参考 `cosine` 完全一致，分数差 ≤1e-12。
2. `test_vector_store_preserves_tie_order_and_zero_scores`：相同向量并列保持插入顺序、零向量得 0.0、负分数排序正确、零查询向量全部 0.0 且顺序稳定。
3. `test_vector_store_cache_is_invalidated_on_add_delete_and_reload`：新增/删除/持久化重载后结果与参考一致。
4. `test_vector_store_dimension_mismatch_and_mixed_dimensions_stay_compatible`：维度不一致返回 0 分且顺序稳定；混合维度走旧逐条 `cosine` 语义。
5. `test_vector_store_pure_python_fallback_matches_reference`：monkeypatch 禁用 numpy，验证纯 Python 回退顺序与分数（≤1e-12）。

## 6. 质量门槛与验证结果

- 默认排序/融合变更：未改默认（B1 变体全部未通过门槛，全部未进入默认）；B2 仅修 `entity_ids` 合并，不改变排序；B6 真实索引 192 行 top30 与基线 0 偏差、分数差异 0.0，因此 **dev/heldout 指标与阶段 B 串行基线完全一致**，满足“纯工具/测试/修 bug 证明指标不变或修复错误”的门槛。
- `QAPipeline.retrieve` 公开接口与 `answer_question` 契约未变；`vector_search` 模式列表未变。
- 每个提交只含一个变量：`4f59084`（B2）、`84d8f93`（B6）；文档与串行基线单独提交。
- 全量测试：`python -m pytest` → **445 passed, 0 failed, 0 skipped, 0 errors（84.47 s）**（阶段 A 437 + B2 3 + B6 5）。
- 权重校验：`python scripts/freeze_model_manifest.py --verify` → `manifest: OK mode=quick files=21/21`；`manifest_sha256: 8bfb0220c3aa8a396f2bd3db03399571d92a47f34feb35f535e6ec2fbd1e0205`；`revisions` 仍为 `null`。
- 未提交权重/索引/存储/日志/缓存/.env/密钥；`docs/CONVERSATION_SUMMARY.md` 保持未跟踪、未修改；`storage/logs/gold_review.csv` 仍为空白模板（无人工 verdict，未伪造 `verified`）。
- 未运行：真实 LLM 答案评测、真实 Neo4j 连接/导入、Hybrid vs Hybrid+KG 消融、阶段 C/E、B6 后 `hybrid_rerank` 全量延迟复测（检索输入已证明一致）。

## 7. 风险与限制

- 留出集仅 14 题且已被部分看过（H5 成立），所有置信区间较宽；B1 的 vector vs hybrid 差异区间均跨 0 或触及 0，**不能据此声称统计显著或总体泛化结论**。
- 当前所有题 `verified=false`，`summary_verified` 为空；gold 人工复核尚未进行，指标按全部题报告。
- B1 变体评估基于已保存的 top30 列表离线复现 RRF（已验证与基线 0 偏差），因此对无重排的 hybrid 精确；变体若改动 BM25 候选集/权重会影响重排输入，但所有变体均被拒绝，未进入默认，不影响生产结果。
- B6 的 numpy 加速路径依赖环境中已安装的 numpy（当前已安装且阶段评测元数据记录 `numpy 2.1.3`）；若环境无 numpy 将自动回退纯 Python，功能一致但加速幅度较小。
- embed 现为不含重排路径的主要耗时（约 0.35–0.39 s/题），本轮未优化；rerank 仍是端到端主导（约 39–47 s/题）。

## 8. 需要用户确认/决定

1. 确认阶段 B 验收；确认是否将 `opt/phase-b` 合并到工作分支（当前未合并、未 push `opt/phase-b`，遵守授权边界）。
2. 是否提供 BGE-M3 / reranker 权重下载 commit SHA，以便补记 `models/MANIFEST.sha256` 的 `revisions`（当前保持 `null`，不伪造）。
3. 是否补充至少 16 道新留出题（优先 P011–P019）或确认接受当前 14 题带限制的留出集。
4. 请填写 `storage/logs/gold_review.csv` 的 `verdict`/`note` 后运行 `python scripts/apply_gold_review.py`，以启用 `summary_verified` 子集指标。
5. 是否进入阶段 C/E 或继续其他优化项（本阶段停留在验收点）。
