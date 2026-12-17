# 阶段 F 验收报告：本地检索延迟与 LLM 超时默认值优化

日期：2026-12-17。分支：`opt/phase-f`，起点 `8b11791aa9e4c2fb90b8608e54ad275b2f6b9b39`（`codex实施上文里阶段123的优化` 同步自 `origin` 后的 HEAD）。
代码/测试提交：`c56d9b124aee905d19d38b4d7ed004e064b3ea08`（`c56d9b1`，默认配置调整、离线检索基准脚本与 10 项测试）；本报告与 `docs/OPT_LOG.md` 随最终文档提交入库。
**状态：PASS**（本地检索默认 `batch_size` 由 16 调整为 8：固定 12 题平均 rerank 35.10 s→24.55 s，降低 30.0%，12 题 top5 与基线逐题完全一致，gold@5 保持 15/20；LLM 默认超时 60 s→120 s，校验与测试通过；保留的已知边界问题见第 8 节）。

约束确认：本阶段**未调用任何真实 LLM API**；**未修改或覆盖阶段 D/E 原始缓存与日志**（阶段 D `storage/cache/llm_responses_phase_d_p002_flashx.json`、阶段 E 回放缓存及 `phase_d/phase_e` summary 等哈希前后不变）；未修改 `hybrid_kg`/KG/Neo4j 路径，未连接 Neo4j；未修改语料、切块、索引、gold、embedding、查询扩展、`top_k`、prompt、模型权重或判定规则；未安装新依赖、未下载模型、未做量化或换模型；未提交 `.env`/storage 缓存/日志/原始回答/临时脚本；未提交 `docs/CONVERSATION_SUMMARY.md`（保持未跟踪）；离线检索对照不能称为在线回答准确率，`eval/gold.json` 仍全部 `verified=false`。

## 1. 起点与基线确认

- 起点同步：`git fetch origin`、`git switch codex实施上文里阶段123的优化`、`git pull --ff-only origin codex实施上文里阶段123的优化` 后 HEAD=`8b11791aa9e4c2fb90b8608e54ad275b2f6b9b39`；工作区仅原有未跟踪 `.vscode/` 与 `docs/CONVERSATION_SUMMARY.md`；随后 `git switch -c opt/phase-f`。
- 固定样本：复用阶段 D/E 选择逻辑，`eval/gold.json` 中 `paper_id=P002` 且 `split=dev` 的固定 **12 题**，保持原顺序；`mode=hybrid`、`top_k=5`、`rerank enabled=true`、`candidate_k=30`、`max_length=512`、`batch_size=16`、默认 torch 线程 8。
- 基准脚本：新增 `scripts/benchmark_local_retrieval.py`，只构建本地检索运行时（`MockLLM`，不调用在线模型），逐题记录 `embed`/`vector_search`/`bm25`/`fuse`/`rerank`/`parent_expand`/`total`、top5 chunk 与 gold@5 命中，以及送入 rerank 的文本数与字符长度统计；输出写入 Git 忽略的 `storage/logs/phase_f_local_retrieval_*.json`。
- 基线复测（`--label baseline`，本机串行实测）：平均检索 **35.53 s/题**，其中 embed 0.39 s、vector_search 0.02 s、bm25 0.02 s、fuse 0.003 s、**rerank 35.10 s**；gold top5 **15/20**、至少命中 1 个 gold **11/12**、全部 gold 命中 **8/12**；12 题 top5 chunk 列表与阶段 D/E 报告一致。与阶段 E 离线回放参考（总 34.79 s、rerank 34.37 s）差异约 +1.6%～+2.1%，属同机运行波动，基线成立。
- rerank 输入检查：固定 12 题候选池为 **34～47 条文本/题**（两路各取 30 再 RRF 去重，故多于 30）；用 reranker tokenizer 实测 query+text 长度最大 369 token、p95 309 token，**无一条超过 384 或 512 token**，仅 30/488 条超过 256 token；字符长度最大 752、平均约 480 字符。没有发现异常超长块（如失控截断/空块）。

## 2. 受控实验（每次只改变一个变量）

全部实验在同一台机器（16 逻辑核/8 物理核，默认 torch threads=8）、同一固定 12 题、同一索引/模型上**串行独占**运行；每个变体相对基线只改一个参数，其余参数保持基线值。

| 变体 | candidate_k | max_length | batch_size | torch_threads | 平均检索 total (s) | 平均 rerank (s) | rerank 相对基线 | gold top5 | 至少命中题数 | 全部命中题数 | 每题 top5 与基线一致 | 结论 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| baseline | 30 | 512 | 16 | 8 | 35.53 | 35.10 | — | 15/20 | 11/12 | 8/12 | 是（基准） | 基线 |
| cand24 | 24 | 512 | 16 | 8 | 32.21 | 31.77 | -9.5% | 15/20 | 11/12 | 8/12 | 是 | 降幅不足 20%，未采用 |
| cand20 | 20 | 512 | 16 | 8 | 29.21 | 28.76 | -18.1% | 15/20 | 11/12 | 8/12 | 否（仅 `s24:Q1`：`c0023`→`c0136`，gold 命中仍 2/4） | 降幅不足 20% 且 top5 变动，未采用 |
| maxlen256 | 30 | 256 | 16 | 8 | 29.00 | 28.56 | -18.6% | 15/20 | 11/12 | 8/12 | 否（`s24:Q4`、`s24:Q5`、`H5`、`metrics` 的 top5 成员/排序变动，gold 命中数未变） | 降幅不足 20% 且截断改变排序，未采用 |
| batch8 | 30 | 512 | 8 | 8 | 24.72 | 24.30 | **-30.8%** | 15/20 | 11/12 | 8/12 | **是（12/12 完全一致）** | **满足门槛，采用** |
| batch32 | 30 | 512 | 32 | 8 | 54.37 | 53.93 | +53.6% | 15/20 | 11/12 | 8/12 | 是 | 明显变慢，拒绝 |
| threads16 | 30 | 512 | 16 | 16 | 26.33 | 25.91 | -26.2% | 15/20 | 11/12 | 8/12 | 是 | 有下降但依赖进程/环境线程设置，未写入配置；未采用 |
| final_default（更新配置后复测） | 30 | 512 | **8** | 8 | **24.98** | **24.55** | **-30.0%** | **15/20** | **11/12** | **8/12** | **是（12/12 完全一致）** | 采用后默认配置复测，确认可复现 |

说明与补充：

- **采用 `batch_size=8` 的理由**：唯一同时满足“gold top5 不低于 15/20、每题命中无退化、rerank 明确降低 ≥20%”且现有配置项直接支持、无需新增依赖/运行参数的方案。两次独立运行（batch8 与更新默认后的 final_default）分别测得 rerank 24.30 s 与 24.55 s（相对基线 -30.8% / -30.0%），平均总耗时 24.72 s / 24.98 s；12 题 top5 列表与基线逐题完全一致，效果可复现。较慢原因判断为 BGE reranker 在 CPU 上按 batch 内最长序列做 padding，`batch_size=8` 降低 padding 浪费；`batch_size=32` 明显放大 padding/计算开销（+53.6%）。
- `candidate_k=24/20`：top5 gold 总数不变，但 `candidate_k=20` 已改变 `s24:Q1` 第 5 名（非 gold 块替换），且降幅未达 20% 门槛，不采用。
- `max_length=256`：仅截断 30/488 对超 256 token 输入，已导致 4 题 top5 成员/排序变化（gold 命中数未下降），且降幅 18.6% 未达门槛，不采用。
- `max_length=384` 未单独运行：tokenizer 实测本题集最长输入 369 token < 384 且 < 512，预期不触发截断，与 512 等价；已用更激进的 256 作为 max_length 对照（其余未测项见第 8 节）。
- `threads=16`：单变量实验显示可降低 rerank 26.2% 且 top5 不变，但当前框架没有持久化线程配置项，改线程需要进程/环境级设置，且不同机器/CPU 拓扑可移植性不确定；为避免引入新的运行配置复杂度，本阶段不采用，仅作为后续可评估的观察记录。
- 耗时观测为同机串行离线检索结果，环境/CPU 调度会带来秒级波动；所有变体输出保存在本地忽略路径 `storage/logs/phase_f_local_retrieval_*.json`（不提交）。

## 3. 最终默认配置变更

1. `config.yaml`：`retrieval.rerank.batch_size: 16 → 8`；`llm.timeout_seconds: 60 → 120`（附注释说明 120 s 来源与边界）。其余字段未改。
2. `src/config/settings.py`：`RerankConfig.batch_size` 默认 `16 → 8`；`LLMConfig.timeout_seconds` 默认 `60.0 → 120.0`；`_validate_ranges()` 增加 `if not settings.llm.timeout_seconds > 0: raise ConfigError("llm.timeout_seconds 必须大于 0")`。
3. `src/retrieval/reranker.py`：`BgeReranker.__init__` 默认 `batch_size` 同步为 8（`build_runtime` 原本即从配置传入，行为一致）。
4. `src/generation/llm_client.py`：`OpenAICompatibleLLM.__init__` 默认 `timeout_seconds` 同步为 120.0，避免直接构造客户端时回退到旧默认 60 s；`build_runtime` 仍使用 `settings.llm.timeout_seconds`。
5. 未改动 `max_retries`、`retry_base_delay`、`retry_max_delay`、`max_tokens`、`truncation_retry_max_tokens`、prompt、模型名、并发或其他配置默认值。

### 3.1 LLM 默认超时 120 s 的风险说明

- 阶段 D 真实调用观察（P002 固定 12 题，模型 `glm-4.7-flashx`）：平均模型延迟约 65.0 s/题，单次成功响应最高约 64.75 s，且曾出现接近/超过 60 s 的成功响应，原 60 s 默认超时会过早判超时并触发重试；阶段 D 当时只能用 `--timeout-seconds 120` 临时覆盖。
- 因此本阶段将默认 `llm.timeout_seconds` 调整为 120 s 仅针对上述已观察到的现实问题；**120 s 是基于当前 P002 12 题的实测观察值，不是所有模型、所有网络条件、所有时刻的通用 SLA**。服务端拥塞、模型切换、推理长度增加或网络抖动仍可能导致超时；重试次数与退避参数未改，超时仍会按现有有限重试策略重试，只是在 60–120 s 区间的响应不再被过早截断。
- 本阶段未调用真实 LLM 验证 120 s 的新端到端延迟/成功率；实际效果需要在后续允许真实调用的阶段/运行中观察，不能把配置调整当作模型延迟问题的最终解决。

## 4. 测试

- 新增 `tests/test_phase_f_config_and_benchmark.py`（10 项测试）：默认配置 `llm.timeout_seconds=120` 与 `rerank.batch_size=8`（含 Pydantic 默认值与 `BgeReranker` 默认值）、其他配置默认值未被改变、超时 `0`/负数被 `ConfigError` 拒绝、`eval_answer_diagnostic.py` 不传 `--timeout-seconds` 时使用默认 120 s 且 `--timeout-seconds 45` 单次覆盖仍生效、离线基准固定 12 题选择、汇总纯函数、rerank 输入统计包装器透明性、配置脱敏不泄漏密钥。
- 相关定向测试（`tests/test_phase_f_config_and_benchmark.py`、`test_optimization.py`、`test_pipeline*.py`、`test_api_safety.py`、`test_llm_channel.py`）全部通过。
- 全量 `python -m pytest` → **505 passed, 0 failed, 0 skipped, 0 errors（94.00 s）**（阶段 E 基线 495 + 本阶段新增 10）；测试不访问网络、不调用真实 LLM。

## 5. 修改文件清单

- `config.yaml`：默认 `retrieval.rerank.batch_size=8`、`llm.timeout_seconds=120`（仅此两项默认值变更，附说明注释）。
- `src/config/settings.py`：同步 `RerankConfig.batch_size=8`、`LLMConfig.timeout_seconds=120.0`，新增 timeout 正值校验。
- `src/generation/llm_client.py`：同步 `OpenAICompatibleLLM` 默认 timeout=120.0。
- `src/retrieval/reranker.py`：同步 `BgeReranker` 默认 `batch_size=8`。
- `scripts/benchmark_local_retrieval.py`：新增固定 12 题本地检索离线基准脚本（不调用真实 LLM，输出忽略路径）。
- `tests/test_phase_f_config_and_benchmark.py`：新增 10 项离线测试。
- `docs/OPT_PHASE_F_REPORT.md`（本报告）与 `docs/OPT_LOG.md` 阶段 F 记录。
- 未修改：`eval/gold.json`、`eval/splits.json`、语料/切块/索引/图谱/模型权重、prompt、`query_expand.py`、`qa_pipeline.py` 检索逻辑、阶段 D/E 缓存与日志、`.env`。

## 6. 未修改项与 NOT_RUN

- **未调用真实 LLM API**；未重跑阶段 D 在线问答，也未把离线检索对照说成在线回答准确率。
- **未修改阶段 D/E 原始缓存与日志**（阶段 D 缓存 SHA-256 `fae32aa8...`、阶段 E 回放缓存同一哈希、阶段 D summary SHA-256 `5c41cc55...`、阶段 E summary SHA-256 `7898a85d...` 校验前后一致）；本阶段基准输出全部写入本地忽略的 `storage/logs/phase_f_*`。
- **不修改 hybrid_kg/KG/Neo4j 路径**；未连接/启动/导入 Neo4j，未运行 KG/`hybrid_kg` 端到端。
- 未修改 embedding、rerank 模型权重、`model_path`、`candidate_k=30`、`max_length=512`、`top_k=5`、prompt、判定规则、gold、语料、切块、索引；未安装或下载任何依赖/模型；未做量化。
- NOT_RUN：`max_length=384` 单独变体（理由见第 2 节 token 长度测量）、全量 48 题（dev+heldout）rerank 延迟复测、真实 LLM 在 120 s 超时下的在线复测、人工 gold verdict（`verified=false` 未改）、阶段 D/E 结果重算、Neo4j/KG、生产服务压测。

## 7. 仍未解决的问题

- **检索 recall 未提升**：固定 12 题 top5 gold 命中仍为 15/20、至少命中 1 个 gold 11/12、全部命中 8/12；H2 的 gold `P002:c0051` 仍未进 top5。本阶段只优化延迟与超时默认值，未改检索排序/查询扩展/索引。
- **metrics/datasets 边界**：`s29_eval19:P002:metrics` 证据未定义 Exact Match 但状态仍 `answered`；datasets 中文日期字面 `12` 仍触发数字校验整句删除与可读性下降（阶段 E 已记录，本阶段未修启发式）。
- **gold 未人工验证**：`eval/gold.json` 仍全部 `verified=false`；本阶段结论仅为离线检索对照与配置测试，不是人工确认的答案质量结论。
- **LLM 延迟仍未根本解决**：默认超时提高到 120 s 只降低 60–120 s 响应的提前超时/重试风险，阶段 D 实测平均约 65 s 的模型延迟本身未优化；120 s 不是通用 SLA。
- **threads 优化仅观察**：`torch_threads=16` 可进一步降低 rerank，但未纳入配置；如后续需要，可在受控环境支持线程配置后另行评估。
