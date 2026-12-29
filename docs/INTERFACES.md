# 系统架构、数据结构与模块接口

> V2.1 的新增接口位于开发分支 `feat/v2.1-stages-1-to-3`。答辩封版基线仍锁定 `v2.0-thesis-final`（`main@4d468ca`）。实测范围见[优化历史第 18 节](OPTIMIZATION_HISTORY.md)。

本文汇总系统的整体调用关系、模块间核心数据结构以及可调用的公开接口。当前活动文本切块服务 20 篇复核文献（`v3_s30_pages_p020`），图谱默认接入 20 篇全关系投影 `curated_v3`（含 `DEFINED_AS`）并启用定义与术语通道。在线生成走 OpenAI 兼容接口，模型名以运行时配置为准。

## 模块调用关系

```text
用户
  |
  v
app.py（Streamlit，可选）或 answer_question()
  |
  v
QAPipeline
  |
  +------------------+------------------+
  |                  |                  |
  v                  v                  v
vector_search     bm25_search     match_entities
  |                  |                  |
  |                  |                  v
  |                  |            graph_search
  |                  |                  |
  +------------------+------------------+
                     |
                     v
               rrf_fusion
                     |
                     v
           deduplicate_results
                     |
                     v
              可选 rerank（本地 BGE / 云端 API + 持久化分数缓存）
                     |
                     v
       定义通道保底插槽（apply_definition_slots，
       hybrid/hybrid_kg 下绕开 rerank，支持定义关系时可回指原子块）
                     |
                     v
               build_prompt
                     |
                     v
             MockLLM 或在线 LLM
                     |
                     v
               parse_answer
                     |
                     v
            validate_citations
                     |
                     v
                AnswerResult
```

`mode` 为 `vector`、`hybrid` 或 `hybrid_kg`。正式默认是 `hybrid_kg`，并启用定义与术语专用通道（`retrieval.definition_channel.enabled=true`）。页面还可显式选择策略 `A` / `B` / `S` / `S3`：`S` 与 `S3` 只在单篇范围、问题明确询问该文出向引用时补图；`S3` 在可用时至少保留 3 个图槽。图服务不可用时回退到文本检索与本地定义索引。

正式运行前的数据准备链：

```text
ingest_reviewed_corpus
    |
    v
load_corpus / check_corpus
    |
    v
build_chunks          （读 Pxxx_clean.md 与同名 .pages.json）
    |
    +---------------------------+---------------------------+
    |                           |                           |
    v                           v                           v
BGE-M3 向量索引              BM25Searcher           build_definitions
    |                           |                  （data/definitions/<ver>/）
    +---------------------------+---------------------------+
                                |
                                v
                           QAPipeline

20 篇核验表 + 定义单一事实源 -> extract_graph(--version v3) -> build_curated_graph(--version v3)
                                                                      |
                                                                      v
                                                         Neo4j（默认 dataset_id=curated_v3）
                                                                      |
                                                                      v
                                                          graph_search / bridge_definitions
```

哈希向量只用于显式测试。线上图谱默认接入 `curated_v3`（20 篇、8 类关系，含 `DEFINED_AS`）；历史 `curated_v1` 与 `curated_v2` 隔离保留。页码来自切块元数据，说明见 [CORPUS_INGEST.md](CORPUS_INGEST.md)。

## 核心数据结构 `src/schemas/`

模块之间只传递以下对象：

- **Paper**：`paper_id`、`title` / `authors` / `year` / `abstract`、`source_file`（正文路径，不塞正文）、`review_status`（`unreviewed`、`FAIL`、`PASS_WITH_REVIEW`、`PASS`）、`dataset`（`formal` 或 `mock`）。`formally_admissible()` 要求 `dataset == formal` 且复核结论在 `FORMAL_REVIEW_STATUSES`（默认 `PASS` / `PASS_WITH_REVIEW`）内；任何函数都不会自动改写状态为 `PASS`，抽取 JSON 的 `quality_report` 不能代替复核结论。
- **Chunk**：`chunk_id`、`paper_id`、`content`、`section`、`page`、`block_type`（`paragraph`、`heading`、`table`、`figure_caption`、`formula`、`reference`、`other`）、`metadata`。表格、图注、公式、参考文献不并入普通段落。
- **Entity / Relation**：实体 6 类（`Paper`、`Author`、`Method`、`Task`、`Dataset`、`Metric`）；关系 8 类（`AUTHORED_BY`、`PROPOSES`、`USES`、`APPLIED_TO`、`USES_DATASET`、`EVALUATES_WITH`、`CITES`、`DEFINED_AS`）。`PROPOSES` 与 `USES` 严格互斥；每条关系须带可追溯证据；同名相近实体不自动合并，仅通过 `entity_id` 对齐或经 `GlobalConcept` + `INSTANCE_OF` 投影归并；同一 `relation_id` 证据变更时拒绝覆盖。
- **RetrievalResult / AnswerResult**：`source_type` 为 `vector`、`bm25`、`graph`、`definition`（图谱结果的 `chunk_id` 可为空）；答案状态为 `answered`、`insufficient_evidence`、`error`。`citations` 完全由程序按命中证据反查生成，模型自报的页码或伪造文献编号会被丢弃。

---

## 配置 `src/config/settings.py`

- `load_config() -> Settings`
- `get_embedding_config() -> dict`（只报告密钥是否配置，不含 `api_key` 明文）
- `get_llm_config() -> dict`（只报告密钥是否配置）
- `get_neo4j_config() -> dict`（不返回用户名和密码）

`neo4j` 与 `retrieval.definition_channel` 线上默认项（[config.yaml](../config.yaml)）：

| 键 | 当前默认 | 含义 |
| --- | --- | --- |
| `neo4j.dataset_id` | `curated_v3` | 图谱数据集命名空间；可用 `.env` 的 `NEO4J_DATASET_ID` 覆盖回退至 `curated_v2` / `curated_v1` |
| `neo4j.curated_dir` | `data/graph/curated/v3` | Curated 图谱目录；可用 `NEO4J_CURATED_DIR` 覆盖 |
| `retrieval.definition_channel.enabled` | `true` | 在 `hybrid` / `hybrid_kg` 中启用定义与术语专用通道（绕开 rerank 并保留原文原子块与页码） |
| `retrieval.definition_channel.use_kg_defined_as` | `true` | `hybrid_kg` 下，图谱就绪且 `supports_defined_as(dataset_id)` 为真时优先用定义边回指原文块 |
| `embedding.provider` | `local` | 向量后端：`local`（本地 BGE-M3）、`api`（云端 OpenAI 兼容 `/embeddings`）或 `hash`（仅测试）；云端配置由 `.env` 的 `EMBEDDING_*` 覆盖 |
| `embedding.fallback_to_local` | `false` | 仅同向量空间模型（如 `BAAI/bge-m3`）允许开启瞬时故障回退本地 BGE-M3，异构模型直接拒绝 |
| `embedding.cache_enabled` | `true` | 在线查询向量持久化缓存（`storage/cache/embedding_queries.json`）；批量建库不写入 |
| `retrieval.rerank.fallback_to_local` | `false` | `RERANK_FALLBACK_TO_LOCAL` 可开启瞬时失败回退 |
| `retrieval.rerank.local_fast_candidate_k` | `null` | `RERANK_LOCAL_FAST_CANDIDATE_K` 可设正整数，只限制本地 CPU 重排的文本候选数 |

`retrieval.parent_context`（S19 新增，**不在** `chunking` 下，避免动切块指纹）：

| 键 | 默认 | 含义 |
| --- | --- | --- |
| `enabled` | `true` | 关闭时 `Matched.parent` 恒为 `None`，提示词与旧版逐字一致 |
| `dedup_by_parent` | `true` | 同一父块被多子块命中时只渲染一份上下文 |
| `max_contexts` | `6` | 上下文份数上限；超出只丢上下文，**不丢子块**（丢子块等于静默降 `top_k`） |
| `parent_max_chars` | `1800` | 父块上下文硬上限，超出按句界截断并留标记 |

## 语料 `src/corpus/`

- `load_paper(file_path) -> Paper`
- `load_corpus(directory) -> list[Paper]`
- `paper_from_extraction(payload, review_status, source_file) -> Paper`
- `validate_paper(paper) -> ValidationResult`
- `validate_corpus(papers) -> CorpusReport`
- `extract_metadata(paper) -> dict`

正式语料元数据视图位于 `data/metadata/papers/`（20 篇，全部 `PASS_WITH_REVIEW`）。
`load_corpus(directory)` 接受显式目录；不可放行状态会抛出 `CorpusNotReadyError`。

## 分块 `src/chunking/`

- `parse_document(paper, text=None) -> list[dict]`
- `split_text(blocks, config) -> list[Chunk]`
- `build_chunks(papers, settings=None, require_pass=False) -> list[Chunk]`

## Embedding `src/embedding/`

- `BaseEmbedding.encode(texts) -> list[list[float]]`
- `BGEM3Embedding.load_model()` / `encode()`：本地 BGE-M3 适配器；未配置本地路径、目录不存在或未安装 FlagEmbedding 时失败，不下载模型
- `ApiEmbedding`（`src/embedding/api_model.py`）：云端 OpenAI 兼容 `/embeddings` 适配器，支持分批编码、L2 归一化、维度一致性校验与有限指数退避重试；绝不在日志或异常中回显密钥或原始响应体
- `EmbeddingQueryCache` / `CachingEmbedding`（`src/embedding/query_cache.py`）：在线查询向量持久化缓存（按完整文本与模型/端点摘要哈希，批量建库关闭）
- `FallbackEmbedding`：仅同空间模型（如 `BAAI/bge-m3`）允许在云端瞬时失败时延迟加载本地 BGE-M3 接管，并发隔离记录降级原因
- `build_embedder(config, *, project_root=None, use_query_cache=True) -> BaseEmbedding`：`local` 必须配置 `embedding.model_path`，`api` 必须配置 `EMBEDDING_API_KEY`/`EMBEDDING_BASE_URL`/`EMBEDDING_MODEL_NAME`，`hash` 仅测试显式使用
- `DeterministicHashEmbedding`：测试替身，不是语义模型
- `BaseVectorStore.add_documents` / `search` / `delete_by_paper_id`
- 当前具体类是 `InMemoryVectorStore`。`config.yaml` 里的 `vector_store.provider` 仍为空
- `InMemoryVectorStore(path, *, manifest=None, format=None)` 将代码中的 `vector_index.json` 视为逻辑入口。默认优先加载同目录完整的 v3 双文件，缺少配对文件时可读旧 JSON。完整快照损坏会报错。`format="json"` 可显式读取旧索引。
- `vector_index.meta.json` 保存 `version=3`、`manifest`、块元数据和向量文件摘要。`vector_index.vectors.npz` 保存 `float32` 的 `vectors[N,D]` 与 `norms[N]`。加载时检查摘要、维度、块 ID 和模长。旧 JSON 和普通内存模式保留双精度余弦计算。
- `embedding_manifest_identity(embedding_config)` 与 `build_index_manifest(embedding_config, chunks, texts)`：对落盘 `manifest` 实行白名单收敛（`local`/`hash` 保持既有 6 字段兼容；`api` 仅保留 `provider`/`model_name`/`endpoint_digest`，绝不写入 `api_key` 或运行参数）。云端索引按 `storage/vector_db/indexes/<version>/api_<model>_<digest8>/` 隔离，不覆盖本地快照，且运行时缺失索引直接报错，禁止启动时静默在线全量重编码。`scripts/build_vector_index.py --convert-from <原索引.json>` 在同目录生成二进制副本，无需重算嵌入，原文件保留。

## 检索 `src/retrieval/`

- `render_index_text(chunk) -> str`：章节路径 + 子块正文（表类加题注），不包含论文标题；BM25、向量脚本和 reranker 共用同一渲染
- `filter_indexable(chunks) -> list[Chunk]`：只保留 `metadata["indexable"]` 为真的块
- `vector_search(query, top_k, searcher=None, paper_id=None) -> list[RetrievalResult]`
- `bm25_search(query, top_k, searcher=None, paper_id=None) -> list[RetrievalResult]`
- `rerank_results(query, results, reranker, *, local_fast_candidate_k=None)` 只重排有 `chunk_id` 的子块。CPU 快档取 RRF 顺序中的前 K 个文本候选，图谱槽位和剩余文本顺序不变，仅打分项写入 `metadata["rerank_score"]`。
- `FallbackReranker(primary, fallback_factory)` 在云端重试耗尽后处理瞬时网络错误、超时、HTTP 408、429 和 5xx。首次回退才加载本地 BGE。认证失败、非法响应和配置错误继续报错。主备缓存分文件保存，键包含 `backend`、`precision` 和模型信息。
- 发生回退时 `RuntimeStatus.degraded=True`，原因写入 `failure_reason`、`QAPipeline.last_rerank_degradation` 和 `last_answer_trace["rerank_degradation"]`。下一次请求重新尝试主后端。
- `BgeReranker`：本地 `bge-reranker-v2-m3` 适配器。当前 `config.yaml` 中 `retrieval.rerank.enabled` 为 `true`；路径缺失且开关打开时失败
- `match_entities(query, matcher=None) -> list[Entity]`
- `graph_search(entities, query, client=None, top_k=5, max_hops=2) -> list[RetrievalResult]`
- `expand_to_parents(matches, parents, config=None) -> list[Matched]`（FIX-4）
- `collect_contexts(matches) -> list[(context_index, parent, hits)]`
- `parent_index(parents) -> dict[str, Chunk]`

未注入索引时，向量和 BM25 会失败，而不是返回空列表假装检索过。
向量/BM25 命中结果必须把子块的 `parent_id` 带进 `metadata`，否则父块挂不上。

## 图谱 `src/knowledge_graph/`

### 命名空间与关系能力

`curated_import.py` 导出三个函数。`curated_version_number(dataset_id)` 按完整的 `curated_v<N>` 名称解析正整数，允许 `_staging` 等隔离后缀。空值或不合法名称返回 `None`。查询与写入仍使用完整命名空间，后缀只在判定版本时忽略。

| 命名空间 | `is_projected_dataset` | `supports_defined_as` | 路由 |
| --- | --- | --- | --- |
| `curated_v1` | 否 | 否 | 原有 Paper 引用子图 |
| `curated_v2` | 是 | 否 | 投影关系模板 |
| `curated_v3`、`curated_v4_staging`、`curated_v10` 等 | 是 | 是 | 投影关系模板和定义边 |

`load_curated_bundle` 要求投影数据集的清单版本与命名空间版本一致，例如 `curated_v4_staging` 必须搭配 `dataset_version="v4"`。v4 及以后沿用 v3 关系白名单、原文锚点、端点类型和文件哈希校验。识别版本不会自动生成数据、导入图谱或切换默认库。

### 默认 S0 路由

- `relation_entities` 依据 `PROPOSES` 反查唯一提出方法的论文。显式范围、多个主场或跨篇聚合问法不触发自动收敛。跨篇 `search_v2` 先取最多 `limit * 3` 条候选，再按论文轮转截断。
- `CITES_INBOUND` 按被引目标的实例或全局归属查询，兼容 Paper 仅保存 `group_id` 的投影。返回的真实边仍是引用论文指向被引论文的 `CITES`，同一论文可能贡献多条边。
- `AUTHORED_BY` 支持按论文查作者、按作者查论文。两类查询均使用参数化只读模板并参与关系槽位保护。显式 `S`、`S3` 保持单篇严格出向引用策略。

### 客户端与构建

- `Neo4jClient.connect` / `close` / `execute_query` / `merge_entity` / `merge_relation`
- `normalize_entity(entity) -> Entity`
- `validate_relation(relation) -> ValidationResult`
- `build_graph(entities, relations, client) -> GraphBuildReport`

动态值走参数。标签和关系类型走白名单。`DETACH DELETE`、`DROP`、`LOAD CSV` 会被拒绝。`uri` 为空或 `mock:` 开头时使用内存实现，不连接 Neo4j。

## 融合 `src/fusion/`

- `rrf_fusion(result_lists, k=60) -> list[RetrievalResult]`
- `deduplicate_results(results) -> list[RetrievalResult]`

融合后的 `metadata["retrieval_paths"]` 保留每一路的来源、名次和原始分数。

## 生成 `src/generation/`

- `BaseLLM.generate(messages, **kwargs) -> str`
- `MockLLM`：只复述提示词中的证据
- `OpenAICompatibleLLM`：缺密钥、地址或模型名时直接拒绝
- `build_prompt(question, evidence, *, parent_max_chars=1800) -> list[dict]`；`evidence` 收 `Matched` 或 `RetrievalResult`（后者自动包成 `Matched(child=...)`）。默认提示词版本 `qa-answer-v9-pdf-pages`，结构化图提示词为 `qa-answer-v10-structured-graph-pdf-pages`。CONTEXT 只放所引子块的章节路径，不放父块/邻块正文
- `parse_answer(response, question, mode) -> AnswerResult`
- `validate_citations(answer, evidence) -> ValidationResult`，落地后的答案在 `details["answer"]`；除引用 id 必须命中检索证据外，答案中的数字/百分数/指标名必须逐字出现在**所引子块**的 `content` 中，否则删除整句，删空后降级为 `insufficient_evidence`

## 问答 `src/pipeline/qa_pipeline.py`

- `answer_question(question, mode="hybrid", top_k=5, paper_id=None) -> AnswerResult`
- `QAPipeline.answer_question(...)`；构造参数 `parents: Mapping[str, Chunk] | None`（不传则 `parent=None`）。可选 `strategy`（`A`/`B`/`S`/`S3`）和 `prompt_style`（`legacy`/`structured_graph`）
- `QAPipeline.retrieve(...) -> list[Matched]`（`child` 是子块命中，`parent` 是附随上下文）
- `build_shared_backbone(settings, *, reranker=None) -> SharedRuntimeBackbone` 创建冻结容器，复用嵌入模型、向量库、BM25、定义索引、父子块映射、实体匹配器和重排器。Streamlit 按配置签名和活动切块版本缓存骨干。
- `build_session_pipeline(backbone, *, llm=None, cache=None) -> QAPipeline` 创建会话独立的图连接、生成通道、向量检索计时器与 `last_*` 追溯状态。`close()` 关闭该会话的图连接。
- `build_runtime(settings=None, llm=None, *, thinking=None, cache=None, reranker=None)` 依次调用两个工厂，兼容原有入口。本地向量索引清单不匹配时在内存重建。
- `QAPipeline.answer_question` 和 `_answer` 支持可选 `on_retrieved: Callable[[list[Matched], dict], None] | None`。回调在检索完成后、构造提示词和读取生成缓存前收到证据副本及分项耗时（秒）。页面先展示前五条证据，校验通过后显示定稿。侧栏 `top_k` 范围 1–12，默认 5。最近 10 轮历史仅用于展示。

`paper_id` 传入时，向量、BM25 和融合结果都限制在该论文内；全库问答不传。
`retrieval.rerank.enabled=true` 时，向量和 BM25 各取 `max(top_k, candidate_k)` 条进入融合重排，再切回 `top_k`。本地后端需要可用的本地模型路径。

`mode`：`vector`、`hybrid`、`hybrid_kg`。配置默认 `hybrid_kg`。`S`/`S3` 只在单篇、明确出向引用问题时补图。默认入口走正式复核语料；在线模型名以运行时配置为准。

## 评价 `src/evaluation/`

- `recall_at_k` / `precision_at_k` / `mrr`
- `score_answer(answer, gold) -> dict`

只对调用方传入的列表计算，不读取正式评测集。

## 脚本

| 脚本 | 默认行为 |
| --- | --- |
| `scripts/ingest_reviewed_corpus.py` | 默认核对 P001–P020 的交付及指纹，支持 `--papers` 和隔离输出 `--data` |
| `scripts/check_corpus.py` | 按元数据目录检查准入状态 |
| `scripts/build_chunks.py` | 切块 -> `data/chunks/{ver}/{chunks,parents}.jsonl` + `build_report.json`，并写 `ACTIVE` |
| `scripts/build_vector_index.py` | 读 `ACTIVE` 产物，用 `build_embedder`（`local` 为 BGE-M3）与 `render_index_text` 建向量索引，写入 `storage/vector_db/indexes/<version>/`。`--format npz` 为默认值，`--format json` 可生成旧格式 |
| `scripts/import_curated_graph.py` | `--version vN` 指定清单版本，`--dataset-id` 可指定同版本隔离命名空间。`--validate-only` 只检查本地文件，`--verify-only` 只读核对实库 |
| `scripts/probe_optimization.py` | 固定执行 S22 五类检索探针（不调用在线 LLM）；可显式 `--provider hash` 作离线冒烟 |
| `scripts/build_knowledge_graph.py` | 建立 19 个 Paper 节点（内存图） |
| `scripts/run_evaluation.py` | 打印确定性样例的指标 |

环境变量 `ALLOW_FORMAL_CORPUS` 默认放行；设 `0` 可显式拒绝正式语料处理。

## 切块产物与证据定位（v3 契约，S13.5 定稿）

### 产物布局

```
data/chunks/ACTIVE                  当前生效版本号（如 v3）
data/chunks/v3/chunks.jsonl         子块 + 引用条目，一行一条
data/chunks/v3/parents.jsonl        父块
data/chunks/v3/build_report.json    counts / lengths / checks / tables / chunking_config / corpus_fingerprint
data/chunks/v1_legacy/chunks.json   v1 旧快照，只作对照，任何脚本都不得读取
```

`src/chunking/store.py` 是唯一读取口：`active_version()` / `load_artifacts()` / `check_artifacts()`。
`build_report.chunking_config` 与 `corpus_fingerprint` 是「这批块还能不能用」的判据：
参数或正文任一变化，索引脚本直接 `exit=3`，不再静默重算。运行时 `build_runtime()` 同理，
产物不可用时才回落到现场重算。

### 标识符

| 字段 | 格式 | 用途 |
| --- | --- | --- |
| `chunk_id` | `{paper_id}:c{seq:04d}` / `:p` / `:r` | 顺序敏感，**不得**作跨版本对齐键 |
| `content_hash` | `sha1(content)` | 内容指纹 |
| `chunk_uid` | `sha1(paper_id\|zone\|section_instance_id\|block_id\|row_range\|normalize_for_match(content))[:16]` | 跨版本追踪同一段文字（G15：缺任一段都会碰撞） |

实测：v3 共 6423 块，`chunk_uid` **6423/6423 唯一**（修正前 84 条撞车）。

### 证据定位 `src/extraction/locator.py`

```python
locate_quote(quote, blocks, children, max_join=3) -> Location
```

| 字段 | 说明 |
| --- | --- |
| `mode` | `block` / `join` / `table_cell` / `none` |
| `block_ids` | 命中的结构块，跨块时多于一个 |
| `chunk_ids` | 覆盖该证据的**全部**子块（可多个），可直接落 `Evidence.chunk_ids` |
| `parent_id` | 上下文单元，落 `Evidence.parent_id` |
| `anchor` | `{"start","end","unit":"block_char_normalized","block_id"}`，块内定位，不跨块 |
| `table_cell` | `{"table_index","row","col","rowspan","colspan","token_coverage"}` |
| `near_miss` | 仅 `mode=="none"`：`{"block_id","matched_prefix_chars","ratio","source_excerpt"}` |

**口径**（S14 的 R1a/R1b 必须按此实现）：

1. 正文证据：`normalize_for_match` 后在**块**（不是子块）里做子串判定；命中后再映射到子块，
   跨子块边界不算错误（块比子块大）。
2. 表格证据：**禁止**要求子串命中，走 `table_cell`；同表行内 token 覆盖率 ≥0.6，且引用含数字时该行必须命中数字。
3. `near_miss.ratio ≥ 0.95` 视为「截断后补标点」，`0.6–0.95` 视为「改写」，`None` 视为「原文不存在」，
   三者 reject_reason 必须分开写。
4. `evidence` 字段名映射：`data/extraction` 用 `quote`，图谱用 `evidence_text`，由映射层转换（M3 通道 A 负责）。
5. `page`：extraction 的印刷页码只允许写 `page_inferred`（confidence=`exact`），`Evidence.page` 一律 `null`。

### 实测基线（961 条白名单内证据）

| 结果 | 条数 | 说明 |
| --- | --- | --- |
| `block` | 922 | 单块命中，含跨子块边界 |
| `table_cell` | 17 | 表格证据，按单元格坐标定位 |
| 未命中：`title` | 17 | 书目字段，正文本就没有 → 校验器应豁免或只校验元数据 |
| 未命中：截断 | 2 | P005 `125/126`、P019 `103/105`，尾部补句号 |
| 未命中：改写 | 1 | P007 `142/166`（尾部改写） |
| 未命中：不存在 | 2 | P007 `innovations`/`results_summary` 为概括性表述 |

定位率 **97.7%（939/961）**；扣掉 17 条书目 title 后为 **99.5%**。

## 校验器接口（S14 定稿）

### 入口

```python
from src.extraction.validators import validate_doc, build_context, ValidationContext

report = validate_doc(doc, ctx=None, profile=None)   # doc 不被修改
report.patched_doc                                   # 修正后的副本（剔除/回填/置 Other 都在这里）
report.errors / report.warnings / report.failed_rules() / report.summary()
```

`ctx=None` 时按 `doc["paper_id"]` 自动装配（当前 20 篇语料 + v3 子块，进程内缓存）。
`profile` 缺省按产物内的 A/B/C 通道标记推断；无标记即 `manual`。

### `ValidationReport.stats`

| 键 | 含义 |
| --- | --- |
| `evidence` | `{block, join, table_cell, title, none}` 定位分布，`none` 必须为 0 |
| `entities` / `relations` | `"79→79"` 形式，箭头后是校验后保留数 |
| `profile` | 本次使用的档位 |

### 规则与失败级别

| 规则 | 失败级别 | `issue_type` |
| --- | --- | --- |
| R1 证据不可定位（含 `table_cell_missing`） | error，移除证据 | `evidence_insufficient` |
| R2 端点类型矩阵不符 | error，拒关系 | `schema_issue` |
| R3 ID 不合规 | error，拒该项 | `schema_issue` |
| R4 `PROPOSES` >1 | warning，保留并审查 | `proposes_or_uses` |
| R5 枚举非法 | warning，置 `Other`/`null` + `auto_fixed` | `schema_issue` |
| R6 统计不一致 | **info**，自动重算 | 不建 review |
| R7 `CITES` 单边证据 | warning | `citation_matching` |
| R8 端点不存在 | error，拒关系 | `schema_issue` |
| R9 证据为空 | error，拒该项 | `evidence_insufficient` |
| R10 分类缺失 | warning，置 `Other` + `auto_fixed` | `schema_issue` |
| R11 证据字段非白名单 | warning，移除证据 | `evidence_insufficient` |
| R12 证据未覆盖端点 | `auto`=error 拒边 / `manual`=warning 保留 | `uncertain_relation` |
| R13 重复边（同起点/类型/终点） | warning，全部保留待人工合并 | `duplicate_edge` |

> **R12 分档的理由**：FIX-2 的 `coupled_applied_to` 是**建边约束**（找到同句证据才建边），
> 不是对人工产物的验收约束。按字面套用会让 P001 基线 15/15 全灭（`Paper` 端在正文里不存在，
> Task 名也不在证据句里），与早期「0 error」判据互斥。

### 名称匹配

`mentions()` / `mentioned_independently()`：
- 含大写字母或归一化后 <4 字符 → 词边界（`EM` 不得命中 `system`）
- 纯小写长名 → 精确子串
- 端点共现要求**区间独立**：Task 名被 Method 名包住时不算「任务也出现」

### `review_items` 自动生成

每条非 info 结论都写成 `review_items`，字段：
`item_id` / `issue_type` / `description` / `related_entity_ids` / `related_relation_ids` /
`review_suggestion` / `metadata{rule, code, target_id, level, auto_fixed, details}`。
以 `(rule, code, target_id)` 去重，重复运行不堆积；**不伪造** `evidence`。

实测：P001 人工产物 `review_items` 6→11（5 条 `uncertain_relation`），`extraction_summary`
由 R6 自动重算（`review_item_count` 6→11，记 info）。

### 证据修复与根因诊断（S14 收尾）

```python
from src.extraction.validators import repair_truncated
repair_truncated(quote, blocks, children, max_trim=3) -> (fixed_text, Location) | None
```

只在被剥掉的字符**全是标点/空白**时修复；返回的 `fixed_text` 保证是原文连续子串。
R1 用它处理 `near_miss.ratio ≥ 0.95` 的证据：修成功 → warning `truncated_repaired`（`auto_fixed`）；
修不了 → error `truncated_quote` 并移除。

R12 的 `Issue.details` 新增根因字段：

| 字段 | 取值 | 含义 |
| --- | --- | --- |
| `root_cause` | `evidence_choice` / `naming_mismatch` / `cross_sentence` / `unknown` | 未覆盖的原因 |
| `suggested_evidence` | `{evidence_text, block_id, section}` | `evidence_choice` 时给出可直接替换的原文句 |
| `needs_section` | `true` | 该句只覆盖一端，需连小节标题作为上下文 |
| `absent_names` | `[str]` | `naming_mismatch` 时列出全文从未独立出现的端点名 |

诊断候选排除表格、题注、作者栏、题名页，且要求句子本身至少覆盖一个端点。

### 校验顺序（含两处端点复查）

```
R3 → R8 → R2 → R11 → R1 → R9 → R8（复查：R9 拒实体后关系会悬空）
→ R7 → R12 → R5 → R8（复查：R5 拒非法 entity_type 后关系会悬空）
→ R13 → R10 → R4 → 生成 review_items → R6
```

> **R13 放在 R5/R8 复查之后**：非法 `entity_type` 被置 `Other` 或实体被删后，
> 关系端点可能已经变化，先查重会按过时端点报重复。基线 P001 的
> `R013`/`R014`（同为 `Paper --USES--> BM25`）是该规则唯一命中项，已知瑕疵、
> 未修；A 种子通道按 `(关系类型, 目标实体)` 去重产出 9 条 `USES`，不会再产生这条 warning。

---

## 方法角色通道与产出契约（S15.5 定稿）

### 名称映射表 `src/extraction/alias.py`

A 通道的输入是 `paper.method.proposed[*]` / `used_not_proposed[*]` 的 `name`，
它们与图谱实体的 `canonical_name` 之间**没有可靠的机械归一**：

| 输入 `name` | 图谱实体 | 差异类型 |
| --- | --- | --- |
| `DPR（Dense Passage Retriever）双编码器` | `Dense Passage Retrieval` | 中文括注 |
| `内积相似度 sim(q,p) = E_Q(q)^T E_P(p)` | 无 | 不是独立方法 |
| `in-batch negatives + 1 个 BM25 硬负例的训练目标` | `In-batch Negatives` + `BM25 Hard Negatives` | 一词拆二 |
| `FAISS 离线索引 + 在线 top-k 检索流程` / `FAISS（HNSW 索引）` | `FAISS` | 两条并一 |

所以映射写成**人工可审的 JSON 表**（`data/graph/aliases/{paper_id}.json`），
A 通道只查表、不做相似度匹配；查不到的进 `review_items`，既不猜也不新建实体。

`alias` 表的五种 `resolution`：`exact` 同名、`alias` 别名归一、`split` 一词拆多、
`merged` 多条来源并一、`unmapped` 无对应实体。

**自检 `AliasTable.check(graph_doc, extraction_doc)` 返回问题清单，空才算可用**，检查项：

1. `target` 实体必须真实存在于参考图谱（防打字错指向悬空 id）
2. 输入里每个 `proposed[i]` / `used_not_proposed[i]` 都必须被表覆盖（防静默漏项）
3. 表的 `raw_name` 必须与输入逐字一致（防输入改了表没跟上）
4. 表里不得留输入中已删除的字段
5. `PROPOSES` 与 `USES` 目标不得交叠（FIX-1 互斥）
6. 所有边目标必须是 `Method` 类型
7. `expected.proposes/uses/unmapped` 必须与计算值一致

### P001 实测

| 项 | 值 |
| --- | --- |
| 输入方法条目 | 5 proposed + 8 used = 13 |
| 去重后 `PROPOSES` | **1**（`P001_M001`，源 `<paper_id>_PAPER`） |
| 去重后 `USES` | **9**（`M002,M003,M004,M005,M006,M007,M008,M009,M010`） |
| `unmapped` | **1**（`内积相似度`，进 `review_items`） |
| 自检问题数 | **0** |

基线图谱的 9 条 `USES` 与 A 通道的 9 条**集合不等**：基线重复 `M005`（BM25）、
缺 `M008`（BM25+DPR Linear Fusion）；A 通道无重复、含 `M008`。这是 A 通道优于
基线的两处，也是 S18 shadow 对照时必须按**集合**而非条数比较的原因。

### 产出契约

A 通道产出**与语料库产物同形的 dict**（`schema_version / paper_id / entities /
relations / review_items / extraction_summary`），不产出 `src.schemas.relation.Relation`
对象——二者字段名不同（`source_id` vs `source_entity_id`）、证据形态不同
（`str` vs `list[dict]`），混用会让 R1–R13 读不到字段。详见 `relation.py` 类注释。

`Evidence` 字段落法：
- `evidence_text` ← 输入的 `evidence.quote`（映射在此层完成）
- `page` **一律 `None`**：输入的 `page` 是期刊连续页码（如 `6771`），与 PDF 物理页
  （`pdf_page_index`）不是一回事，无法从语料确认，按规范十二.4 不得写入
- `section` ← 输入的 `evidence.section`
- `source_field` ← `paper.method.proposed[0]` 这类字段路径，供 R11 白名单判定

---

## CITES 通道契约（S17 定稿）

### 输入

| 项 | 说明 |
| --- | --- |
| `reference_entry` 块 | 由 parser 在 `REFERENCES` 区按空行切出；v3 共 1810 条，`chunk_id` 前缀 `:r` |
| 正文块 | `paragraph` / `table_caption` / `figure_caption` 且 `metadata.zone != references` |

参考文献条目**不得**参与正文扫描，否则条目里的年份会被当成引用标记。

### 身份键

`(首作者姓 casefold, 年份, 年份后缀)`。姓氏提取三条分支，顺序不可换：

1. 年份前有逗号 → 首个逗号前末词（≥3 作者）
2. 无逗号但有 ` and ` → `and` 前末词（两作者）
3. 都没有 → 年份前末词（单作者）

标题：年份后按 `[.?!]` 切分，跳过纯大写缩写片段，还原 LaTeX 上下标。

### 扫描与匹配

```text
scan_citations(text)          栈式括号平衡，取最外层括号对
  → 括号内按 ";" 拆多引用
  → 每个 part 展开「年份列表」与「后缀列表」
  → 括号内只有年份时，回看括号前取作者（narrative 形式）
  → 查 index[(surname, year, suffix)]
      唯一命中  → 建 CITES（双证据）
      无命中    → review_items / citation_matching
```

### 双证据（R7 依赖）

| 位置 | `section` | `source_location` | `evidence_text` |
| --- | --- | --- | --- |
| 正文引用 | 所在块 section | `正文引用标记` | 去掉 `e.g.,` 引导语后的引用片段；narrative 形式为 `Author (YYYY)` |
| 参考条目 | **`References`**（R7 靠这个字符串判段） | `参考文献第N条` | 条目全文 |

`page` 一律 `None`。

### 覆盖率分档

写入 `CitesResult.coverage`，四类分开计数，不合并成一条 `coverage_issue`：

| 键 | 含义 |
| --- | --- |
| `matched` | 已建边 |
| `unparseable` | 条目解析不出年份/姓氏（不建实体） |
| `ambiguous` | 同姓同年有多个候选且正文未带后缀（不建边） |
| `not_cited` | 有条目但正文无引用标记（不建边，仍建实体） |
| `not_processed` | 正文引用在参考文献找不到对应条目 |

`CITED` 编号按 References 原始顺序，与是否被引用无关。

### P001 实测

48 条条目 → 48 条 CITES，与基线按标题内容比对 **IoU = 1.00**。

---

## A 通道两模式契约（S16.5 定稿）

### 入口

```python
build_for_paper(paper_id, extraction_doc, *, policy=None, mode="auto") -> SeedResult
```

| `mode` | 行为 | 用途 |
| --- | --- | --- |
| `auto`（缺省） | 有 `data/graph/aliases/{pid}.json` 就用，没有就自建 | 批量默认 |
| `aligned` | **必须**有表，缺表抛 `FileNotFoundError` | 回归、S16 复验；防「表丢了静默降级」 |
| `self_named` | 强制自建，忽略已有表 | 两模式对照、表待重建 |

`SeedResult.mode` 回传实际模式；产物 `generation.alias_mode` 同值，事后能分辨来源。

### 分辨率（`AliasEntry.resolution`）

| 值 | 含义 | 建边 |
| --- | --- | --- |
| `exact` | 与图谱实体同名 | ✓ |
| `alias` | 别名归一 | ✓ |
| `split` | 一词拆多个实体 | ✓（多条） |
| `merged` | 多条输入并一个实体 | ✓ |
| `self` | 无参考图谱，按输入名自建 | ✓ |
| `unmapped` | 无对应实体 | ✗（review） |
| `role_conflict` | 同名但本条要产另一种关系（FIX-1 互斥） | ✗（review） |

`unmapped` 与 `role_conflict` 都计入 `stats.unmapped`，但 review 的 `issue_type` 与描述分开：
前者 `schema_issue`、后者 `proposes_or_uses`。合并计数、分开解释。

### 自建模式的标识符

| 项 | 规则 |
| --- | --- |
| 实体 id | `{paper_id}_M{seq:03d}`，`seq` 按 proposed→used 的首次出现顺序，从 1 开始 |
| 同名判定 | `normalize_for_match(raw).casefold().strip(" .,;:：；、()（）")` |
| `canonical_name` | 输入的 `name` 原样（仅空白/兼容字符归一，去首尾标点），**不截断** |
| `aliases` | 空（不自造别名） |
| `method_category` | **不填**，交校验器 R10 置 `Other` 并留 `auto_fixed` 痕迹 |

自建表 `mode=self_named`，`target_graph=None`。`AliasTable.check(graph_doc=...)` 里
「目标必须存在于参考图谱」只对 `mode=aligned` 生效——自建的 target 是新造 id。

### 留痕

自建模式对每个实体**不单独发 review**（19 篇会产出上百条同质项，淹没 R11/R12 真问题），
只发一条汇总：

```
issue_type = schema_issue
metadata.kind = self_named_entities
metadata.names = {entity_id: canonical_name, ...}   # 完整映射
metadata.names_with_cjk = N                          # 含中文描述的数量
metadata.table_notes = [...]                         # 超长名等建表提示
```

### 产物命名

`data/graph/_seed/{paper_id}_A_{mode}.json`。带模式后缀是必须的：否则
`--paper P001 --mode self_named` 会覆盖已经验收过的 `aligned` 产物。

`data/graph/_seed/seed_report.json` 按 `paper_id:mode` **合并**，单篇运行不清空全量报告。

---

## 父块上下文契约（S19 定稿，FIX-4）

### 返回结构

```python
class Matched(BaseModel):
    child: RetrievalResult      # 命中的子块：分数、证据、裸引用都来自它
    parent: Chunk | None        # 上下文单元：只读语境，不给引用资格
    context_index: int | None   # 渲染编号 C1/C2…，同一父块共享
```

`score` / `channel` / `result_id` / `chunk_id` / `content` 都是**只读代理**，指向 `child`。
不设可写副本，避免「父块换掉 child.content」或「两份分数对不上」这类静默漂移。

### 三条硬约束

| 约束 | 落点 |
| --- | --- |
| 不覆盖 `child.content` | `expand_to_parents` 只读 `child`；`test_search_parent.py` 锁死 |
| 同父块只带 1 份上下文 | `dedup_by_parent` + `collect_contexts` 去重渲染 |
| `citations` 仍指 `child.chunk_id` | `validate_citations` 内部只取 `child`（`_children()`） |

### 提示词两段渲染（D-3）

```
EVIDENCE_COUNT: 5
...
[vector:P001:c0087] paper=P001 source=vector section=实验 page=None context=C1
<child.content>

CONTEXT_COUNT: 3
CONTEXT（不可引用区域）：父块只用于理解 EVIDENCE 所在的章节背景、消歧和上下文衔接，它本身不是证据，也没有 evidence id。
CONTEXT 中出现、但 EVIDENCE 没有支持的内容，不得当作确定事实输出；也不得为 CONTEXT 生成任何引用编号。
CONTEXT C1 | parent=P001:p0031 paper=P001 section=实验 hits=2
<parent.content>
```

没有父块时（`enabled=false`、图谱关系结果、父块缺失）**整段不输出**，
不留 `CONTEXT_COUNT: 0` 也不留空标题——空标题会被模型当成一段证据。

### 索引侧（S19 前已具备，此处固化）

| 项 | 实测 |
| --- | --- |
| 进索引块 | 4412 / 6423（跳过 2011：引用条目 1810 + 公式 103 + 过短残渣段 98；v3 无 heading 块） |
| 索引内 `reference_entry` / `heading` / `formula` | **0** |
| 索引文本 | `标题 > 章节路径`（表格类加题注）+ 原文；`Chunk.content` 保持原文 |
| 父块覆盖 | 4412 个可检索子块 `parent_id` 全部可解析（0 缺失） |

---

## LLM 通道与缓存（S21 定稿）

### 通道 `src/generation/llm_channel.py`

```python
LLMChannel(client, *, model_name, temperature, max_tokens,
           max_retries=2, base_delay=1.0, max_delay=8.0, sleep=time.sleep)
LLMChannel.complete(messages) -> LLMCallResult
```

`LLMCallResult{status, text, detail, model_name, latency_ms, attempts, retryable}`，
`ok` / `cacheable` 均为只读属性。通道**不**检索、不融合、不做引用校验。

| 状态 | 触发 | 重试 | 可缓存 |
| --- | --- | --- | --- |
| `ok` | 有非空正文 | — | ✓ |
| `not_configured` | 缺 Key / base_url / model | ✗ | ✗ |
| `auth_failed` | HTTP 401 / 403 | ✗ | ✗ |
| `rate_limited` | HTTP 429 | ✓ | ✗ |
| `timeout` | 套接字超时 / HTTP 408 | ✓ | ✗ |
| `network_error` | DNS / 连接 / SSR 中断 | ✓ | ✗ |
| `server_error` | HTTP 5xx | ✓ | ✗ |
| `response_invalid` | 响应非 JSON / 缺 choices/content，或 4xx 其它 | ✗ | ✗ |
| `empty_response` | 正文为空或全空白 | ✗ | ✗ |
| `unknown_error` | 未分类异常（含第三方库异常） | ✗ | ✗ |

客户端（`OpenAICompatibleLLM`）按状态码抛分类异常（`LLMAuthError` 等，见
`src/exceptions.py`），异常消息只带分类与状态码，不回显请求头、响应体或密钥。
通道对 `detail` 再做一次 `scrub()`（`sk-*`、`Bearer *`、`api_key=*` 一律抹成 `***`），
Pipeline 的兜底异常同样过这一层。

### 缓存 `src/generation/llm_cache.py`

```python
cache_key(*, model_name, endpoint, temperature, max_tokens, prompt_version, messages) -> str
LLMResponseCache(path=None, *, enabled=True, max_entries=500).get / put / clear
```

| 项 | 规则 |
| --- | --- |
| 键 | `sha256({schema, model, endpoint_digest, temperature, max_tokens, prompt_version, prompt_sha256})[:32]` |
| 覆盖的输入 | `messages` 全文哈希 → 问题、证据子块、父块上下文、父块开关全部隐式进键 |
| 不落盘 | Key、Authorization 头、完整请求体、异常栈；`endpoint` 只以摘要进键 |
| 只写什么 | 成功且有正文，且能被 `is_json_payload()` 解析（纯文本兜底不固化） |
| 命中后 | 仍执行 `parse_answer` + `validate_citations`；缓存省的是模型调用，不是证据检查 |
| 损坏文件 | 按空缓存处理并留 warning，不抛错 |
| 容量 | 超过 `max_entries` 按 `created_at` 淘汰最旧 |

配置：`cache.llm_responses_enabled` / `llm_responses_path` / `llm_responses_max_entries`；
退避参数：`llm.max_retries` / `retry_base_delay` / `retry_max_delay`。

### 运行状态 `src/schemas/runtime.py`

`AnswerResult.runtime`（新增可选字段，旧序列化产物仍可解析）：

| 字段 | 含义 |
| --- | --- |
| `requested_mode` | 用户选中的模式 |
| `channels` | 实际执行的检索通道（`graph` 被执行 ≠ 拿到图谱证据） |
| `graph_results` | 进入证据列表的图谱关系条数 |
| `kg_capability` | `KG_READY` / `KG_PARTIAL` / `KG_EMPTY` / `KG_UNAVAILABLE`，按**实际装载量**判定 |
| `llm_called` / `llm_status` / `llm_attempts` / `llm_latency_ms` | 是否真的发了请求及其结果 |
| `cache_hit` | 是否命中响应缓存（命中时 `llm_called=False`） |
| `degraded` / `failure_reason` | 模型失败、图谱不可用或云端重排转本地时记录降级状态和脱敏原因 |

### 提示词版本与硬约束

当前默认 `PROMPT_VERSION = "qa-answer-v9-pdf-pages"`，结构化图提示词为 `qa-answer-v10-structured-graph-pdf-pages`。缓存键含版本号，改渲染必须升版本。

硬约束仍然有效：

1. 回答中的每个数字、指标名和实验结论，必须能在**所引用的那条 EVIDENCE 原文**里逐字找到；
2. `evidence_ids` 里每个 id 必须真正支撑它对应的事实；
3. 只有 EVIDENCE 完全没有涉及该问题时才用 `insufficient_evidence`；有直接依据必须作答。

提示词层挡不住模型用参数记忆补数字。数字/指标落地由 `validate_citations` 检查；引用页码来自切块的 PDF 页集合。

### 生成参数与限流（S22 实测值）

| 配置 | 值 | 依据 |
| --- | --- | --- |
| `llm.max_tokens` | **8000** | 推理模型：2000 时 `finish_reason=length`、1994 token 全给 reasoning、正文 0 字符；4000 仍偶发截断；6000 正常（reasoning 1455） |
| `llm.max_retries` | **3** | 共 4 次尝试，仍为有限重试 |
| `llm.retry_base_delay` / `retry_max_delay` | **10.0 / 60.0** | 429 是服务端拥塞（`code 1305`，**无 `Retry-After`**），1s/2s/3s 退避必失败；实测按 10/20/40s 才偶有成功 |

空正文异常消息带 `finish_reason=…, reasoning_tokens=…`（`_empty_hint`），不含任何凭据；
`finish_reason=length` 即额度耗尽，不是模型拒答。
