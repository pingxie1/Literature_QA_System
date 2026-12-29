# 融合 RAG 与知识图谱的科研文献智能问答系统

当前线上文本索引与活动切块已切换至 20 篇复核文献（P001–P020，活动切块 `v3_s30_pages_p020`，4,135 条 BGE-M3 向量索引），知识图谱默认接入 20 篇全关系投影 **`curated_v3`**（P001–P020，含 8 类关系与定义通道 `DEFINED_AS` 复用）。项目最新现状与评测口径见 [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)，文档目录见 [docs/README.md](docs/README.md)。
在线生成使用 OpenAI 兼容接口，默认模型为 `glm-5.3-flash`，推理强度为 `low`。环境变量 `LLM_MODEL_NAME`、`LLM_REASONING_EFFORT` 可覆盖默认设置，网页侧栏显示实际生效值；Embedding 与重排默认使用本地 BGE-M3 / `bge-reranker-v2-m3`，也支持通过 `.env` 切换云端 OpenAI 兼容 `/embeddings` 与 `/rerank` 接口（如硅基流动免费 `BAAI/bge-m3`）。K1 阶段历史验收、图谱升级、定义通道、云端重排、V2.1 与云端向量优化记录均已归档至 [优化历史](docs/OPTIMIZATION_HISTORY.md)。

## 模型权重与云端向量 / 重排

- **本地模式（默认）**：模型权重保留在本机 `models/`（`.gitignore` 排除，不提交 Git），对应 **BAAI/bge-m3**（`models/embedding/bge-m3`）和 **BAAI/bge-reranker-v2-m3**（`models/reranker/bge-reranker-v2-m3`）。`config.yaml` 默认要求本地 BGE-M3 权重；缺失时会明确报错，不会静默退回哈希向量（哈希向量仅用于显式测试）。
- **云端模式（可选，`.env` 覆盖）**：参考 [.env.example](.env.example) 配置 `EMBEDDING_PROVIDER=api`（以及 `EMBEDDING_BASE_URL`、`EMBEDDING_MODEL_NAME=BAAI/bge-m3`、`EMBEDDING_API_KEY`）与 `RERANK_PROVIDER=api`，可免加载本地权重、显著降低冷启动时间与常驻内存，并默认启用在线查询向量缓存（`storage/cache/embedding_queries.json`）与重排分数缓存（`storage/cache/rerank_scores.json`）。
  - 云端索引写入独立目录 `storage/vector_db/indexes/<version>/api_<model>_<digest8>/`（NPZ 双文件），**不会覆盖本地 BGE-M3 快照**，随时可将 `EMBEDDING_PROVIDER` 切回 `local` 复用原本地索引。
  - 首次启用或更换云端模型前需运行一次 `python -X utf8 scripts/build_vector_index.py` 离线建库；运行时缺失匹配索引会直接报错，禁止启动时静默在线全量重编码。
  - 索引 `manifest` 与本地缓存仅保存白名单向量空间摘要，绝不写入 API Key；`EMBEDDING_FALLBACK_TO_LOCAL=true` 仅允许同空间模型（如 `BAAI/bge-m3`）在云端瞬时故障时回退本地，异构模型直接拒绝。

可运行 `python -X utf8 scripts/check_readiness.py` 检查本机模型/云端配置、语料、切块、索引、LLM key 和 Neo4j 配置状态（只读检查，不会连接 Neo4j）。

## 当前能做什么

- 读取配置，密钥只来自环境变量（`.env`），日志和对外配置视图会抹掉密钥。
- 用统一对象表示文献、文本块、实体、关系、检索结果和答案。
- 门禁以复核结论为准：`dataset=formal` 且 `review_status ∈ {PASS, PASS_WITH_REVIEW}` 的文献允许进入正式处理；`FAIL` / `unreviewed` 拒绝。
- 解析 Markdown 结构并分块。表格、图注、公式、参考文献与正文段落分开。
- 通过清理模块交付的同名 `.pages.json` 定位全文 PDF 物理页，引用支持多页和印刷页。[语料接入与页码映射](docs/CORPUS_INGEST.md)
- 内存向量库、BM25、实体匹配和 Neo4j 内存客户端均可运行。
- 用 RRF 融合多路结果，并保留每一路来源。
- 默认启用[定义与术语通道](#定义与术语通道)（`retrieval.definition_channel.enabled=true`），优先检索方法、组件和评价指标的原文定义，保留 PDF 页码，并在 `hybrid_kg` 下复用 `curated_v3` 的 `DEFINED_AS` 关系。
- 知识图谱默认接入 `curated_v3`（20 篇、2,443 实体、2,456 关系、278 全局概念），支持 `CITES`、`AUTHORED_BY`、`PROPOSES`、`USES`、`USES_DATASET`、`EVALUATES_WITH`、`APPLIED_TO`、`DEFINED_AS` 八类关系检索与跨论文聚合；历史 `curated_v1` / `curated_v2` 隔离保留，可通过环境变量按需回退。
- 调用配置的生成模型生成答案，再由程序按真实证据生成引用。伪造的文献编号和页码会被丢掉；证据不足时回答“无法确定”。
- `vector`、`hybrid`、`hybrid_kg` 三种模式均可在当前正式语料上走完。

## 当前不能做什么

详见 [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)（第二部分：当前限制与尚未完成项）。已知限制：

- 正式问答范围为 P001–P020。上游已交付的 P021–P023 尚未纳入本项目活动切块和图谱。P021 已完成隔离回放。
- 在 24 题独立留出集上，三组检索均命中 21/21 道正例。纯文本与 V3 同模型配对问答均通过 21/24，分项有得有失。175 行抽检由用户授权代理逐条核对，尚缺独立专家标注。见[评测记录](docs/OPTIMIZATION_HISTORY.md)第 11–12 节。
- 默认本地模式需要 `models/` 下的 BGE-M3 与 `bge-reranker-v2-m3` 权重（不提交 Git）；若在 `.env` 切换云端向量/重排 API，则依赖对应外部接口可用性与提前离线建好的独立云端索引。哈希向量仅用于显式测试。
- 早期 `run_evaluation.py` 仍只是指标演示；正式评测需使用 `evaluate_retrieval_modes.py`、`evaluate_kg_retrieval.py`、`evaluate_kg_heldout.py`、`evaluate_definition_channel.py` 等专项脚本，详情见项目现状文档。

## 目录

```text
app.py                  Streamlit 页面，需另行安装 streamlit
config.yaml             不含密钥的参数（默认 glm-5.3-flash）
.env                    本机填写 LLM_API_KEY（不提交版本库）
.env.example            环境变量模板
src/                    业务模块
data/raw/               20 篇正文及同名页码映射（Pxxx_clean.md / .pages.json）
data/extraction/        20 篇 v1.1 结构化抽取 JSON
data/metadata/papers/   20 篇 Paper 元数据视图（load_corpus 读取）
data/review_metadata/   接入新版文献时保存复核元数据（可选）
data/chunks/            切块产物
data/definitions/       按切块版本保存的本地定义索引和校验清单
storage/vector_db/      向量索引（本地默认快照与云端按模型隔离的 NPZ 快照）
scripts/                数据处理与检查脚本
tests/                  自动化测试
docs/                   现状、接口、接入说明与优化历史；目录见 docs/README.md
```

数据来自同级的 `语料清理与复核系统/02_语料库/正式语料`。`scripts/ingest_reviewed_corpus.py` 默认核对 P001–P020，正式目录受写保护。增量演练见[语料接入](docs/CORPUS_INGEST.md)。

## 运行与使用（当前默认 `curated_v3`）

当前本机应从项目根目录运行。干净克隆还需准备正式语料、`v3_s30_pages_p020` 切块、匹配的向量索引、本地模型权重、定义索引以及 Curated v3 文件。先检查就绪状态，不要覆盖已有数据。

```powershell
$py = 'E:/anaconda/python.exe'
& $py scripts/check_readiness.py
& $py scripts/check_neo4j_connection.py
& $py -m streamlit run app.py
```

基础依赖见 `requirements.txt`。真实环境另需 `torch`、`FlagEmbedding`、`sentence-transformers`、`neo4j`、`streamlit`。参考 `.env.example` 在本机设置 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL_NAME` 和 Neo4j 连接字段，勿提交凭据。`config.yaml` 默认指向 `neo4j.dataset_id=curated_v3` 与 `neo4j.curated_dir=data/graph/curated/v3`，如需回退到 `curated_v1` 或 `curated_v2`，可在 `.env` 中覆盖 `NEO4J_DATASET_ID` 和 `NEO4J_CURATED_DIR`（详见 [Neo4j 接入说明](docs/NEO4J_SETUP.md)）。检查节点总数不能代替运行期对 `dataset_id`、计数和清单摘要的验证。

页面支持全库或单篇范围。选“默认”保留原模式选择（默认 `hybrid_kg`、S0、配额 0、legacy，并默认启用定义与术语通道）。A 使用混合文本，B 使用原始图谱，S 和 S3 只对明确出向引用且唯一匹配的单篇访问出边，S3 在可用时至少保留 3 个图槽。结构化图提示词可独立切换。按证据 ID 核对来源、目标及原文，缺失页码不推断。图服务断开时保留文本检索与本地定义索引，页面展示降级状态。

```python
from src.pipeline.qa_pipeline import build_runtime

qa = build_runtime()
try:
    result = qa.answer_question("RAG 使用什么检索器和生成器？", paper_id="P002",
                                mode="hybrid_kg", top_k=5)
    print(result.answer, result.citations, result.runtime)
finally:
    qa.close()
```

## 定义与术语通道

**默认启用（`config.yaml` 中 `retrieval.definition_channel.enabled: true`），适用于 `hybrid` 和 `hybrid_kg`。** 对“RAG 使用什么检索器和生成器？”这类问题，系统在常规重排后为不同组件分别补入原文证据。已在前列的原文块保留原编号，不重复占位。纯向量模式 `vector` 不受影响。

**切换切块版本或干净环境首次构建**时，若当前切块版本还没有定义索引，在项目根目录运行以下命令。脚本读取 `data/chunks/ACTIVE`，离线构建索引，不调用在线模型。

```powershell
python -X utf8 scripts/build_definitions.py
```

可在 [config.yaml](config.yaml) 的 `retrieval.definition_channel` 下调整参数（设为 `enabled: false` 可关闭）。切换切块版本后需使用对应的索引，索引缺失或校验失败时会报错。

| 选项 | 当前默认 | 作用 |
| --- | --- | --- |
| `enabled` | `true` | 启用定义与术语检索 |
| `definitions_dir` | `data/definitions` | 定义索引根目录，按切块版本分目录存放 |
| `max_slots` | `2` | 每次检索最多保留的定义位置数，可设为 0、1 或 2 |
| `min_score` | `1.0` | 定义候选的最低匹配分数 |
| `include_metrics` | `true` | 同时检索评价指标的定义与计算方式 |
| `use_kg_defined_as` | `true` | 在 `hybrid_kg` 下优先复用就绪的 `curated_v3` 图谱中的 `DEFINED_AS` 关系 |

**单次对照**可保留配置原值，通过 `retrieve(..., definition_channel=False)` 或 `definition_channel=True` 切换。例如选择论文 `P002`，可核对检索器和生成器的原文块 `P002:c0028`、`P002:c0032`，两者均在 PDF 第 3 页。

本地定义索引可独立使用；当前默认图谱配置已指向 `curated_v3`（`data/graph/curated/v3`），图谱不可用时自动回退本地定义索引。详见 [优化历史](docs/OPTIMIZATION_HISTORY.md) 第 10 节。

## 数据准备与历史诊断命令（按需选用）

构建和导入命令会写本地产物。已有 K1 环境无需重建。

```bash
pip install -r requirements.txt
pytest                                  # 测试数量以本次运行结果为准
python scripts/check_corpus.py          # 核对 20 篇正式语料
python scripts/ingest_reviewed_corpus.py --help  # 先了解隔离目录与论文清单参数
python scripts/build_chunks.py          # 生成 data/chunks/chunks.json
python scripts/build_vector_index.py    # 按当前 embedding 配置建立索引
python scripts/build_knowledge_graph.py # 早期 Paper 演示，不用于 Curated 接入
python scripts/run_evaluation.py        # 指标函数演示
python scripts/check_readiness.py       # 本地运行就绪情况（只读）
python scripts/evaluate_retrieval_modes.py --sets dev,heldout # 真实 BM25/vector/hybrid/rerank 离线对比
python scripts/validate_shadow_graphs.py # 19 篇 shadow 图谱自动校验
python scripts/import_shadow_graph_mock.py # 关系 schema 转换与内存导入演练（不连接 Neo4j）
```

## 问答入口

先在 `.env` 填入 `LLM_API_KEY`，然后：

```python
from src.pipeline.qa_pipeline import answer_question

result = answer_question("DPR 在 Natural Questions 上如何评测？", mode="hybrid_kg", top_k=5)
```

`result.notice` 会标明语料来源。未填 key 时在线调用会被拒绝并返回可展示的错误，不会编造答案。

安装 Streamlit 之后可以在工程根目录运行 `streamlit run app.py`。

## 文档

完整目录见 [docs/README.md](docs/README.md)。

- [项目现状、限制与评测口径](docs/PROJECT_STATUS.md)
- [优化历史与验收总记录](docs/OPTIMIZATION_HISTORY.md)
- [系统架构、数据结构与接口](docs/INTERFACES.md)
- [正式语料接入与页码映射](docs/CORPUS_INGEST.md)
- [Neo4j 安装与连接说明](docs/NEO4J_SETUP.md)
- [论文素材与答辩演示](docs/THESIS_INNOVATIONS.md)
- [提交规范](docs/GIT_WORKFLOW.md)（`commit-msg` 钩子校验格式）

## 复核状态

与现有质量复核结论对齐：`unreviewed`、`FAIL`、`PASS_WITH_REVIEW`、`PASS`。

- 当前活动版本 `v3_s30_pages_p020` 的 20 篇均为 `PASS_WITH_REVIEW`。19 篇版本 `v3_s30_pages` 保留用于历史复现和回退。
- 图谱方面，V2/V3 核验体系已完成 20 篇全量 6 类实体与 8 类关系构建（详见 [OPTIMIZATION_HISTORY.md](docs/OPTIMIZATION_HISTORY.md) 第 8、11 节）；早期 K1 的 552 条图谱复核记录仍归档于 [REVIEW_K1_REPORT.md](docs/REVIEW_K1_REPORT.md)。
- [Gold 确认表](eval/k1_gold_decisions.csv)中 31/48 题经双 Agent 对照原始 PDF 一致判定证据充分，按用户授权标为 `verified=true`。另有 16 题部分支持、1 题缺乏支持，均保留未确认。此处表示项目确认，未进行真人专家标注。详见 [PROJECT_STATUS.md](docs/PROJECT_STATUS.md)。

本系统按需求以该状态作为可进入正式流程的门禁依据；如需按原始质量规范收紧门禁，
可将 `src/schemas/paper.py` 中的 `FORMAL_REVIEW_STATUSES` 改回仅 `(ReviewStatus.PASS,)`。
