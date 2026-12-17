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

## 阶段 B 执行记录（2026-12-16，分支 `opt/phase-b`，起点 `53ec0c5`）

用户已验收阶段 A，并授权从合并后的 `53ec0c5` 拉出 `opt/phase-b` 执行阶段 B，停在验收点等待确认；未修改 `main`、未 force push、未触碰 `opt/phase-a`/`exp/*`；未提交 `docs/CONVERSATION_SUMMARY.md`（保持未跟踪）；未提交任何权重/索引/存储/日志/缓存；未调用真实 LLM 或连接 Neo4j。

- B0/B5 串行基线（`git_head=53ec0c5`，`git_dirty=false`，两份均未覆盖阶段 A 基线）：
  - 命令：
    - `python scripts/evaluate_retrieval_modes.py --sets dev,heldout --scope global --modes bm25,vector,hybrid,hybrid_rerank --output eval/baselines/retrieval_global_phase_b_serial.json --summary-only`（39m50s）
    - `python scripts/evaluate_retrieval_modes.py --sets dev,heldout --scope paper --modes bm25,vector,hybrid,hybrid_rerank --output eval/baselines/retrieval_paper_phase_b_serial.json --summary-only`（32m48s）
  - 两次均串行独占运行，期间未并行跑 pytest/评测；逐题明细落盘到本机忽略目录 `storage/logs/retrieval_{global,paper}_phase_b_serial.full.json`。
  - 元数据：`chunk_version=v3_s30`、`embedding_model=bge-m3`、`reranker_model=BAAI/bge-reranker-v2-m3`、`models_manifest_sha256=8bfb0220c3aa8a396f2bd3db03399571d92a47f34feb35f535e6ec2fbd1e0205`、`config_sha256=264affe07f824051ce2d984306084370ce862c02a3091c2b431b8e63389b323d`、`index_sha256=a015120dfce032a7dbb70155858fc06d694d567a0e6af1e543a8f16459e9e9f4`、`eval_gold_sha256=ecec1ba06ffa31771cbc9b43a5f12a70c7c5be3903a0be83260b34ef45f49194`、`eval_splits_sha256=a6f823eaa0f5b304d6ef46884fc34edd2fc62bf2dc088196d8f6e815fe697adb`、`gold_sha256=391e75671c41fcd217e1a60fae87bf3c4e26b4378f896b5ed708cb4b8a9437f5`、`bootstrap_seed=20261216`、`bootstrap_samples=10000`、`top_k=30`、`runtime_load_seconds=24.358/25.753`、`summary_verified` 为空（0 题通过人工复核）。
  - 指标与阶段 A 报告完全一致（global/paper × dev/heldout × 4 模式）；干净串行延迟见 `docs/OPT_PHASE_B_REPORT.md`（global 平均 vector 1.37/1.42 s、hybrid 1.39/1.46 s、hybrid_rerank 45.46/47.27 s；paper 平均 vector 0.44/0.43 s、hybrid 0.45/0.45 s、hybrid_rerank 39.05/39.01 s）。
- B1 诊断（仅 dev 做候选判断，heldout 仅观察；详细表见 `docs/OPT_PHASE_B_REPORT.md`）：
  - vector vs hybrid 配对 bootstrap（global/paper × dev/heldout）区间均跨 0 或触及 0，只作方向描述，不支持显著性/总体结论。
  - 机制：hybrid MRR 改善的题全部为 gold 在 BM25 top30 内（global dev 10/10、paper dev 10/10）；受损题（global dev 6、paper dev 7）集中在 gold 缺席或 BM25 名次低时，双路高名次非 gold 块以 RRF 求和压过 vector rank1（如 `s24:Q3` global rank 1→8）。
  - 离线模拟（先验证对基线 hybrid top30 在 4 个口径/集合上 0 偏差复现）在 dev 上尝试 9 个变体（BM25 权重 0.75/0.5/0.25/0、BM25 top-10/5/3、0.5×top-10/top-5）：无任何变体同时满足 global dev 与 paper dev 的 R@5/MRR/nDCG@10 不回退且至少一项改善，全部不采用，默认等权 RRF 不变。
- B2 修复 `rrf_fusion` 合并 `entity_ids` 时重复读取 `chosen[identity]` 的缺陷：
  - 提交 `4f59084 fix(fusion): 合并 RRF 各路结果的 entity_ids`（`src/fusion/rank_fusion.py`、`tests/test_fusion.py`）。
  - 旧逻辑示例：双路各有 `entity:vector`/`entity:bm25` 时旧输出 `['entity:vector']`、新输出 `['entity:vector','entity:bm25']`；chosen 无 `entity_ids` 时旧输出 `[]`、新输出 `['entity:bm25']`；evidence 切换场景同样并集去重。
  - 新增 3 项回归测试；融合分数/排序/metadata 逻辑未动，B6 验证中 hybrid top30 与基线 0 偏差。
- B6 向量余弦检索加速：
  - 提交 `84d8f93 perf(retrieval): 提前缓存向量矩阵与范数加速余弦检索`（`src/embedding/vector_store.py`、`tests/test_embedding.py`）。
  - `InMemoryVectorStore` 按插入顺序缓存向量矩阵与范数（写入/删除/加载失效缓存）；有 numpy 时向量化计算，无 numpy 自动回退纯 Python（预计算范数 + `math.sumprod`，无该函数时逐项乘加）；保持稳定排序、零向量 0 分、维度不一致 0 分与混合维度旧语义。未新增必装依赖（numpy 为可选加速器）。
  - 新增 5 项测试（容差对比参考 `cosine`、并列与零向量顺序、缓存失效/纸面过滤/重载、维度不一致与混合维度、纯 Python 回退）。
  - 真实索引验证：48 题 × 2 口径 × {vector, hybrid} 共 192 行 top30 chunk 顺序 0 不一致、分数最大差异 0.0；`vector_search` 平均耗时 global dev vector 0.9775 s→0.0105 s、hybrid 0.9691 s→0.0054 s，paper dev vector 0.0584 s→0.0020 s、hybrid 0.0587 s→0.0020 s；平均总耗时（含 embed）global dev vector 1.370 s→0.400 s、hybrid 1.393 s→0.404 s。
- 测试与校验：
  - `python -m pytest` → **445 passed, 0 failed, 0 skipped, 0 errors（84.47 s）**（阶段 A 437 + B2 3 + B6 5）。
  - `python scripts/freeze_model_manifest.py --verify` → `manifest: OK mode=quick files=21/21`，`manifest_sha256: 8bfb0220c3aa8a396f2bd3db03399571d92a47f34feb35f535e6ec2fbd1e0205`；`revisions` 仍为 `null`；未改动权重。
  - 未运行真实 LLM、Neo4j、阶段 C/E；未生成或伪造 gold 人工 verdict，`storage/logs/gold_review.csv` 仍为空白模板。
- 阶段 B 报告：`docs/OPT_PHASE_B_REPORT.md`；串行基线：`eval/baselines/retrieval_{global,paper}_phase_b_serial.json/.csv`。停在阶段 B 验收点，等待用户确认后再决定是否合并或进入后续阶段。

## 阶段 C 执行记录（2026-12-17，分支 `opt/phase-c`，起点 `7bc1703`）

用户已授权阶段 C（知识图谱离线质量收口，不连接 Neo4j）。未修改 `main`、未 force push；未提交 `docs/CONVERSATION_SUMMARY.md`（保持未跟踪）；未提交权重/索引/存储/日志/缓存/临时脚本；未调用真实 LLM 或连接 Neo4j；未修改权重/gold/语料/切块/正式索引/`data/graph/v2/_shadow` 图谱产物。

- C1：只读盘点 19 篇 1810 条参考文献；修复 `src/extraction/references_parser.py` 与 `src/extraction/cites_channel.py` 的可复现解析/规范化缺陷（URL/arXiv/DOI/页码范围不当年份；机构作者、姓名介词前缀、姓名缩写、`et al.`、反向续块作者；引用姓氏支持多词姓氏与词边界）。内存复跑 `build_cites` 全 19 篇：matched **1654→1691**、review **208→146**；原 shadow 未回写。P010 旧 2 条匹配边因同姓同年重复条目改为歧义 review，同时新增 14 条匹配，净 +12。
- 208 条旧 `citation_matching` review_items 分类：`resolvable_parser_or_normalization` 66（missing_number_entry_recovered 6、identity_key_corrected 31、reference_entry_now_matched 27、surname_normalized_with_particles_or_org 2）、`reference_exists_body_match_failed` 97、`unresolvable_external_missing_or_noise` 42、`needs_human_semantic_judgment` 3（P005_REV004、P019_REV011、P019_REV013）。
- C2：新增统一 10 条名称红旗清单（`phase_c_audit.py::name_red_flag_register`，未改旧 `machine_screen` 73 条统计）：author_year_surname 4（P003_R044、P008_R179、P013_R048、P015_R017）、single_token_name 1（P004_R026）、url_in_name 1（P008_R406）、edge_punctuation_fragment 4（P017_R040、P017_R068、P017_R145、P017_R193）；全部仅作 `ISOLATED_PENDING_HUMAN_REVIEW`，不自动拒绝/改名/合并。重复复核：同篇重复目标名 14 组/28 条关系（source_data_duplicate 8、identity_unclear 5、parser_duplicate_or_misattribution 1=P017_R040/R193）；跨论文相同参考条目 12 组，全部 P014+P015；仅登记不合并/不删除。
- C3：全量人工复核包（C3 payload）汇总 7 焦点 + 73 候选 + 10 红旗 + 14 重复组 + 12 跨论文组 + 208 分类 + 271 其他 review_items（合计对账 479/479），已记录人工决定 0，全部 `human_decision=null`、`machine_verified=false`。
- CLI：`scripts/audit_shadow_cites_review.py` 新增 `--phase-c` 可选参数（默认输出不变）；旧输出 `AUDIT_COMPLETE_PENDING_HUMAN_DECISION ... s31_matches_report=True blind_spot_relations=10` 保持；`--phase-c` 输出 `PHASE_C_AUDIT_COMPLETE_PENDING_HUMAN_DECISION ...` 并写 8 个文件到 `storage/logs/shadow_phase_c_*`（gitignore，不入库）。运行前后 shadow SHA-256 一致。
- 测试：`python -m pytest` → **471 passed, 0 failed, 0 skipped, 0 errors（83.98 s）**（旧基线 445 + 新增 26；P002 数字引用旧断言 66→68 按修复后行为更新）。新增解析正反例、 citations 姓氏边界、208/10/14/12/7/73/479 审计固定断言、只读 SHA 不变、输出落盘与 CLI 测试。
- 提交：
  - `acf1d67` fix(extraction): 修复参考文献解析与引用姓氏规范化并新增阶段 C 只读审计
  - `79248bd` test(kg): 补充解析修复与阶段 C 只读审计回归测试
  - 本报告/文档提交：`docs/OPT_PHASE_C_REPORT.md`（本阶段报告）与 `docs/OPT_LOG.md` 追加。
- 阶段 C 报告：`docs/OPT_PHASE_C_REPORT.md`（结论 `PASS_WITH_OPEN_ITEMS`：离线交付完成，剩余人工判断事项已登记，原 shadow 未回写）。
- NOT_RUN：Neo4j 真实连接/导入、生产导入、在线 LLM、Hybrid+KG 端到端、PDF 真实页码补全、shadow 重生成/回写、人工裁决；gold 48 题仍 `verified=false`。

## 阶段 D 执行记录（2026-12-17，分支 `opt/phase-d`，起点 `3163e19`）

用户授权阶段 D：端到端真实问答诊断评测（P002 固定 12 道 dev 题）。未修改问答核心链路、prompt、引用校验规则、检索模式/reranker/embedding/top_k/并行策略、`config.yaml`、权重、gold、语料、切块、向量索引、阶段 C shadow；未连接 Neo4j；未运行 `hybrid_kg`；未提交 `.env`/缓存/日志/原始回答/临时脚本；未提交 `docs/CONVERSATION_SUMMARY.md`；未将诊断结果称为正式准确率；gold 仍全部 `verified=false`。

- 起始核对：分支 `codex实施上文里阶段123的优化` HEAD `3163e19a791dd50352512065ed06d3989d877e70` 与远端一致；基线 `python -m pytest` → 471 passed（91.31s）；`eval/gold.json` 中 P002 dev 恰好 12 题（全部 `verified=false`，不使用 heldout）。拉出本地分支 `opt/phase-d`。
- 模型切换：原 `.env` 模型 `glm-4.7-flash` 首轮在线运行 12 次尝试 = 11×HTTP 429 + 1×timeout、0 成功、3 题 error、9 题 pending，触发连续 3 题限流停止；第二轮续跑被中断。旧模型日志/结果/缓存保留在本地忽略目录作为环境限制证据，不纳入 12 题完成样本。用户将 `.env` 模型改为 `glm-4.7-flashx` 后：轻量探测 2/2 OK（30.4s、5.4s，0 429/timeout）；完整 `QAPipeline` smoke test（s24:Q1，hybrid/top_k=5，独立 smoke 缓存）`answered`，86.38s（检索 29.86s 含 rerank 29.07s；LLM 56.51s，1 attempt，2 引用，无警告）。
- 正式 12 题运行（全新输出/缓存文件，避免与旧模型混合）：mode=hybrid、top_k=5、串行 `max_concurrency=1`、60s 题间隔、`max_requests_per_run=60`、`max_consecutive_rate_limited=3`、LLM 重试参数沿用 config（max_retries=3，backoff 10/20/40s，truncation 12000）；因 smoke 模型延迟接近默认 60s，仅本次通过 `--timeout-seconds 120` 临时覆盖超时并在报告记录（`config.yaml` 未改）。输出/缓存/摘要/观测在 `storage/logs/phase_d_p002_diag_flashx.*`、`storage/cache/llm_responses_phase_d_p002_flashx.json` 等忽略路径。
- 结果：12/12 完成（`stop_reason=completed`）：answered 11、insufficient_evidence 1（s29_heldout:H3）、error 0、pending 0。请求账本 15 次尝试 = ok 12 + timeout 2 + truncated 1，**429 = 0**，cache_hits=0；重试 3 次全部在 s24:Q4（timeout→truncated→timeout→ok，426.38s）。平均单题耗时 101.02s，平均检索 35.99s（rerank 35.49s），平均模型延迟 65.0s。检索 gold@5 命中 15/20，11/12 题至少命中 1 个 gold；引用校验 3 题有警告（H3 丢弃无效引用并降级拒答；H4 间接引用裁剪；datasets 删除未落地数字 12 并删除 1 句），删除句子总数 1、正文保留无效内联引用数 0。s24 机械关键词覆盖 8/13（0.6154，仅机械子串，不是准确率）。
- 提交：
  - `c465357` feat(eval): 增加阶段 D 端到端问答诊断入口与纯函数汇总
  - `b4946a1` test(eval): 补充阶段 D 固定样本、汇总与只读观测离线测试
  - 本报告/文档提交：`docs/OPT_PHASE_D_REPORT.md`、`docs/OPT_LOG.md` 追加。
- 测试：`python -m pytest` → **483 passed, 0 failed, 0 skipped, 0 errors（86.73 s）**（471 + 新增 12 项离线测试；pytest 不访问网络/不调用真实 LLM）。
- 状态：`PASS_WITH_WARNINGS`（详见 `docs/OPT_PHASE_D_REPORT.md`：12 题完整完成，存在 2 timeout/1 truncated 重试、临时 120s 超时、个别答案/引用需人工复核）。
- NOT_RUN：Neo4j、`hybrid_kg`/图谱端到端、人工 gold verdict、阶段 E；未修改核心问答/prompt/引用校验/检索配置/权重/gold/语料/索引；未提交原始回答/缓存/日志/密钥。

## 阶段 E 执行记录（2026-12-17，分支 `opt/phase-e`，起点 `2abc80c`）

用户授权阶段 E：修复阶段 D 引用校验的两个确定性边界缺陷（声明引用外围格式、裁剪/删除后引用列表与正文不一致），离线回放阶段 D 12 题缓存并完成测试、文档、提交与同步。本阶段未调用任何真实 LLM API；未修改模型/prompt/超时/重试/max_tokens/并发/embedding/reranker/top_k/candidate_k/检索模式/`config.yaml` 默认值/权重/gold/语料/切块/索引/图谱；未提交 `.env`/缓存/日志/原始回答/临时脚本；未提交 `docs/CONVERSATION_SUMMARY.md`；阶段 D 原始产物未覆盖。

- 起点核对：`git fetch origin`、切换到 `codex实施上文里阶段123的优化`、`git pull --ff-only` 后 HEAD=`2abc80ce35455f45a7b877d43cdc7c77d72b2a61`（与阶段 D 文档提交一致）；工作区当时仅原有未跟踪 `.vscode/` 与 `docs/CONVERSATION_SUMMARY.md`；随后 `git switch -c opt/phase-e`。
- 缺陷 A（声明 ID 包装）：旧 `_resolve_id()` 不识别 `"[vector:P002:c0063]"`，导致阶段 D H3 报“丢弃无法对应检索证据的引用”并降级 `insufficient_evidence`。修复 `src/generation/citation_validator.py`：新增 `_normalize_declared_id()` 仅 `strip()` + 去最外层一对方括号；规范化后仍只接受本次检索真实存在的 `result_id` 或唯一裸 `chunk_id`，未知 ID/父块 `C1`/未检索 ID 仍拒绝。
- 缺陷 B/C（裁剪后引用列表残留）：旧 `validate_citations()` 在句子删除/数字指标删除/间接引用裁剪后仍按原 `kept_ids` 生成 citations，导致阶段 D H4 正文已删 `c0089` 但 citations/evidence_ids 仍含 `c0089`，datasets 整句删除含 `c0041` 但仍保留其引用。修复：基于最终 `answer_text` 重新提取仍出现的有效内联 ID（`present_ids`）；最终正文仍有内联引用时只保留这些 ID，按原顺序生成 citations 且 `citation_index` 从 1 连续编号，`evidence_ids` 同步；全部消除且无可展示文本时保持 `insufficient_evidence` 降级并清空引用；最终正文无内联引用的历史式回答保持声明证据并集兼容行为。未放宽数字/指标与引用校验规则。
- 离线回放：`scripts/eval_answer_diagnostic.py` 新增 `--offline-replay`；`src/evaluation/answer_diagnostic.py` 新增 `OfflineReplayCacheMiss`（继承 `BaseException`，绕过 LLMChannel/QAPipeline/batch_runner 的 `Exception` 捕获）与不联网的 `OfflineReplayLLM`；缓存文件缺失或任一题未命中立即退出（退出码 4），不重试、不退避、不回退真实 API。复制阶段 D 缓存到独立文件 `storage/cache/llm_responses_phase_d_p002_flashx_replay_phase_e.json`（SHA-256 `fae32aa8...`，复制前后与原件一致），输出均写入新路径 `storage/logs/phase_e_replay_p002_*`，未覆盖阶段 D 原产物（`phase_d_p002_diag_flashx.json`、`phase_d_p002_summary_flashx.json` 哈希前后不变）。回放 `run_parameters.execution_mode=offline_cache_replay`、`live_api_calls_allowed=false`，与阶段 D 真实 API 结果明确区分。
- 回放结果（缓存离线重算，非真实 API 新结果）：12/12 题 `cache_hits=12`、`attempts_total=0`、`retries=0`、`model_successful_responses=0`、`stop_reason=completed`；状态由阶段 D 的 11 answered + 1 insufficient_evidence（H3）变为 **12 answered / 0 insufficient_evidence / 0 error / 0 pending**；引用校验警告题数 3→2、降级拒答 1→0、删除句子总数仍 1、正文保留无效内联引用 0。H3 恢复为 answered（原文 + c0063，citation_index=1，无警告）；H4 正文不变，citations/evidence_ids 仅 c0066/c0065（index 1/2，保留裁剪 c0089 警告）；datasets 正文不变，citations/evidence_ids 仅 c0085/c0086（index 1/2，保留删除数字 12 与删除句警告）；其余 9 题状态/答案/引用不变。检索 top5 chunk 顺序与 gold 命中与阶段 D 完全一致：gold@5 15/20、至少命中 1 个 gold 11/12、全部命中 8/12；s24 机械关键词覆盖仍 8/13（0.6154，非准确率）。回放平均检索 34.79s（rerank 34.37s），批处理约 418s，脚本总耗时 448.3s。
- 测试：定向相关测试 61 passed；全量 `python -m pytest` → **495 passed, 0 failed, 0 skipped, 0 errors（100.89 s）**（阶段 D 基线 483 + 本阶段新增 12 项离线测试；pytest 不访问网络/不调用真实 LLM）。
- 提交：
  - `f19c596` fix(citations): 修复声明引用包装与裁剪后引用列表不一致，并支持离线缓存回放
  - 本报告/文档提交：`docs/OPT_PHASE_E_REPORT.md`、`docs/OPT_LOG.md` 追加。
- 状态：`PASS_WITH_WARNINGS`（两缺陷已修复且离线回放 12 题通过；保留记录：rerank 延迟、检索 recall、datasets 中文日期字面 `12` 仍导致整句删除与可读性下降、metrics 证据未定义定义仍 answered；按约束未修启发式、未改 prompt/config/模型）。
- NOT_RUN：真实 LLM API、Neo4j、`hybrid_kg`/图谱端到端、人工 gold verdict、重跑阶段 D 在线评测、修改缓存内容/权重/gold/语料/索引；未提交原始回答/缓存/日志/密钥。

## 阶段 F 执行记录（2026-12-17，分支 `opt/phase-f`，起点 `8b11791`）

用户授权阶段 F：本地检索延迟优化（受控变量实验）与 LLM 默认超时修正。本阶段未调用任何真实 LLM API；未修改/覆盖阶段 D/E 原始缓存与日志；未修改 `hybrid_kg`/KG/Neo4j 路径、语料/切块/索引/gold/权重/embedding/查询扩展/top_k/prompt/模型；未安装新依赖或下载模型；未提交 `.env`/缓存/日志/原始回答/临时脚本；未提交 `docs/CONVERSATION_SUMMARY.md`。

- 起点核对：`git fetch origin`、`git switch codex实施上文里阶段123的优化`、`git pull --ff-only origin codex实施上文里阶段123的优化` 后 HEAD=`8b11791aa9e4c2fb90b8608e54ad275b2f6b9b39`；随后创建并切换到 `opt/phase-f`。
- 离线基准：新增 `scripts/benchmark_local_retrieval.py`，复用固定 P002 dev 12 题（`mode=hybrid`、`top_k=5`、`rerank enabled=true`），MockLLM 不调用在线模型，记录每题 embed/vector_search/bm25/fuse/rerank/parent_expand/total、top5 与 gold 命中；并检查 rerank 输入长度：候选池 34～47 文本/题，query+text 最大 369 token（p95 309），无超 384/512 token，仅 30/488 超 256 token，字符最大 752，无异常超长块。基线复测：平均检索 35.53 s（rerank 35.10 s；embed 0.39），gold top5 15/20、至少命中 11/12、全部命中 8/12，12 题 top5 与阶段 D/E 一致；与阶段 E 参考 34.79 s / rerank 34.37 s 差异约 2%，属波动。
- 受控实验（同机串行，每变体只改一个变量，基线 30/512/16/threads8）：
  - cand24（candidate_k=24）：总 32.21 s、rerank 31.77 s（-9.5%），gold 15/20、11/12、8/12，top5 逐题一致；未达 20% 门槛，不采用。
  - cand20（candidate_k=20）：总 29.21 s、rerank 28.76 s（-18.1%），gold 15/20、11/12、8/12，`s24:Q1` top5 变动（`c0023`→`c0136`，gold 命中仍 2/4）；未达 20% 且 top5 变动，不采用。
  - maxlen256（max_length=256）：总 29.00 s、rerank 28.56 s（-18.6%），gold 15/20、11/12、8/12，4 题（Q4/Q5/H5/metrics）top5 排序/成员变动（gold 命中数未变）；未达 20% 且截断改变排序，不采用。
  - batch8（batch_size=8）：总 24.72 s、rerank 24.30 s（**-30.8%**），gold 15/20、11/12、8/12，**12 题 top5 与基线逐题完全一致**；满足质量与速度门槛，**采用**。
  - batch32（batch_size=32）：总 54.37 s、rerank 53.93 s（+53.6%），top5 一致；明显变慢，拒绝。
  - threads16（torch_threads=16，其余基线）：总 26.33 s、rerank 25.91 s（-26.2%），top5 逐题一致；需进程/环境级线程设置、无持久化配置项，未采用（仅记录）。
  - max_length=384 未单独运行：实测最长 369 token < 384/512，预期不截断；以 256 作为 max_length 对照。
- 最终决策：采用 `batch_size=8`（现有配置项，无新依赖/新运行参数）。更新配置后默认复测 `final_default`：候选池 30/512/**8**/threads8，平均检索 **24.98 s**、平均 rerank **24.55 s**（较基线 -30.0%；两次 batch8 测量 24.30/24.55 s，可复现），gold top5 **15/20**、至少命中 **11/12**、全部命中 **8/12**，12 题 top5 与基线逐题完全一致。
- 配置/代码变更：`config.yaml` 仅改 `retrieval.rerank.batch_size: 16→8` 与 `llm.timeout_seconds: 60→120`；`src/config/settings.py` 同步 `RerankConfig.batch_size=8`、`LLMConfig.timeout_seconds=120.0`，新增 timeout 必须 >0 的 `ConfigError` 校验；`src/retrieval/reranker.py` 默认 `batch_size=8`；`src/generation/llm_client.py` 默认 timeout=120.0。未改 max_retries/backoff/max_tokens/truncation_retry_max_tokens/prompt/模型/embedding/top_k/candidate_k/max_length。超时说明：120 s 仅基于阶段 D P002 12 题真实观察（平均模型延迟约 65 s、成功响应曾接近/超过 60 s），不是所有模型/时刻的通用 SLA。
- 测试：新增 `tests/test_phase_f_config_and_benchmark.py`（10 项：默认 timeout/batch_size、其他默认不变、非法 timeout 拒绝、`eval_answer_diagnostic.py` 默认 120s 与 `--timeout-seconds 45` 单次覆盖、基准固定 12 题、汇总、rerank 统计包装器、脱敏）；定向相关测试通过；全量 `python -m pytest` → **505 passed, 0 failed, 0 skipped, 0 errors（94.00 s）**（阶段 E 基线 495 + 新增 10；不访问网络/不调用真实 LLM）。
- 提交：
  - `c56d9b1` perf(retrieval): 调整 rerank 默认 batch_size 与 LLM 默认超时并增加本地检索基准
  - 本报告/文档提交：`docs/OPT_PHASE_F_REPORT.md`、`docs/OPT_LOG.md` 追加。
- 状态：`PASS`（保留问题：检索 recall 仍 15/20，metrics/datasets 边界未改，gold 仍全部 `verified=false`，120 s 非通用 SLA 且模型延迟本身未根本优化，threads16 仅记录未采用）。
- NOT_RUN：真实 LLM API/在线复测、Neo4j、`hybrid_kg`/KG 端到端、人工 gold verdict、全量 48 题 rerank 复测、max_length=384 单独变体、生产压测；未修改阶段 D/E 原始缓存与日志、权重/gold/语料/索引/模型/prompt。

## 阶段 G 执行记录（2026-12-17，分支 `opt/phase-g`，起点 `d086c5e`）

用户授权阶段 G：G1 离线检索召回（固定 P002 dev 12 题）与 G2 答案边界收口（等价日期归一、指标定义不足拒答）。本阶段未调用任何真实 LLM API；未修改语料/切块/索引/gold/权重/prompt/`config.yaml` 默认检索参数、阶段 D/E/F 原始缓存与日志；未连接 Neo4j；未运行 `hybrid_kg`；未提交 `.env`/storage 缓存/日志/原始回答/临时脚本；未提交 `.vscode/` 与 `docs/CONVERSATION_SUMMARY.md`；`eval/gold.json` 仍全部 `verified=false`。

- 起点核对：`git status --short --branch` 当前分支 `opt/phase-g`，工作区仅原有未跟踪 `.vscode/` 与 `docs/CONVERSATION_SUMMARY.md`；`git fetch origin` 后 HEAD=`origin/opt/phase-f`=`d086c5eabb0e8c7b72d1298f82bb4f0826da51a8`（与阶段 F 完成提交一致）；`opt/phase-g` 基于阶段 F 完成提交，无既有阶段 G 提交需覆盖。
- G1 基线复现：`scripts/benchmark_local_retrieval.py --label phase_g_baseline`（输出 `storage/logs/phase_g_baseline.json`，忽略路径）→ 平均检索 **26.91 s**（rerank 26.27 s；阶段 F 均值 24.98/24.55 s，高约 7.7% 属负载波动），gold@5 **15/20**、至少命中 **11/12**、全中 **8/12**，**12 题 top5 与阶段 F 逐题完全一致**，基线成立。
- G1 分层诊断：新增 `scripts/diagnose_phase_g_retrieval.py`（本地检索，不调用真实 LLM），`--scope p002_dev` 输出 `storage/logs/phase_g_diag_p002_dev_baseline.json`（平均检索 25.98 s / rerank 25.54 s）。12 题 5 个缺失 gold（Q1 c0032 v3/bm5/rrf2/rerank15 0.2052、c0028 v13/bm7/rrf8/rerank18 0.1225；Q2 c0021 v7/bm-/rrf19/rerank6 0.6570；Q4 c0055 v-/bm4/rrf23/rerank30 0.1087；H2 c0051 v9/bm8/rrf5/rerank6 0.4314）全部在 RRF 候选池且 `v3_s30` 可索引，全部丢在 rerank 层；Q2 c0021、H2 c0051 距 top5 仅一位。
- G1 候选（每次一个通用信号，未重复已否定方向）：
  - 候选 A 父块组内重排分数聚合（`rerank_score + λ·max(同父其他重排分)` / `max(own, α·父组最大)`）：离线在已存候选池/分数上 λ=0.3/0.5 可到 16/20、12/12、9/12（H2 c0051 进 top5），但 Q2 已命中 gold c0032 被挤出 top5（违反门槛 b）；λ=0.05～0.2 仍丢 c0032 且无增益；parent_max 另丢 Q1/Q4 gold；拒绝。
  - 候选 B 内容级跨语言 BGE-M3 相似度（原问/扩展问 × 仅子块正文 cosine，不改 reranker 输入/索引）：1–2 题 smoke 实际运行，Q2 c0021 原问 cosine 第 4/47，但 H2 c0051 仅第 33/39（扩展问 20/39）无法改善 H2，且额外编码 39～47 子块实测 +25.8 s/+29.8 s 每题，超延迟门槛 f（≤1.2×25 s≈30 s）；拒绝，未跑全量 12。
  - 候选 C 重排低置信区间用 RRF 名次破平（rerank 置信带内按已有 RRF 池名次重排，零额外推理；与 S26 全局线性融合不同，不混分数尺度）：离线 margin 扫描 0.08/0.10/0.11=15/20；仅 **margin=0.12** 为 16/20、12/12、9/12、无已命中 gold 丢失但 11/12 题 top5 顺序/成员变化；0.13/0.15 为 15/20 但丢 Q1 c0021；0.18 为 14/20 且丢 c0021；增益依赖 ±0.01 边界、属不稳定调参且改变 top5 成员/次序；拒绝。
  - 结论：无候选同时满足门槛 a–h，按门槛 h **保留阶段 F 默认检索配置与代码**；冻结参数 hybrid、top_k=5、candidate_k=30、max_length=512、batch_size=8、RRF k=60、BGE-M3、bge-reranker-v2-m3。
- G1 最终范围核验（最终配置实际运行，非候选调参）：
  - dev 34 题 `--scope dev`（输出 `storage/logs/phase_g_diag_dev34_final.json`）：gold@5 **32/42**、至少命中 **28/34**、全中 **25/34**，平均检索 **27.48 s**（rerank 27.05 s）；34/34 题 top5 与阶段 A 全量串行基线逐题完全一致，无变化。
  - heldout 14 题（方案冻结后一次最终运行，`--scope heldout`，输出 `storage/logs/phase_g_diag_heldout14_final.json`）：gold@5 **14/14**、至少命中 **14/14**、全中 **14/14**，平均检索 **27.36 s**（rerank 26.93 s），与阶段 A 基线一致、无退化。
- G2 修复（`src/generation/citation_validator.py`、`src/evaluation/answer_diagnostic.py`、测试）：
  - 等价日期归一：新增 `_extract_dates`（中文年月日/月日、ISO、英文月份名 `December 2018`/`Dec. 2018`/`December 20, 2018`/`20 December 2018` 等）、`_date_equivalent`（答案写出的 year/month/day 分量须在证据某个日期表达中全部等价存在）与 `_mask_supported_dates`（仅在抽取数字/指标前遮盖已等价校验通过的日期，普通数字仍严格字面校验）。datasets 首句 `2018 年 12 月` 与 c0041 `December 2018` 等价，回放保留首句与 c0041 引用，无警告、无残句；反例（年/月/日不符、证据只有裸 2018、`12 个数据集`/`12%`）仍整句删除。
  - 指标定义不足：新增 `_metric_definition_terms`（仅在“定义/含义/怎么计算/如何计算/计算方式/是什么”等定义问法 + 指标线索同时命中时触发，返回目标指标词）与 `_evidence_defines_metric`（在目标指标词附近窗口检测定义/计算/公式线索，只有指标名 `report Exact Match (EM) scores` 不算定义）；`validate_citations` 末尾若命中且所引证据无定义/计算，则降级 `insufficient_evidence` 拒答、清空 citations/evidence_ids、保留 retrieval_results，并追加 `METRIC_DEFINITION_MISSING_WARNING` 警告；`answer_diagnostic` 新增 `metric_definition_missing` 计数与警告标记。未改 prompt（仍 `qa-answer-v6-direct-citations`）、未升 `PROMPT_VERSION`；有定义/非定义指标问法/非指标定义问法均不误伤。
- G2 离线回放：复制阶段 D 缓存到独立路径 `storage/cache/llm_responses_phase_d_p002_flashx_replay_phase_g.json`（SHA-256 前后均 `fae32aa8...`），输出 `storage/logs/phase_g_replay_p002_*`；`--offline-replay` 12 题 `cache_hits=12`、`attempts_total=0`、`retries=0`、`model_successful_responses=0`、`stop_reason=completed`、`execution_mode=offline_cache_replay`、`live_api_calls_allowed=false`。结果：**11 answered / 1 insufficient_evidence（metrics）/ 0 error / 0 pending**；警告题数 **2**（H4 间接引用裁剪 1、metrics 指标定义不足 1）、降级拒答 **1**（metrics）、删除句子 **0**、未落地数字/指标警告 **0**、正文保留无效内联引用 **0**、`metric_definition_missing=1`；s24 机械覆盖仍 8/13（0.6154，非准确率）。H3/H4 阶段 E 修复保持；其余 9 题状态/正文/引用不变；datasets 恢复为 answered / c0041,c0085,c0086（citation_index 1/2/3，完整两句）；metrics 变 insufficient_evidence / 0 引用、拒答 `根据当前检索证据，无法确定。`、`downgraded_to_refusal=true`。回放检索 top5 与阶段 E 逐题一致（gold@5 15/20、11/12、8/12）；平均检索 26.14 s（rerank 25.71 s），批处理约 313.8 s。阶段 D/E 原始缓存与日志哈希回放前后不变（D 缓存 `fae32aa8...`、D diag `50eccb1f...`、D summary `5c41cc55...`、E diag `f6fc0141...`、E summary `7898a85d...`）。未调用真实 API；离线回放无法验证模型对新规则的生成侧表现与人工正确性，已在报告明确标注。
- 测试：新增 `tests/test_phase_g_boundaries.py`（9 个函数、23 项参数化用例：等价日期正例 8、不完整/错日期反例 4、普通未支撑数字仍拦截、metrics 定义不足降级、有定义保持 answered 3 组、非定义指标问法不降级 3 组、非指标定义不降级、诊断警告计数）；`tests/test_phase_e_citation_boundaries.py` 中删句引用清理测试样例改为不匹配日期 `2018 年 11 月`（保留原行为覆盖）。定向 8 个测试文件 → **88 passed**；全量 `E:/anaconda/python.exe -m pytest`（日志 `storage/logs/phase_g_final_pytest.log`）→ **528 passed, 0 failed, 0 skipped, 0 errors（89.53 s）**（阶段 F 基线 505 + 新增 23；不访问网络/不调用真实 LLM）。
- 提交：
  - `3b2df3a` fix(citations): 收口等价日期与指标定义边界并补充阶段 G 检索诊断
  - 本报告/文档提交：`docs/OPT_PHASE_G_REPORT.md`、`docs/OPT_LOG.md` 追加。
- 状态：**PASS**（G1 按门槛 h 保留阶段 F 默认配置；G2 两项边界修复完成并通过离线回放与全量测试；保留问题：检索 recall 仍 15/20 且 5 个缺失 gold 仍丢在 rerank 层、metrics 仅校验层降级未在线验证、gold 仍全部 `verified=false`、模型延迟/120 s 超时 SLA 与 hybrid_kg/Neo4j/真实 API 超时验收/gold 人工验证/最终 48 题验收留待阶段 H）。
- NOT_RUN：真实 LLM API、Neo4j、`hybrid_kg`/KG 端到端、人工 gold verdict、阶段 D/E/F 原始缓存与日志修改、语料/切块/索引/gold/权重/prompt/config 修改、生产服务压测；dev 34/heldout 14 仅离线检索对照未生成答案；候选 B 未跑全量 12 题、候选 A/C 未生产实现与端到端计时运行。
