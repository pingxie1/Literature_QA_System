# S23 优化实施记录

依据 `OPTIMIZATION_PLAN.md` 实施阶段 1–6；阶段 7（改结果节切块）按计划默认不做。
本轮未改原始语料、图谱结构，未放宽引用校验，未批量跑 19 篇，也未进入 S25。

## 结果总览

| 阶段 | 状态 | 说明 |
| --- | --- | --- |
| 1 引用闸门 + 父块展示 | 已完成 | 答案中的数字/百分数/指标名必须逐字落在**所引子块** `content`；不支撑的句子整句删除，删空降级 `insufficient_evidence`。提示词只展示子块章节路径，不再送父块/邻块正文 |
| 2 paper_id + 索引文本 | 已完成 | `answer_question` / 检索通道支持 `paper_id`，向量与 BM25 在 `top_k` 前过滤、融合后再限范围；索引文本去论文标题并去重章节路径，表类带题注 |
| 3 本地 BGE-M3 | 代码完成，未实跑 | 新增 `BGEM3Embedding` 与 `build_embedder`；`local` 缺路径/目录/依赖直接失败，禁止静默退回哈希；持久化向量索引带 manifest 校验，匹配时复用，不匹配才重建 |
| 4 BGE reranker | 代码完成，未实跑 | 默认关闭；开关打开且缺模型直接失败；只重排有 `chunk_id` 的子块，图谱命中保留原位置与 RRF 顺序，重排分数写 `rerank_score` |
| 5 短残渣不进索引 | 已完成并重切 | `min_indexable_chars` 进入 `ChunkingConfig` 生效（180）；独立短段落保留原文但 `indexable=False`；同一 `block_id` 短尾合并逻辑未动 |
| 6 截断只补一次 | 已完成 | `finish_reason=length` 且正文为空时仅再请求一次，`max_tokens` 8000 → 12000；缓存键继续含模型、`max_tokens` 等参数 |
| 7 结果节切块 | 未做 | 按计划仅在阶段 1–4 探针证明数字与比较对象稳定落在相邻子块时才做；本轮没有真实 BGE/rerank 探针证据 |

## 关键实现位置

- `src/generation/citation_validator.py`：`_NUMBER` / `_METRIC` 抽取与子块落地检查；`_grounded_sentences` 整句删除；`validate_citations` 只用 `kept_ids` 所引子块拼 `evidence_text`；接受唯一命中的裸 `chunk_id`。
- `src/retrieval/parent.py`、`src/generation/prompt_builder.py`：提示词 CONTEXT 只输出 `Matched.parent` 的章节路径，版本为 `qa-answer-v4-child-only-context`；`parent_max_chars` 参数保留兼容但不再把父块正文放进提示词。
- `src/retrieval/index_text.py`：`render_index_text` / `render_context_text` 为 BM25、向量脚本、重排共用；`filter_indexable` 读取 `metadata["indexable"]`。
- `src/embedding/bge_m3.py`、`src/embedding/factory.py`：BGE-M3 延迟导入、只接受本地目录、仅 `return_dense=True`、1024 维归一、查询不加指令前缀、CPU `use_fp16=False`。
- `src/embedding/vector_store.py`、`src/pipeline/qa_pipeline.py`、`scripts/build_vector_index.py`：向量索引 v2 格式与 manifest；运行时复用匹配的持久化索引，否则内存重建。
- `src/retrieval/reranker.py`、`src/pipeline/qa_pipeline.py`：候选池大小 `candidate_k`（默认 30）与最终 `top_k` 分离；`deduplicate_results` 后、`expand_to_parents` 前重排。
- `src/chunking/packer.py`、`src/config/settings.py`、`config.yaml`：`min_indexable_chars: 180`；短残渣保留但不进索引。
- `src/generation/llm_channel.py`：截断空正文单次重试提高额度；429 仍按有限次数退避并记 `RUNTIME_ERROR`。

## 测试与产物

- 全量测试：`365 passed in 57.45s`（含新增引用闸门、索引文本、向量后端、重排、短残渣、持久化索引与探针夹具）。
- 切块重建：`python scripts/build_chunks.py`，`ACTIVE=v3`；子块 4613、引用条目 1810、父块 1372，可索引 3369；重建校验失败 0，无父块子块 0，uid 唯一性测试通过。
- 固定探针脚本：`scripts/probe_optimization.py`；本轮以 `--provider hash --mode hybrid` 做离线链路冒烟，5 题 `paper_filter_ok=True`，未出现短残渣块；哈希召回只作结构冒烟，不作语义召回基线。

### 固定探针（哈希离线冒烟，非正式 BGE 结果）

| 编号 | 问题类型 | 期望章节 | 哈希 hybrid 前五是否含期望章节 | 备注 |
| --- | --- | --- | --- | --- |
| Q1 | 研究方法/组件 | 2.2 / 2.3 | 否 | 需要真实 BGE-M3 与 reranker 才可评价 |
| Q2 | 方法使用 | 2.2 / 2.3 | 否 | 同上 |
| Q3 | 数据集 | 3.1 | 是（第 3 名） | 论文范围过滤通过；数据集名精确落地由引用闸门测试覆盖 |
| Q4 | 评价指标 | 3.1 / 3.4 | 是（3.4 第 2 名） | 指标名只能来自所引子块 |
| Q5 | 实验结论 | 4.1 | 是（第 1 名） | `11.8%` 必须在所引子块；只在父块/邻块会被删除或拒答 |

## 未执行项与原因

1. 本机未安装 `FlagEmbedding` / `torch`，`models/` 下也没有本地 BGE-M3 / reranker 模型目录；因此阶段 3/4 只完成了代码、单元测试与失败即拒绝的路径验证，没有加载真实模型跑召回/重排。
2. `config.yaml` 的 `embedding.provider: local` 且 `model_path: null` 是刻意保持的安全默认：正式检索会明确失败，不会退回哈希。`storage/vector_db/vector_index.json` 仍是此前哈希 v1 产物，因缺少真实 BGE 模型未重建；正式使用前需安装依赖、配置本地模型目录并重新运行 `scripts/build_vector_index.py`（以及重跑探针）。
3. 在线 GLM-4.7-Flash 仍有服务端拥塞 429；本轮没有为了刷 `answered` 而批量调用或放宽校验。S22 的失败模式已由阶段 1/6 的程序侧约束覆盖。
