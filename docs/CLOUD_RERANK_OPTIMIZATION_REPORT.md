# 云端重排 API 接入与持久化分数缓存优化记录

2026-12-26 · 分支 `feat/cloud-rerank-api-and-cache` · 活动切块 `v3_s30_pages_p020` · 默认图谱 `curated_v3`

本文记录针对本机 CPU 重排性能瓶颈实施的**云端重排 API（方案 3）**与**可验证持久化重排分数缓存（方案 4）**的瓶颈诊断、架构改动、接入配置、实测耗时对比及边界说明。

---

## 一、背景与瓶颈诊断

在将默认生成模型切换至 `glm-5.3-flash`（`reasoning_effort=low`）后，首轮 10 次问答中模型推理平均仅耗时 **3.48s**，但端到端平均耗时仍高达 **71.92s**，其中本地重排阶段平均耗时 **67.58s**（占比约 94%）。

根因定位如下：

1. **硬件与运行时限制**：本机无 NVIDIA GPU（纯 CPU 16 逻辑核、AVX-512、`torch 2.15.0+cpu`），未安装 `onnxruntime` / `openvino`。
2. **高计算密度**：[src/retrieval/reranker.py](../src/retrieval/reranker.py) 中的本地 `BgeReranker` 使用 `FlagReranker(..., use_fp16=False)` 运行 568M 参数（24 层 XLM-RoBERTa-Large）的 `bge-reranker-v2-m3` FP32 全精度推理。
3. **候选池规模**：[config.yaml](../config.yaml) 中 `candidate_k: 30`（向量 30 + BM25 30），RRF 融合去重后每题实际向重排器送入约 **41–53 个子块**。
4. **负载与重复计算**：测试期间存在其他评测负载放大了 OpenMP 线程争抢；同时多组消融/重复问答会对相同的 `(query, candidate_text)` 重复计算重排分数，已有内存缓存 [src/retrieval/rerank_cache.py](../src/retrieval/rerank_cache.py) 此前默认未接入运行时且不支持跨进程持久化。

---

## 二、实施方案与核心改动

### 1. 方案 3：云端标准 `/rerank` 重排适配器（`ApiReranker`）

在 [src/retrieval/reranker.py](../src/retrieval/reranker.py) 中新增 `ApiReranker(BaseReranker)` 与统一构建入口 `build_reranker(rerank_cfg, project_root=...)`：

- **协议兼容与 URL 归一化**：采用标准 OpenAI/Cohere 风格 `POST /rerank` 协议（`model` / `query` / `documents` / `top_n` / `return_documents: false`）。`normalize_rerank_url()` 自动处理 `base_url`：末尾已是 `/rerank` 原样保留，否则自动补拼 `/rerank`。
- **多厂商响应解析与完整性校验**：`_parse_api_rerank_scores()` 兼容顶层 `results`、DashScope 风格 `output.results` 及 `data` 列表，同时支持 `relevance_score` 与 `score` 字段；严格校验返回的文档 `index` 覆盖完整 `0..N-1`、无重复、分数均为有限浮点数，并按原始输入顺序还原分数向量。
- **有限重试与安全边界**：对 `HTTP 429`、`408`、`5xx`、连接超时与网络瞬断执行有限指数退避重试（默认 `max_retries=2`，`retry_base_delay=1.0`）；对 `401`/`403`/`400` 立即失败不重试；禁用重定向（`_NoRedirect`）；所有异常和日志绝不回显 `RERANK_API_KEY`、`Authorization` 请求头或原始响应体。
- **拒绝静默降级**：当 `provider=api` 但缺失 `RERANK_API_KEY` / `RERANK_BASE_URL` / `RERANK_MODEL_NAME` 时，启动阶段即抛出 `DependencyError`，拒绝“假装重排”。
- **统一接入运行时与评测脚本**：[src/pipeline/qa_pipeline.py](../src/pipeline/qa_pipeline.py) 的 `build_runtime()` 与 [scripts/evaluate_kg_heldout.py](../scripts/evaluate_kg_heldout.py) 均改为通过 `build_reranker()` 组装重排器（测试显式注入的自定义 `reranker` 保持原样不包裹）。

### 2. 方案 4：可验证持久化重排分数缓存（`RerankScoreCache`）

升级 [src/retrieval/rerank_cache.py](../src/retrieval/rerank_cache.py)，在完全保留原有内存接口与直接构造默认 `enabled=False` 语义的前提下增加落盘持久化：

- **强指纹缓存键防串用**：键为 SHA-256 哈希，完整覆盖 `query`、`candidate_text`、`model_id`、`tokenizer_id`、`max_length`、`precision`、`backend`、`normalize` 及 `extra`（API 模式下写入 `endpoint_digest`——即规范化 URL 的 SHA-256 前 16 位）。切换模型、后端（`local` ↔ `api`）或接口地址自动失效，不串用旧分。
- **原子落盘与容错**：JSON 文件默认落盘至 `storage/cache/rerank_scores.json`（已被 `.gitignore` 忽略），写入采用临时文件 + `os.replace` 原子替换；单次 `put_many` 批量刷盘一次；遇到损坏或旧 schema 文件记录告警并按空缓存重建；超出 `max_entries`（默认 5,000）按 FIFO 淘汰。
- **安全与图谱边界**：磁盘文件仅保存哈希键与有限浮点分数，绝不写入 API Key、请求头或明文 URL；图谱槽位（`chunk_id is None`）不参与重排也不写缓存。

### 3. 配置体系与运行就绪检查

- [src/config/settings.py](../src/config/settings.py)：扩展 `RerankConfig`（`provider`、`model_name`、`base_url`、`api_key`、`timeout_seconds`、`max_retries`、`retry_base_delay`、`cache_enabled`、`cache_path`、`cache_max_entries`），支持 `.env` 环境变量覆盖与范围校验，并在 `Settings.redacted()` 中对 `retrieval.rerank.api_key` 脱敏为 `***`。
- [config.yaml](../config.yaml)：默认保持 `provider: local`（不破坏纯离线默认行为与阶段 F 既有配置契约），默认开启持久化分数缓存 `cache_enabled: true`。
- [.env.example](../.env.example)：补充云端重排 API 环境变量接入模板。
- [scripts/check_readiness.py](../scripts/check_readiness.py)：区分输出 `provider=api`（模型名、`api_key_configured`、`cache`）与 `provider=local`（权重存在状态、`cache`），保持原有 JSON 字段向后兼容。

---

## 三、接入与回退方式

在项目根目录 `.env` 中填入云端 Rerank 配置（密钥绝不写入 `config.yaml`）：

```dotenv
# 硅基流动（SiliconFlow）示例，与本地同款 BAAI/bge-reranker-v2-m3
RERANK_PROVIDER=api
RERANK_BASE_URL=https://api.siliconflow.cn/v1
RERANK_MODEL_NAME=BAAI/bge-reranker-v2-m3
RERANK_API_KEY=<你的密钥>
RERANK_TIMEOUT_SECONDS=30
RERANK_CACHE_ENABLED=true
RERANK_CACHE_PATH=storage/cache/rerank_scores.json
```

- **验证配置就绪**：`python -X utf8 scripts/check_readiness.py` 应显示 `Reranker: enabled=True provider=api model=BAAI/bge-reranker-v2-m3 api_key_configured=True cache=True`。
- **一键回退本地离线模式**：在 `.env` 中将 `RERANK_PROVIDER` 设为 `local`（或注释该行）即可秒级回退至本地 `models/reranker/bge-reranker-v2-m3`，且本地与云端缓存键自动隔离。

---

## 四、实测结果与验证

### 1. 硅基流动 `BAAI/bge-reranker-v2-m3` 实测（2026-12-26）

使用真实运行链 `build_runtime()`（本地 BGE-M3 + BM25 + Neo4j `curated_v3` + 定义通道 + 硅基流动 `BAAI/bge-reranker-v2-m3` + `glm-5.3-flash`）：

| 测试场景 | 重排耗时 | 检索/总耗时 | 结果核验 |
| --- | ---: | ---: | --- |
| 优化前参考：首轮 10 题本机 CPU 均值（含背景评测负载） | 67.58s | 71.92s（端到端） | LLM 均值 3.48s，瓶颈集中在 CPU 重排 |
| 冷重排：P002 单篇（`"RAG 使用什么检索器和生成器？"`，41 候选） | **1.176s** | 2.205s（检索） | Top-3：`def:P002:c0028`、`def:P002:c0032`、`vector:P002:c0057` |
| 热命中：同进程二次查询（P002） | **0.0018s** | 0.411s（检索） | 排序与冷跑 100% 一致 |
| 冷重排：跨篇查询（`"哪些论文用了 WebQSP？"`，53 候选含 49 块 + 4 图边） | **1.122s** | 1.595s（检索） | 4 篇 WebQSP 图谱边（P011/P014/P015/P016）全部保留 |
| 热命中：模拟重启新建重排器读磁盘缓存（跨篇 WebQSP） | **0.0042s** | 0.372s（检索） | `49/49` 全命中（`hit_rate=1.0`），排序与冷跑 100% 一致 |
| 全新冷启动端到端问答（P006 数据集题，`bypass_cache=True`） | **0.963s** | **5.528s（端到端）** | 检索 `1.379s`，`status=answered`，4 条引用全部校验通过 |

> **口径说明**：本轮实测为单机小样本功能与耗时烟雾验证；优化前 67.58s / 71.92s 为此前首轮 10 题在存在其他评测负载期间的均值，二者测算样本与负载环境不同，不作为严格同条件全量统计基准。

### 2. 安全与回归测试

- **缓存安全核验**：落盘文件 `storage/cache/rerank_scores.json`（实测后含 150 条条目）扫描 `sk-`、`bearer`、`authorization`、`siliconflow`、`api_key` 均为 **0 命中**。
- **新增单元测试**：[tests/test_api_reranker_and_cache.py](../tests/test_api_reranker_and_cache.py) 覆盖 URL 归一化、乱序索引还原、多厂商响应格式、429/5xx 重试与 401 不重试、密钥零泄漏、持久化缓存跨进程命中/端点切换失效/损坏容错/淘汰、环境变量覆盖与 `Settings.redacted()` 脱敏。
- **全量回归**：`python -X utf8 -m pytest -o addopts= -q --tb=short` 全部通过（**`933 passed, 0 failed`**）。

---

## 五、涉及文件清单

- [src/retrieval/reranker.py](../src/retrieval/reranker.py)：新增 `ApiReranker`、`normalize_rerank_url`、`build_reranker`。
- [src/retrieval/rerank_cache.py](../src/retrieval/rerank_cache.py)：升级 `RerankScoreCache` 支持原子 JSON 落盘、损坏容错与上限淘汰。
- [src/config/settings.py](../src/config/settings.py)：扩展 `RerankConfig`、环境变量覆盖、范围校验与 `redacted()` 密钥脱敏。
- [src/pipeline/qa_pipeline.py](../src/pipeline/qa_pipeline.py)：`build_runtime()` 切换为调用 `build_reranker()`。
- [scripts/evaluate_kg_heldout.py](../scripts/evaluate_kg_heldout.py)：共享骨架切换为调用 `build_reranker()`。
- [scripts/check_readiness.py](../scripts/check_readiness.py)：就绪检查兼容展示 `local` 与 `api` 两种重排模式及缓存状态。
- [config.yaml](../config.yaml)、[.env.example](../.env.example)：补充重排后端与持久化缓存配置项及环境变量示例。
- [tests/test_api_reranker_and_cache.py](../tests/test_api_reranker_and_cache.py)：新增 9 项离线单元测试。

---

## 六、后续可选方向（纯离线场景）

如需在不依赖网络的纯本机环境下进一步压低 CPU 重排耗时，可在不改动本轮 API 接入的基础上继续叠加：
1. RRF 融合后增加重排截断池（如仅送入 RRF Top-15~20 至本地重排器，并在 34 题开发集验证 `Recall@5`/`nDCG@5` 零退化）。
2. 利用本机 AVX-512 指令集，将本地 `bge-reranker-v2-m3` 导出为 ONNX Runtime / OpenVINO INT8 动态量化模型。
