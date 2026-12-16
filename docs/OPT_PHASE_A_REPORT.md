# 阶段 A 验收报告：权重保护与评测可信度

日期：2026-12-16。分支：`opt/phase-a`（自 `336123b` 拉出）。
代码运行提交：`d3236d6`（评测脚本运行时的 `git_head`，`git_dirty=false`；之后仅追加了 `131d9a9` 的 `--summary-only` 输出选项与文档）。
未在线调用 LLM，未连接 Neo4j；未修改任何模型权重文件。

## 1. 完成的任务与提交

| 任务 | 内容 | 提交 |
| --- | --- | --- |
| A0 | 环境与基线快照写入 `docs/OPT_LOG.md`；`storage/logs/a0_pip_freeze.txt`、`a0_readiness.json` 留存于本机忽略目录 | — |
| A1 | `scripts/freeze_model_manifest.py`：1 MB 分块 SHA-256 写 `models/MANIFEST.sha256`；`--verify` 快速/`--full` 全量；`check_readiness.py` 输出版本清单状态；`MANIFEST.sha256` 加入 `.gitignore` | `dadde7e` |
| A2 | `scripts/convert_gold_to_eval.py`：统一生成 `eval/gold.json` 与 `eval/splits.json`；只含题目/论文 ID/gold chunk ID/哈希；泄漏扫描命中题移入 dev | `0872caa` |
| A3 | `QAPipeline.retrieve` 公开接口与分项耗时；`evaluate_retrieval_modes.py` 重构为 global/paper 双口径、置信区间、分论文分层、元数据与 `--resume` | `62c01f1`、`f115b75` |
| A3 补充 | `--summary-only`：`eval/baselines/` 只写汇总，逐题 rows 落盘到 `storage/logs/*.full.json` | `131d9a9` |
| A4 | `export_gold_review.py` 生成本地 `storage/logs/gold_review.csv`（不入库、不自动标 verified）；`apply_gold_review.py` 只按人工 verdict 更新 `verified` | `d3236d6` |

提交首行：

- `dadde7e feat(scripts): 增加模型权重清单冻结与校验`
- `0872caa feat(scripts): 迁移 gold 到 eval 并划分开发留出集`
- `62c01f1 feat(pipeline): 增加公开 retrieve 并拆出检索分项耗时`
- `f115b75 feat(scripts): 重构检索评测的全局口径与置信区间`
- `d3236d6 feat(scripts): 增加 gold 人工复核导出与应用工具`
- `131d9a9 feat(scripts): 评测报告支持仅汇总输出`

## 2. 测试与权重校验

- 阶段 A 起点全量测试（A0）：**425 passed, 0 failed, 0 skipped, 0 errors（88.47 s）**。
- 阶段 A 代码后全量测试：**437 passed, 0 failed, 0 skipped, 0 errors（83.52 s）**（新增 12 项测试：`test_model_manifest.py` 2、`test_eval_dataset.py` 2、`test_eval_stats.py` 4、`test_gold_review_tools.py` 2、`test_pipeline_retrieve.py` 2）。
- `python scripts/freeze_model_manifest.py --verify`：**OK**，21/21 文件，清单 SHA-256 `8bfb0220c3aa8a396f2bd3db03399571d92a47f34feb35f535e6ec2fbd1e0205`，`revisions` 仍为 `null`。写入清单只读取权重，未以写模式打开任何权重文件。
- 未向 Git 添加权重、索引、shadow 数据或 `.env`。

## 3. 评测集与划分（A2，H5 验证）

原始输入 SHA-256（`eval/gold.json` 的 `sources` 字段）：

| 文件 | SHA-256 |
| --- | --- |
| `s24_gold.json` | `8188a4e24524fc3c6d841d6f8dc91b6c511640a148270ea17e06fea7f9d86e8e` |
| `s29_heldout.json` | `0146c913e572b26544b51e1b08c40456a09b1a1ed6ec4fd57856fd32c8d7a965` |
| `s29_eval19_v2.json` | `6d630dbccd5f490465e3afc5be14c1c3090a626130469bf342f820b0c3094f9e` |

- 共 48 题 → **dev 34 题（42 个 gold chunk）/ heldout 14 题（14 个 gold chunk）**。
- 规则：P001–P010 dev、P011–P019 heldout、P002 全部 dev。
- 泄漏扫描：`docs/**/*.md` 与 `scripts/**/*.py` 中找到 4 条原定 heldout 题：`s29_eval19:P011:metrics`、`s29_eval19:P013:metrics`、`s29_eval19:P018:datasets`、`s29_eval19:P018:metrics`，证据均为 `docs/S30_OPTIMIZATION_REPORT.md:36`（S30 诊断明确列出了这 5 条未进 top5 的题，含 P010:datasets；P010 本就在 dev）。按 H5 全部移入 dev。
- **H5 成立**：留出集已被部分看过（原 18 题 → 剩 14 题，涉及 P011/P012/P013/P014/P015/P016/P017/P019）。距 30 题目标还缺 **16 题**，需用户补新题；`eval/splits.json` 的 `leakage` 字段记录了证据。
- 当前所有题 `verified=false`，人工复核表已导出 48 行且无缺失片段；`summary_verified` 为空（0 题），等待人工填写 verdict。

## 4. 新口径检索基线（B0 数据，供阶段 B 对照）

运行命令：

```bash
python scripts/evaluate_retrieval_modes.py --sets dev,heldout --scope global --modes bm25,vector,hybrid,hybrid_rerank --output eval/baselines/retrieval_global_phase_a.json --summary-only
python scripts/evaluate_retrieval_modes.py --sets dev,heldout --scope paper  --modes bm25,vector,hybrid,hybrid_rerank --output eval/baselines/retrieval_paper_phase_a.json --summary-only
```

说明：上述两份报告实际在 `131d9a9` 之前由 `d3236d6` 生成；`--summary-only` 后的 JSON 结构为元数据 + `summary`/`summary_verified`/`paired_bootstrap`/`by_paper`（无 rows）。逐题 top30 明细保留在本机忽略文件 `storage/logs/retrieval_global_phase_a.full.json` 与 `storage/logs/retrieval_paper_phase_a.full.json`。

报告元数据（两份一致）：`git_head=d3236d6`、`git_dirty=false`、`models_manifest_sha256=8bfb0220…`、`config_sha256=264affe0…`、`index_sha256=a015120d…`、`eval_gold_sha256=ecec1ba0…`、`eval_splits_sha256=a6f823ea…`、`chunk_version=v3_s30`、`bootstrap_seed=20261216`、`bootstrap_samples=10000`、Python 3.13.5、torch 2.15.0+cpu、FlagEmbedding 1.4.2、transformers 5.27.1、numpy 2.1.3。

旧口径基线仅作回归对照（旧口径限定在题目所属论文内、dev 为 P002 5 题 13 gold、heldout 为 P002 5 题 5 gold，见 `docs/PHASE123_BASELINE_REPORT.md`）：

| 集合 | 方法 | R@5 | R@10 | MRR | nDCG@10 | 平均耗时 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 旧 dev | vector | 7/13 | 10/13 | 0.7167 | 0.7030 | 0.72 s |
| 旧 dev | hybrid | 5/13 | 7/13 | 0.6400 | 0.5243 | 0.42 s |
| 旧 dev | hybrid+rerank | 8/13 | 9/13 | 0.7400 | 0.6916 | 28.7 s |
| 旧 heldout | vector | 3/5 | 5/5 | 0.5422 | 0.6442 | 0.38 s |
| 旧 heldout | hybrid | 5/5 | 5/5 | 0.5800 | 0.6809 | 0.39 s |
| 旧 heldout | hybrid+rerank | 4/5 | 5/5 | 0.8333 | 0.8712 | 30.3 s |

**新旧口径不可直接比较**（题目集合、gold 数量、检索范围均不同）。以下为新口径结果。

### 4.1 global（跨 19 篇，默认口径；n=34 dev / n=14 heldout）

括号内：R@5/R@10 为 Wilson 95% 区间（按 gold chunk 命中比例），MRR/nDCG 为 10000 次 bootstrap 95% 区间。

| 集合 | 方法 | R@5（Wilson 95%） | R@10（Wilson 95%） | MRR（CI 95%） | nDCG@10（CI 95%） | 平均耗时 |
| --- | --- | --- | --- | --- | --- | ---: |
| dev | bm25 | 14/42 (0.2101–0.4845) | 21/42 (0.3553–0.6447) | 0.2739 (0.1680–0.3916) | 0.3209 (0.2047–0.4437) | 0.02 s |
| dev | vector | 18/42 (0.2912–0.5779) | 22/42 (0.3772–0.6664) | 0.3653 (0.2364–0.5042) | 0.3939 (0.2583–0.5307) | 1.70 s |
| dev | hybrid | 21/42 (0.3553–0.6447) | 25/42 (0.4449–0.7296) | 0.3818 (0.2552–0.5191) | 0.4221 (0.2949–0.5523) | 1.75 s |
| dev | hybrid+rerank | 23/42 (0.3995–0.6878) | 28/42 (0.5155–0.7899) | 0.3854 (0.2617–0.5211) | 0.4477 (0.3237–0.5758) | 57.89 s |
| heldout | bm25 | 5/14 (0.1634–0.6124) | 5/14 (0.1634–0.6124) | 0.2454 (0.0835–0.4385) | 0.2594 (0.0714–0.4736) | 0.03 s |
| heldout | vector | 8/14 (0.3259–0.7862) | 10/14 (0.4535–0.8828) | 0.4437 (0.2490–0.6531) | 0.4955 (0.2873–0.7018) | 2.00 s |
| heldout | hybrid | 6/14 (0.2138–0.6741) | 10/14 (0.4535–0.8828) | 0.3559 (0.1769–0.5569) | 0.4270 (0.2401–0.6210) | 1.99 s |
| heldout | hybrid+rerank | 10/14 (0.4535–0.8828) | 13/14 (0.6853–0.9873) | 0.5203 (0.3210–0.7214) | 0.6165 (0.4491–0.7838) | 64.30 s |

关键配对 bootstrap（delta = 前者 − 后者，按题配对，95% 区间）：

- dev `vector − hybrid`：R@5 macro −0.0750 [−0.1985, 0.0353]，MRR −0.0164 [−0.1051, 0.0772]，nDCG@10 −0.0281 [−0.1052, 0.0523]（hybrid 略高但区间跨 0）。
- heldout `vector − hybrid`：R@5 macro +0.1429 [−0.1429, 0.4286]，MRR +0.0878 [−0.0878, 0.2851]，nDCG@10 +0.0685 [−0.0684, 0.2249]（vector 更高但区间跨 0）。H1 的“BM25 等权融合引入噪声”在阶段 B1 继续验证。
- dev `hybrid − hybrid+rerank`：R@5 macro −0.0353 [−0.1353, 0.0588]，MRR −0.0037 [−0.1060, 0.0959]，nDCG@10 −0.0257 [−0.1167, 0.0630]。
- heldout `hybrid − hybrid+rerank`：R@5 macro −0.2857 [−0.5714, 0.0000]，MRR −0.1644 [−0.3431, −0.0092]，nDCG@10 −0.1895 [−0.3395, −0.0445]（小样本 n=14，仅描述本样本差异）。
- 延迟拆分（dev global）：hybrid+rerank 平均 57.89 s = embed 0.53 + vector_search 1.18 + bm25 0.02 + fuse 0.004 + rerank 56.16 + parent_expand 0.001。两次完整评测曾并行运行，绝对耗时受 CPU 争用影响，只用于同一次运行内比较；rerank 主导延迟，且 vector_search 的纯 Python 余弦约 1.2 s（F13，B6 处理）。

### 4.2 paper（限定题目所属论文，次要口径；n=34 dev / n=14 heldout）

| 集合 | 方法 | R@5（Wilson 95%） | R@10（Wilson 95%） | MRR（CI 95%） | nDCG@10（CI 95%） | 平均耗时 |
| --- | --- | --- | --- | --- | --- | ---: |
| dev | bm25 | 24/42 (0.4221–0.7088) | 29/42 (0.5397–0.8093) | 0.5203 (0.3871–0.6555) | 0.5609 (0.4275–0.6900) | 0.03 s |
| dev | vector | 25/42 (0.4449–0.7296) | 33/42 (0.6406–0.8829) | 0.5508 (0.4206–0.6864) | 0.5981 (0.4670–0.7233) | 0.71 s |
| dev | hybrid | 26/42 (0.4681–0.7500) | 30/42 (0.5643–0.8283) | 0.5693 (0.4380–0.7048) | 0.5943 (0.4672–0.7199) | 0.75 s |
| dev | hybrid+rerank | 32/42 (0.6147–0.8652) | 36/42 (0.7216–0.9328) | 0.6678 (0.5393–0.7949) | 0.7143 (0.5951–0.8260) | 52.17 s |
| heldout | bm25 | 10/14 (0.4535–0.8828) | 11/14 (0.5241–0.9243) | 0.3924 (0.2267–0.5805) | 0.4763 (0.3033–0.6543) | 0.02 s |
| heldout | vector | 13/14 (0.6853–0.9873) | 14/14 (0.7847–1.0000) | 0.6710 (0.4889–0.8452) | 0.7508 (0.6120–0.8880) | 0.65 s |
| heldout | hybrid | 11/14 (0.5241–0.9243) | 13/14 (0.6853–0.9873) | 0.5984 (0.4055–0.7946) | 0.6735 (0.5000–0.8401) | 0.60 s |
| heldout | hybrid+rerank | 14/14 (0.7847–1.0000) | 14/14 (0.7847–1.0000) | 0.7167 (0.5595–0.8595) | 0.7887 (0.6739–0.9035) | 48.88 s |

`by_paper` 给出 19 篇论文 × 4 模式的 queries、R@5/R@10（含 Wilson）、MRR、nDCG@10 与延迟拆分，见 `eval/baselines/retrieval_*_phase_a.json`；CSV 汇总见同名 `.csv`（含 `scope`、`verified_scope`、`set`、`mode` 与置信区间列）。全部题与仅 verified 题两套汇总均已在 JSON（`summary` / `summary_verified`）与 CSV（`verified_scope` 列）中输出；当前 verified 集合为空。

## 5. 验收与复现性

- 断点续跑：对 global 报告执行 `--resume`，元数据校验通过、无重复执行行，重算汇总一致。
- 确定性复跑：在新输出路径重新跑 global `bm25,vector,hybrid` 全部 48 题，与正式报告相比每个 set×mode 的 queries/R@5/R@10/MRR/nDCG/置信区间完全相同，逐题 top30 chunk ID 序列完全一致；重排单独对 `s24:Q1` 复跑，top30 chunk ID 与 rerank_score 完全相同。
- `freeze_model_manifest.py --verify`：OK（21/21），权重文件未改动。
- 阶段验收结论：**A0–A4 完成，满足阶段 A 验收条目**（仅汇总基线在 `eval/baselines/`，逐题明细在本机忽略目录）。

## 6. NOT_RUN 与已知风险

- **NOT_RUN**：在线 LLM 答案评测、真实 Neo4j 连接与导入、Hybrid vs Hybrid+KG 消融（属后续阶段 C/E；本轮无授权）。
- **NOT_RUN**：仅 verified 题的有效指标（当前 0 题通过人工复核，报告中的 verified 子集为空）。
- **NOT_RUN**：重排四模式的全量端到端二次复跑（CPU 耗时长）；仅做了单题复跑一致性验证。
- 风险：留出集仅 14 题且已被部分看过（H5 成立），置信区间较宽，不支持总体显著性结论；需补新题并人工复核 gold。
- 风险：新旧口径不同，不能把旧表与新表直接对比；论文与阶段 B 报告须注明口径。
- 风险：global 与 paper 评测并行执行导致绝对延迟偏高；后续 B5 需串行重测延迟。
- 风险：本机权重缺少下载 commit SHA（manifest `revisions` 为 null）；README 尚需补充 `attrib +R /S /D models\*` 建议（D4 处理）。
- 风险：公开 `retrieve` 支持 `bm25/vector/hybrid/hybrid_kg`，但 `answer_question` 仍只接受 `vector/hybrid/hybrid_kg`（保持既有对外契约）；已有测试全部通过。

## 7. 需要用户决定/提供

1. 确认阶段 A 验收并是否进入阶段 B（B0 基线已产出，B1 诊断在此基础上做）。
2. 是否提供 BGE-M3 / reranker 权重的下载 commit SHA，用 `--revision-embedding/--revision-reranker` 补记到本机清单（不触碰权重）。
3. 留出集目前 14 题且部分被看过：请补充至少 16 道新留出题（优先 P011–P019），或确认接受当前 14 题留出集并注明限制。
4. 请填写 `storage/logs/gold_review.csv` 的 `verdict`（ok/reject）与 `note`，再运行 `python scripts/apply_gold_review.py` 更新 `verified`。
5. 是否需要在阶段 B 开始时串行重跑一次 global/paper 延迟（当前延迟受并行评测影响）。
