# 融合 RAG 与知识图谱的科研文献智能问答系统

已接入 19 篇复核文献（P001–P019，全部 `PASS_WITH_REVIEW`）的问答原型。项目现状、评测口径与阶段 1–3 实施基线见 [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)。
在线生成器为 **GLM-4.7-Flash**（智谱开放平台 OpenAI 兼容接口）。

## 模型权重（仅本地）

模型权重保留在本机 `models/`，`.gitignore` 会排除权重目录，不应提交或上传到 Git。当前配置的模型标识为 **BAAI/bge-m3**（Embedding，`models/embedding/bge-m3`）和 **BAAI/bge-reranker-v2-m3**（重排器，`models/reranker/bge-reranker-v2-m3`）；权重版本需与对应模型仓库的 revision 对齐，建议在本地记录下载 commit SHA。仓库不固定或分发权重文件。

配置默认要求本地 BGE-M3 权重；缺失时会明确报错，不会退回哈希向量。哈希向量仅用于显式测试。可运行 `python scripts/check_readiness.py` 检查本机模型、语料、切块、索引、LLM key 和 Neo4j 配置状态（只读检查，不会连接 Neo4j）。

## 当前能做什么

- 读取配置，密钥只来自环境变量（`.env`），日志和对外配置视图会抹掉密钥。
- 用统一对象表示文献、文本块、实体、关系、检索结果和答案。
- 门禁以复核结论为准：`dataset=formal` 且 `review_status ∈ {PASS, PASS_WITH_REVIEW}` 的文献允许进入正式处理；`FAIL` / `unreviewed` 拒绝。
- 解析 Markdown 结构并分块。表格、图注、公式、参考文献与正文段落分开。
- 内存向量库、BM25、实体匹配和 Neo4j 内存客户端均可运行。
- 用 RRF 融合多路结果，并保留每一路来源。
- 调用 GLM-4.7-Flash 生成答案，再由程序按真实证据生成引用。伪造的文献编号和页码会被丢掉；证据不足时回答“无法确定”。
- `vector`、`hybrid`、`hybrid_kg` 三种模式都能在 19 篇正式语料上走完。

## 当前不能做什么

见 [docs/UNIMPLEMENTED.md](docs/UNIMPLEMENTED.md)。已知限制：

- 复核数据中没有实体/关系抽取产物，图谱目前只有 Paper 节点，没有 PROPOSES/USES/CITES 等关系。
- 默认检索需要本地 BGE-M3 权重；权重保存在 `models/` 且不提交 Git。哈希向量仅用于显式测试。
- 本地存在 19 篇 shadow 图谱产物，但含待复核 warning 且不入库；Neo4j 未连接，不作为生产图谱或效果结论。
- S29/S30 提供了小规模离线检索评测；`run_evaluation.py` 仍只是指标演示，详情见项目现状文档。

## 目录

```text
app.py                  Streamlit 页面，需另行安装 streamlit
config.yaml             不含密钥的参数（已配置 GLM-4.7-Flash）
.env                    本机填写 LLM_API_KEY（不提交版本库）
.env.example            环境变量模板
src/                    业务模块
data/raw/               19 篇清理后的论文正文（P00X_clean.md）
data/extraction/        19 篇 v1.1 结构化抽取 JSON
data/metadata/papers/   19 篇 Paper 元数据视图（load_corpus 读取）
data/metadata/reviews/  19 篇原始复核结论（归档，不参与加载）
data/chunks/            切块产物
storage/vector_db/      本地向量索引（由本地 BGE-M3 配置构建）
scripts/                数据处理与检查脚本
tests/                  自动化测试
docs/                   数据结构、接口、调用关系和接入说明
```

数据来源：`D:/毕设/Literature Question Answering System Integrating RAG and Knowledge Graph/data/literature`。
整合脚本 `scripts/ingest_reviewed_corpus.py` 可重复执行，只复制不修改来源文件。

## 本地检查

```bash
pip install -r requirements.txt
pytest                                  # 测试数量以本次运行结果为准
python scripts/check_corpus.py          # 19 篇全部 admissible
python scripts/ingest_reviewed_corpus.py
python scripts/build_chunks.py          # 生成 data/chunks/chunks.json
python scripts/build_vector_index.py    # 生成哈希向量索引
python scripts/build_knowledge_graph.py # 建立 19 个 Paper 节点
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

- [数据结构](docs/DATA_STRUCTURES.md)
- [函数接口](docs/INTERFACES.md)
- [调用关系](docs/CALL_GRAPH.md)
- [未实现清单](docs/UNIMPLEMENTED.md)
- [正式语料接入](docs/CORPUS_INGEST.md)
- [测试报告](docs/TEST_REPORT.md)
- [项目现状与阶段实施基线](docs/PROJECT_STATUS.md)
- [阶段 1–3 实测基线](docs/PHASE123_BASELINE_REPORT.md)
- [提交规范](docs/GIT_WORKFLOW.md)（`commit-msg` 钩子校验格式）

## 复核状态

与现有质量复核结论对齐：`unreviewed`、`FAIL`、`PASS_WITH_REVIEW`、`PASS`。

19 篇正式语料全部为 `PASS_WITH_REVIEW`（A 级 0 项，B 级项仍待人工处理）。
本系统按需求以该状态作为可进入正式流程的门禁依据；如需按原始质量规范收紧门禁，
可将 `src/schemas/paper.py` 中的 `FORMAL_REVIEW_STATUSES` 改回仅 `(ReviewStatus.PASS,)`。
