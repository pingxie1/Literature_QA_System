# 检索、图谱与评测优化执行日志（阶段 A–E）

起始基线：`codex实施上文里阶段123的优化` 上的 `336123b`（包含 `29c82b2` 之后的 S31/S32 审计提交）。
本日志由阶段 A 开始维护；所有数字均来自本机实际运行，环境与命令一并记录。

## A0 环境与基线快照（2026-12-16）

命令与结果：

- `python --version` → `Python 3.13.5`（Windows）
- CUDA：`torch.cuda.is_available()` → `False`；`torch==2.15.0+cpu`
- 关键依赖（`python -m pip freeze` 完整输出留在本机忽略文件 `storage/logs/a0_pip_freeze.txt`，共 399 行）：
  - `pydantic 2.10.3`、`PyYAML 6.0.2`、`python-dotenv 1.1.0`、`pytest 8.3.4`
  - `numpy 2.1.3`、`torch 2.15.0+cpu`、`FlagEmbedding 1.4.2`、`transformers 5.27.1`
  - `neo4j` 未安装；`streamlit 1.45.1` 已安装
- `python -m pytest` → **425 passed, 0 failed, 0 skipped, 0 errors（88.47 s）**。本机存在 `data/` 与 `models/`，因此未出现 F15 所述干净克隆下的缺数据失败/收集错误；既有失败为 0，后续阶段以此作为“既有失败”基线。
- `python scripts/check_readiness.py --json`（完整 JSON 存 `storage/logs/a0_readiness.json`）：
  - 语料 19 篇（P001–P019）`READY`
  - 切块 `v3_s30`：6423 子块 / 1372 父块 `READY`
  - 向量索引 `storage/vector_db/indexes/v3_s30/vector_index.json` `READY`
  - BGE-M3 与 BGE-Reranker-v2-M3 权重目录存在；LLM key 已配置（仅布尔值，不读取/输出内容）
  - Neo4j 未配置；shadow 图谱 19 篇
- 向量索引 SHA-256：`a015120dfce032a7dbb70155858fc06d694d567a0e6af1e543a8f16459e9e9f4`

### A1 模型权重清单

- 首次生成 `models/MANIFEST.sha256`：21 个文件、4,588,662,253 字节，清单自身 SHA-256 `8bfb0220c3aa8a396f2bd3db03399571d92a47f34feb35f535e6ec2fbd1e0205`，`--verify` 快速校验 OK。
- `revisions.embedding` / `revisions.reranker` 当前为 `null`：本机权重目录未附带下载 commit SHA，需用户提供后可用 `--revision-embedding/--revision-reranker` 补记（不触碰权重文件）。
- `models/MANIFEST.sha256` 已加入 `.gitignore`；未向 Git 添加任何权重文件。

### 待后续阶段处理的小问题记录（D5 backlog）

- `_bootstrap_graph` 用 `any(...)` 逐块去重（O(n²)），可改集合（D5）。
- 干净克隆下测试依赖 `data/` 的问题（F15）留待 D2 用 mini fixture 解决。
- `rrf_fusion` 合并 `entity_ids` 时读同一个 `chosen[identity]`（F12，B2 修）。
- `config.yaml` 重排注释“默认关闭”与实际 `enabled: true` 不一致（F14，D4 对齐）。
- README 中“哈希向量索引”等过期描述留待 D4 对齐。

## 阶段 A 执行记录

- A1：新增 `scripts/freeze_model_manifest.py`，`check_readiness.py` 调用校验并输出 `models.manifest` 状态。
- A2：新增 `scripts/convert_gold_to_eval.py`，生成 `eval/gold.json` 与 `eval/splits.json`：
  - 48 题（s24 5 + s29_heldout 5 + s29_eval19 38）→ dev 34 / heldout 14。
  - 泄漏扫描：`P011:metrics`、`P013:metrics`、`P018:datasets`、`P018:metrics` 出现在 `docs/S30_OPTIMIZATION_REPORT.md:36`，按 H5 归入 dev（H5 成立：留出集已被部分看过）。留出集剩余 14 题（P011/P012/P013/P014/P015/P016/P017/P019），距 30 题目标缺 16 题，需用户补新题。
- A3：`QAPipeline.retrieve` 公开接口与分项耗时；`scripts/evaluate_retrieval_modes.py` 重构为 global/paper 双口径，含 Wilson 区间、10000 次固定种子 bootstrap/配对 bootstrap、按论文分层、CSV 汇总、完整元数据与 `--resume` 校验。
- A4：`scripts/export_gold_review.py` 导出 `storage/logs/gold_review.csv`（48 行，含片段，不入库）；`scripts/apply_gold_review.py` 仅按人工 verdict 更新 `verified`。当前尚无人工复核，评测报告中 verified 子集为空。
- 提交：
  - `dadde7e` feat(scripts): 增加模型权重清单冻结与校验
  - `0872caa` feat(scripts): 迁移 gold 到 eval 并划分开发留出集
  - `62c01f1` feat(pipeline): 增加公开 retrieve 并拆出检索分项耗时
  - `f115b75` feat(scripts): 重构检索评测的全局口径与置信区间
  - `d3236d6` feat(scripts): 增加 gold 人工复核导出与应用工具
- 代码提交后全量测试：**437 passed（83.52 s）**，新增 12 项测试，0 failed。
- 追加提交：
  - `131d9a9` feat(scripts): 评测报告支持仅汇总输出
- 阶段 A 基线（global / paper 两份，元数据 `git_head=d3236d6, git_dirty=false`）：
  - `eval/baselines/retrieval_global_phase_a.json/.csv`、`eval/baselines/retrieval_paper_phase_a.json/.csv`（仅汇总，不含 rows/正文；逐题明细在本机 `storage/logs/retrieval_*_phase_a.full.json`）。
  - 测试集：dev 34 题 / 42 gold，heldout 14 题 / 14 gold；H5 成立（P011:metrics、P013:metrics、P018:datasets、P018:metrics 已在 S30 报告出现并移入 dev；留出集距 30 题缺 16 题）。
  - 关键结果（global，全部题）：dev hybrid R@5 21/42 MRR 0.3818 nDCG 0.4221，vector 18/42 / 0.3653 / 0.3939，hybrid+rerank 23/42 / 0.3854 / 0.4477；heldout vector 8/14 / 0.4437 / 0.4955，hybrid 6/14 / 0.3559 / 0.4270，hybrid+rerank 10/14 / 0.5203 / 0.6165。置信区间、配对 bootstrap 与分论文结果见 `docs/OPT_PHASE_A_REPORT.md`。
  - 验收：`freeze_model_manifest.py --verify` OK（21/21）；`--resume` 通过；global bm25/vector/hybrid 全量确定性复跑指标与 top30 完全一致；s24:Q1 重排复跑 top30 与分数一致。
- 详细阶段 A 报告：`docs/OPT_PHASE_A_REPORT.md`。等待用户确认后再进入阶段 B。
