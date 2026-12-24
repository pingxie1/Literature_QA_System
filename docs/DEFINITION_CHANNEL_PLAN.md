# 定义/术语专用通道优化实施计划

> 状态：已实现，默认关闭。构建、实测数据与验收记录见 [定义通道验收报告](DEFINITION_CHANNEL_REPORT.md)。
> 目标：建立面向“方法名/组件/术语/指标 — 定义句”的结构化专用通道，使定义类与组件身份类问题优先命中精准定义条目、回指原文原子块（如 `P002:c0028`）并完整保留原文证据与 PDF 页码，绕开 Reranker 对短句的排序瓶颈，同时将 `Method` 定义关系（如 `DPR -[DEFINED_AS]-> Bi-Encoder`）沉淀入知识图谱复用调用。

---

## 0. 不变的工程约束

1. **原文与页码保真（FIX-4 / C9）**：定义摘要（如 `"DPR → 双编码器检索器"`）仅用于索引匹配与元数据追溯，绝不覆盖 `Chunk.content`。所有命中必须回填原文原子块（`chunk_id`、`content`、`pdf_pages`、`printed_pages`、`section`、`parent_id`），确保引用校验逐字比对与页码溯源不漂移。
2. **零外部 LLM API 离线构建**：定义条目抽取与图谱建边完全基于本地切块、既有抽取产物、图谱实体与规则/核验表完成，不依赖外部 LLM API；在线 LLM 仅在最终 M4 问答验收阶段调用。
3. **冻结资产零改动**：不修改 `data/graph/curated/v1`、`data/graph/curated/v2`、`data/graph/v2/_shadow`、`data/chunks/ACTIVE` 以及 `ChunkingConfig`（避免破坏切块指纹与既有向量索引 manifest）。
4. **默认关闭、灰度验证**：配置开关 `retrieval.definition_channel.enabled` 默认 `false`；图谱增量关系隔离在独立命名空间 `curated_v3`。待开发集 A/B 达标且留出集单次验收通过后再评估切换默认值。
5. **开发集 / 留出集严格隔离**：规则迭代、阈值选择和消融实验严格限定在 `eval/gold.json` 的 34 道开发题及新增定义探针集上；14 道留出题仅在参数冻结后执行一次最终对比。
6. **Windows 运行环境规范**：本机 PowerShell 5.1 不支持 `&&`，脚本统一用 `python -X utf8 ...` 执行；每个里程碑结束前必须通过全量 `pytest` 且不引入冻结文件哈希变动。

---

## 1. 现状诊断与核心设计决策

### 1.1 瓶颈复盘（基于当前仓库实测）

| 症结 | 当前代码位置与实测事实 |
| --- | --- |
| **短定义句被 Reranker 挤出 Top-5** | `P002:c0028`（102 字符，`section: 2.2 Retriever: DPR`，PDF 第 3 页，`parent_id: P002:p0010`）在 S30 通过 `substantive_short_min_chars=90` 重新入索引，但经 `bge-reranker-v2-m3` 重排后仍跌出 Top-5；`P002:c0055`（FEVER `label accuracy`）与开发集中多道指标定义题存在同类现象。 |
| **重排器对所有子块无差别重排** | `src/retrieval/reranker.py` 的 `rerank_results` 对所有 `item.chunk_id` 非空的候选统一重排覆写，短定义块缺乏受控保护通道。 |
| **图谱命中未回指原子块** | `src/retrieval/graph_search.py` 虽然在 `curated_v2` 下已携带 `evidence_json`（内含 `chunk_ids` / `pdf_pages`），但结果固定写死 `chunk_id=None`，无法直接回指 `P002:c0028` 原子块与父块上下文。 |
| **图谱尚缺 Method 定义关系** | `src/extraction/validators.py` 的 `RELATION_SIGNATURE` 仅含 7 类关系，尚无 `Method -> Method` 的定义/架构关系；`data/graph/v2/full/P002_graph.json` 中 `P002_M004 (DPR)` 现存证据指向 `P002:c0031`，未覆盖 `P002:c0028`。 |

### 1.2 已确定的三项架构决策

1. **条目覆盖范围（Method + Metric 分层覆盖）**：
   - 第一批结构化条目同时覆盖 **Method / 组件架构定义**（核心目标，如 `DPR → 双编码器检索器`、`BART-large → seq2seq 生成器`）与 **Metric 评价指标定义**（顺带覆盖开发集多道指标定义题与 `P002:c0055`）；
   - 通过 `role` 字段清晰区分，并提供配置开关 `retrieval.definition_channel.include_metrics` 支持独立消融对比。
2. **分阶段落地节奏（先本地通道闭环，再图谱复用）**：
   - **M1–M2** 先落地单一事实源产物、本地结构化定义索引与 Reranker 绕行插槽，在开发集快速验证检索增益与“非定义题零回退”；
   - **M3** 基于同一事实源扩展图谱 `DEFINED_AS` 关系、隔离导入 `curated_v3` 并打通图谱命中回指原子块；
   - **M4** 冻结参数后在留出集做单次盲测与小批量真实问答校验。
3. **`SourceType` 命名策略（独立通道枚举）**：
   - 在 `src/schemas/retrieval.py` 新增 `SourceType.DEFINITION = "definition"`，`result_id` 统一采用 `def:<chunk_id>`（例如 `def:P002:c0028`），实现全链路可观测；
   - 同步更新 `src/generation/citation_validator.py`（`_INLINE_ID` / `_ID_TOKEN` 兼容 `def:` / `definition:` 前缀）与 `src/evaluation/result_identity.py`（带 `chunk_id` 的定义命中归入文本原子块评测口径，无缝兼容 `gold_chunk_ids` 的 Recall@5 / nDCG@5 计算）。

---

## 2. 总体架构：单一事实源 + 双轨复用

```mermaid
flowchart LR
    subgraph Offline["离线构建（0 外部 LLM API）"]
        C["切块产物 data/chunks/&lt;ver&gt;/chunks.jsonl"] --> E["定义抽取器 src/extraction/definition_channel.py"]
        X["抽取产物 data/extraction/*.json"] --> E
        G2["图谱实体 data/graph/v2/full/*_graph.json"] --> E
        E --> L["locator.locate_quote 逐字定位与页码绑定"]
        L --> SSOT["单一事实源 data/definitions/&lt;ver&gt;/term_definitions.jsonl"]
        SSOT --> DIdx["本地结构化索引 DefinitionSearcher"]
        SSOT --> KG3["图谱增量构建 DEFINED_AS → Neo4j (curated_v3)"]
    end

    subgraph Online["在线检索（QAPipeline.retrieve）"]
        Q["用户问题"] --> VBM["Vector + BM25 → RRF → BGE Reranker"]
        Q --> Gate["严格定义意图门禁 classify_definition_intent"]
        Gate -- "命中定义/组件/指标意图" --> Dual{"模式与图谱状态"}
        Dual -- "hybrid_kg 且 KG READY(v3)" --> KGLookup["KG DEFINED_AS 查询 + 本地索引补全去重"]
        Dual -- "hybrid 或 KG 降级" --> LocalLookup["本地 DefinitionSearcher"]
        KGLookup --> Mat["原子块物化：按 chunk_id 还原 c0028 原文/页码/parent_id"]
        LocalLookup --> Mat
        VBM --> Slot["受控定义保底插槽 apply_definition_slots（重排后、截断前）"]
        Mat -- "绕开 Reranker" --> Slot
        Slot --> GQ["图谱出向引用配额 apply_graph_min_slots"]
        GQ --> PE["父块上下文扩展 expand_to_parents → Prompt → 引用校验"]
    end
```

---

## 3. 分阶段详细实施方案

### 阶段一（M1）：结构化定义条目 Schema、离线抽取与 R1 级定位

#### 1.1 数据契约：`src/schemas/definition.py`

新增 Pydantic 模型 `TermDefinitionEntry`：

```python
class DefinitionRole(str, Enum):
    RETRIEVER = "retriever"
    GENERATOR = "generator"
    ARCHITECTURE = "architecture"
    COMPONENT = "component"
    METHOD = "method"
    METRIC = "metric"

class TermDefinitionEntry(BaseModel):
    entry_id: str                 # def:<paper_id>:<sha1[:10]>，基于 (paper_id, chunk_uid, term_key, role)
    paper_id: str                 # 如 "P002"
    term: str                     # 如 "DPR"
    canonical_name: str           # 如 "Dense Passage Retrieval"
    aliases: list[str]            # 如 ["Dense Passage Retriever", "检索器", "retriever", "双编码器", "bi-encoder"]
    role: DefinitionRole          # 如 DefinitionRole.RETRIEVER
    definition_target: str        # 如 "Bi-Encoder" / "bi-encoder architecture"
    definition_summary: str       # 如 "DPR → 双编码器检索器"（仅用于匹配/展示，不覆写原子块正文）
    evidence_text: str            # 原文逐字定义句
    chunk_id: str                 # 原子块 ID，如 "P002:c0028"
    chunk_uid: str                # 跨切块版本稳定指纹
    block_id: str                 # 如 "P002:B0024"
    parent_id: str | None         # 如 "P002:p0010"
    section: str | None           # 如 "2.2 Retriever: DPR"
    section_path: list[str]
    page: int | None              # 如 3
    pdf_pages: list[int]          # 如 [3]
    printed_pages: list[int]
    page_methods: list[str]
    entity_id: str | None = None  # 关联图谱实体，如 "P002_M004"
    global_id: str | None = None  # 关联全局概念，如 "G_METHOD_densepassageretrieval"
    origin: str                   # "corpus_pattern" | "extraction_seed" | "reviewed"
    confidence: str               # "high" | "medium"
    verified_by: str = "none"     # "none" | "Agent" | "human"
```

#### 1.2 离线抽取与融合：`src/extraction/definition_channel.py` + `scripts/build_definitions.py`

- **输入**：指定切块版本（默认读取 `data/chunks/ACTIVE`，支持 `--chunks-version v3_s30_pages_p020`）、`data/extraction/P0xx_*.json`、`data/graph/v2/full/P0xx_graph.json`。
- **候选抽取双来源**：
  1. **正文定义句型挖掘**（仅限 `zone == "body"`，排除 `reference_entry`、`formula`、`heading` 与附录模板）：
     - **组件/角色定义句型**：匹配 `The <role> component ... is based on <X>`、`<X> follows a <Y> architecture`、`We use <X>, a <Y>`，结合小节标题线索（如 `2.2 Retriever: DPR` 关联该节首段短句 `P002:c0028`，`2.3 Generator: BART` 关联 `P002:c0032`）。
     - **方法/术语定义句型**：`<X> (Full Name)`、`we refer to ... as <X>`、`<X> is a/an <Y>`、`defined/denoted as`。
     - **指标定义句型**：复用 `src/generation/citation_validator.py` 的 `_METRIC_DEFINITION_CUE`（`defined/calculated/computed/measured as`、`denotes`、`stands for`、`report <metric>`）。
  2. **既有抽取与图谱实体挂接**：
     - 读取 `data/extraction/*.json` 的 `method.proposed` / `used_not_proposed` / `metrics`，提取已有的中英文名称与角色语义；
     - 匹配 `data/graph/v2/full/*_graph.json` 实体表，回填 `canonical_name`、`aliases`、`entity_id`、`global_id`。
- **R1 级逐字定位门禁**：
  - 每条候选必须经 `src/extraction/locator.py` 的 `locate_quote`（及 `repair_truncated`）定位到原文块与最小覆盖原子块集合；
  - 无法逐字定位或缺少 `chunk_id` / `pdf_pages` 的条目直接拒收并写入构建报告；
  - 同一 `(paper_id, chunk_uid, normalized_term, role)` 自动去重，高置信/人工核验条目优先。
- **版本化落盘与核验工作表**：
  - 产物目录：`data/definitions/<chunk_version>/`
    - `term_definitions.jsonl`（按 `paper_id, chunk_id, entry_id` 确定性排序）
    - `manifest.json`（含 `schema_version`、`chunk_version`、`corpus_fingerprint`、`entry_count`、`by_role`、`sha256`）
    - `build_report.json`（抽取统计与拒收明细）
  - 可选导出 `storage/logs/definition_review.csv` 与回写参数 `--apply-review`，沿用 V3 复核工作流以提升高价值条目的 `verified_by`。

---

### 阶段二（M2）：定义/术语专用索引与 Reranker 绕行通道

#### 2.1 高精度定义意图门禁：`src/retrieval/definition_intent.py`

参照 `src/retrieval/entity_strategy.py` 中 `classify_citation_intent` 的严格路由范式，采用 **负例熔断 > 正例分类 > none** 的顺序判定，防止 S27 历史上出现过的误触发挤占金标问题：

```python
@dataclass(frozen=True)
class DefinitionIntentResult:
    intent: Literal["component_identity", "term_definition", "metric_definition", "none"]
    roles: tuple[str, ...]      # 如 ("retriever",) 或 ("retriever", "generator")
    terms: tuple[str, ...]      # 如 ("DPR",) 或 ("Exact Match",)
    reason: str
```

- **负例熔断（直接返回 `none`）**：
  - 命中引用意图（`classify_citation_intent(query) != "none"`）；
  - 命中数值结果/对比/提升幅度问法（`高出多少`、`相差多少`、`比例是多少`、`达到多少`、`提升了多少`、`准确率是多少`）；
  - 泛泛询问数据集列表且不含定义/计算方式关键词。
- **正例分类与槽位抽取**：
  - `component_identity`：包含组件角色词（`检索器` / `生成器` / `编码器` / `重排器` / `retriever` / `generator` / `encoder`）且含身份/选型问法（`是什么`、`使用什么`、`采用什么`、`用哪个`、`基于什么`、`what retriever/generator`）→ 抽取全部对应角色槽位（例如“RAG 使用什么检索器和生成器？”抽得 `roles=("retriever", "generator")`）。
  - `term_definition`：包含定义/架构问法（`是什么`、`是什么架构`、`什么意思`、`指的是什么`、`什么是`、`what is`、`architecture of`）且含具体术语/缩写/方法名 → 抽取目标 `terms`。
  - `metric_definition`（受 `include_metrics` 控制）：复用 `citation_validator._metric_definition_terms` 或同源规则识别指标定义/计算方式问法 → 抽取目标指标词。

#### 2.2 轻量级定义检索器与原子块物化：`src/retrieval/definition_search.py`

- `DefinitionSearcher(entries, chunks_by_id, *, include_metrics=True)`：
  - **作用域过滤**：显式传入 `paper_id` 时严格限定该论文；全局检索（`paper_id=None`）时，仅在问句明确包含论文编号、论文题名或高辨识度专有术语时召回，避免泛词跨篇误触发。
  - **确定性多信号打分**（纯内存、毫秒级、零额外模型权重）：
    1. 术语/规范名/别名精确匹配（词边界感知，沿用 `entity_matcher._name_in_text`）；
    2. 角色槽位精确匹配（内置领域中英角色映射：`检索器 ↔ retriever / retrieval component`、`生成器 ↔ generator`、`双编码器 ↔ bi-encoder`、`编码器 ↔ encoder`）；
    3. `section_path` / `definition_summary` / `evidence_text` 轻量词项匹配分；
    4. 置信度与复核状态加权（`verified_by != none`、`confidence == high` 优先）。
  - **多槽位均衡召回**：若 `intent.roles` 包含多个角色（如 `("retriever", "generator")`），按角色分组各取最高分条目，避免某一角色包揽全部配额。
  - **原子块物化**：按 `entry.chunk_id` 从 `chunks_by_id` 取出实时 `Chunk` 对象（如 `P002:c0028`），构造 `RetrievalResult`：
    - `result_id = f"def:{chunk.chunk_id}"`
    - `source_type = SourceType.DEFINITION`
    - `chunk_id = chunk.chunk_id`
    - `content = chunk.content`（原文一字不改）
    - `evidence = chunk.content`
    - `metadata` 完整写入 `page`、`pdf_pages`、`printed_pages`、`page_methods`、`section`、`section_path`、`parent_id`、`block_type`，并附带 `retrieval_path="definition"`、`definition_entry_id`、`matched_term`、`matched_role`、`definition_summary`、`bypass_rerank=True`。

#### 2.3 Reranker 绕行与受控插槽：`src/retrieval/definition_quota.py`

直接复用 `src/retrieval/graph_quota.py` 的验证范式：

- **执行位置**：位于 `QAPipeline.retrieve` 中 `rerank_results(...)` **之后**、`apply_graph_min_slots(...)` 与 `top_k` 截断**之前**。常规 `vector + bm25` 仍正常走 RRF 与 BGE 重排；定义通道命中**不进入 `rerank_results`**，从而彻底绕开 Reranker 对短句的排序压制。
- **合入与保护规则**：
  1. **槽位上限**：`target_slots = min(max_slots, top_k, len(valid_def_hits))`，默认 `max_slots = 2`（单角色/单术语问默认仅需 1 槽，双角色问如“检索器和生成器”最多 2 槽）。
  2. **按 `chunk_id` 去重**：若某定义命中的 `chunk_id`（如 `P002:c0028`）已在重排后的前 `top_k` 中，不重复占位，仅合并其 `metadata["retrieval_paths"]` 并标记为已满足槽位。
  3. **尾部受控替换**：若 `P002:c0028` 被重排压至 `top_k` 之外或未进入文本初筛，则插入至前 `top_k`（优先置于高位或紧随 Top-1 之后，保证在 `top_k` 内可见），仅替换当前 `top_k` 尾部未受保护的常规文本条目；不覆盖已保护的图谱引用配额。
  4. **全链路审计记录**：返回 `DefinitionQuotaDecision`（`enabled`、`reason`、`intent`、`matched_roles`、`matched_terms`、`before_ids`、`after_ids`、`injected_chunk_ids`、`kept_chunk_ids`、`replaced_ids`、`bypassed_rerank`），写入 `self.last_definition_decision`、`record_stages` 与 `last_answer_trace`。

#### 2.4 下游契约同步点

| 文件 | 变更内容 |
| --- | --- |
| `src/schemas/retrieval.py` | `SourceType` 新增 `DEFINITION = "definition"`。 |
| `src/generation/citation_validator.py` | `_INLINE_ID`、`_ID_TOKEN` 扩展兼容 `(?:vector|bm25|graph|def|definition):...`；确认 `citations` 生成逻辑直接读取原子块的 `chunk_id`、`page`、`pdf_pages`、`printed_pages`、`section`。 |
| `src/evaluation/result_identity.py` | `classify_result` 与 `recover_identity_from_historical_row` 识别 `def:` / `definition:` 前缀且带 `chunk_id` 的结果为 `TEXT` 原子块口径，保留 `retrieval_path="definition"` 供细粒度统计。 |
| `src/fusion/deduplicator.py` | 现有按 `chunk:{chunk_id}` 去重逻辑天然适用；保留合并 `retrieval_paths` 行为。 |

---

### 阶段三（M3）：知识图谱调用复用（`DEFINED_AS` 关系入图 + 图证据回指原子块）

#### 3.1 图谱 Schema 增量扩展（不修改 v1 / v2）

- `src/schemas/relation.py`：`RelationType` 新增 `DEFINED_AS = "DEFINED_AS"`。
- `src/extraction/validators.py`：
  - `RELATION_SIGNATURE` 新增 `"DEFINED_AS": ("Method", "Method")`（复用既有 6 类实体，不膨胀实体枚举，不破坏 R3/R5）；
  - `COUPLED_RELATIONS` 纳入 `"DEFINED_AS"`，要求源方法名与目标定义/架构名在证据句中独立共现（例如 `P002:c0028` 同时出现 `DPR` 与 `bi-encoder`，天然通过 R12）。
- `src/knowledge_graph/curated_import.py`：
  - `ALLOWED_RELATION_TYPES` 与 `ALLOWED_ENTITY_TYPES` 新增 `"v3"` 档位（支持 8 类关系与 6 类实体）；
  - 严格保留 `"v1"` 与 `"v2"` 的白名单与 `FROZEN_HASHES`，零影响旧快照校验。

#### 3.2 单一事实源驱动 `DEFINED_AS` 建边示例

以 `P002:c0028` 为例，从阶段一的 `term_definitions.jsonl` 自动产出图谱结构：

- **源节点（复用已有）**：`P002_M004`（`Method`，`canonical_name="Dense Passage Retrieval"`，`aliases=["DPR"]`，`method_category="Retrieval_Model"`，`global_id="G_METHOD_densepassageretrieval"`）
- **目标节点（架构 Method）**：`P002_M011`（`Method`，`canonical_name="Bi-Encoder"`，`aliases=["bi-encoder architecture", "双编码器", "双编码器检索器"]`，`method_category="System_Architecture"`，`global_id="G_METHOD_biencoder"`）
- **关系边**：`P002_M004 -[DEFINED_AS]-> P002_M011`
  - 属性：`role="retriever"`、`definition_summary="DPR → 双编码器检索器"`、`origin="definition_channel"`、`confidence="high"`
  - 证据：`evidence_text="The retrieval component $p _ {\eta}(z|x)$ is based on DPR [26]. DPR follows a bi-encoder architecture:"`、`chunk_ids=["P002:c0028"]`、`block_id="P002:B0024"`、`parent_id="P002:p0010"`、`section="2.2 Retriever: DPR"`、`pdf_pages=[3]`

同步支持把该机制接入 `scripts/extract_graph.py` 与 `scripts/build_curated_graph.py --version v3`，全量执行 R1–R15 校验达到 0 error / 0 warning。

#### 3.3 Neo4j 隔离投影与参数化 Cypher 模板

- **隔离命名空间**：在 `src/knowledge_graph/curated_v2.py`（或新建 `src/knowledge_graph/curated_v3.py`）中以 `dataset_id="curated_v3"` 写入本机 `litqa-local` Neo4j，不覆盖 `curated_v1` 与 `curated_v2`。
- **投影字段增强**：关系投影直接展开并持久化 `r.chunk_ids`（字符串列表，来自 `r.evidence[*].chunk_ids`）、`r.role`、`r.definition_summary`、`r.pdf_pages`。
- **固定参数化查询模板**（`src/retrieval/relation_search.py`）：
  - 在 `KINDS` 中新增 `"DEFINED_AS"`，编写参数化 Cypher 模板（零查询字符串拼接）：
    ```cypher
    CYPHER 25 MATCH (s:KGInstance {dataset_id: $ds})-[r:DEFINED_AS {dataset_id: $ds}]->(t:KGInstance {dataset_id: $ds})
    MATCH (s)-[:INSTANCE_OF {dataset_id: $ds}]->(gs:KGGlobal {dataset_id: $ds})
    WHERE ($pid IS NULL OR r.paper_id = $pid)
      AND (
        size($ids) = 0
        OR s.entity_id IN $ids
        OR t.entity_id IN $ids
        OR gs.global_id IN $groups
      )
      AND (size($roles) = 0 OR r.role IN $roles)
    RETURN s.canonical_name AS source_name, t.canonical_name AS target_name,
           s.entity_id AS source_id, t.entity_id AS target_id,
           r.paper_id AS paper_id, r.relation_id AS relation_id,
           type(r) AS relation_type, r.role AS role,
           r.definition_summary AS definition_summary,
           r.chunk_ids AS chunk_ids, r.evidence_text AS evidence_text,
           r.pdf_pages AS pdf_pages, r.page AS page, r.section AS section,
           r.evidence_json AS evidence_json
    ORDER BY paper_id, relation_id LIMIT $limit
    ```
  - 同步在 `Neo4jClient` 的 Mock 实现中支持 `DEFINED_AS` 模板，确保全部单元测试离线可跑。
- **路由扩展**（`src/retrieval/entity_strategy.py`）：
  - `relation_intent(query)` 在命中组件身份/定义问法时返回 `"DEFINED_AS"`（可与 `USES` 兼容协同）。

#### 3.4 图谱命中回指原子块与双轨协同

- 在 `src/retrieval/graph_search.py` 与 `src/pipeline/qa_pipeline.py` 中新增**图谱→原子块桥接**：
  - 当 `DEFINED_AS` 返回记录包含有效 `chunk_ids`（如 `["P002:c0028"]`）时，用运行时 `chunks_by_id` 将其物化为对应的原子块结果，保留原始 `chunk.content`、`pdf_pages`、`parent_id`，并在 `metadata` 中附带 `graph_relation_id`、`relation_type="DEFINED_AS"`、`source_name`、`target_name`、`definition_summary` 以及 `retrieval_paths` 中的 `graph` 来源。
- **双轨协同优先级**：
  - `hybrid_kg` 且图谱状态为 `KGCapability.READY`（`curated_v3`）：优先消费图谱 `DEFINED_AS` 命中，再由本地 `DefinitionSearcher` 补全图谱未建模的术语/指标定义，按 `chunk_id` 合并去重后统一进入阶段二的受控定义插槽。
  - `hybrid` 模式或 Neo4j 断连降级（`KG_UNAVAILABLE` / `KG_EMPTY`）：自动由本地 `DefinitionSearcher` 承接，保持定义通道可用性与指标稳定。

---

### 阶段四（M4）：配置装配、运行时接入与回归验收

#### 4.1 配置定义：`src/config/settings.py` & `config.yaml`

在 `RetrievalConfig` 下新增 `DefinitionChannelConfig`（严格放在 `retrieval:` 下，不动 `chunking:`）：

```yaml
retrieval:
  definition_channel:
    enabled: false
    definitions_dir: data/definitions
    max_slots: 2
    min_score: 1.0
    include_metrics: true
    use_kg_defined_as: true
```

#### 4.2 运行时装配：`src/pipeline/qa_pipeline.py`

- `build_runtime()`：
  - 按 `active_version()` 定位 `data/definitions/<version>/term_definitions.jsonl` 与 `manifest.json`；
  - 当 `definition_channel.enabled=True` 时严格校验 `manifest.json` 的 `chunk_version` 与文件哈希，缺失或不匹配直接抛 `DependencyError` / `CorpusNotReadyError`（绝不静默降级假装生效）；
  - 向 `QAPipeline` 注入 `definition_searcher` 与 `chunks_by_id`（供本地索引与图谱桥接共用）。
- `QAPipeline.retrieve(...)`：
  - 新增可选关键字覆盖参数 `definition_channel: bool | None = None`、`definition_max_slots: int | None = None`，便于单进程内直接执行 `off` vs `on` 受控 A/B 实验。

---

## 4. 里程碑、命令与验收标准

| 里程碑 | 核心产出 | 验收门槛 |
| --- | --- | --- |
| **M0：基线与探针冻结** | 编写开发集定义探针 `eval/definition_probe_v1.json`（仅取材 P001–P010，含 15–20 道正例与 ≥10 道数值/引用负例）；固化当前基线日志。 | 记录 `s24:Q1` 中 `P002:c0028` 基线排名与重排分数；确认未触碰 14 道留出题。 |
| **M1：结构化条目落盘** | `src/schemas/definition.py`、`src/extraction/definition_channel.py`、`scripts/build_definitions.py`、`tests/test_definition_extraction.py`。 | 20 篇语料 100% 条目通过 `locate_quote` 锚定有效 `chunk_id` 与 `pdf_pages`；`P002:c0028` 成功抽为 `DPR → 双编码器检索器`；连续两次重建 SHA-256 完全一致。 |
| **M2：专用通道与绕行** | `src/retrieval/definition_intent.py`、`src/retrieval/definition_search.py`、`src/retrieval/definition_quota.py`、Pipeline 与 `citation_validator` / `result_identity` 适配、新增单元测试与开发集 A/B 评测脚本。 | 全量 `pytest` 通过；真实 BGE-M3 + BGE-Reranker 开发集 34 题实测：**`s24:Q1` 中 `P002:c0028` 进入 Top-5**，开发集整体 Recall@5 / nDCG@5 **只升不降（非定义题零回退）**；负例探针误触发率 **= 0%**。 |
| **M3：图谱 `DEFINED_AS` 复用** | `RelationType.DEFINED_AS`、R2/R12 更新、`curated_v3` 构建与本机 Neo4j 导入、`relation_search.py` 模板与图→原子块桥接、`tests/test_definition_kg.py`。 | `extract_graph.py` 0 error / 0 warning；`curated_v1` 与 `curated_v2` 文件哈希零变化；Neo4j 回读核验冲突 0；`hybrid_kg` 下图谱命中可回指 `P002:c0028`，断库时平滑回退本地定义索引。 |
| **M4：留出集单次验收与问答核验** | 冻结全部参数后，在 14 道留出题执行单次 A/B 检索对比，并对 `s24:Q1` 及代表性定义题跑小批量真实 LLM 回答核验。 | 留出集 Recall@5 / nDCG@5 无退化；真实问答引用落点精确指向 `P002:c0028` 与 PDF 第 3 页，通过 `validate_citations` 且无过度引用或误拒。 |

### 预期复现与验证命令（实施时使用）

```powershell
# M1：离线构建与确定性校验
$env:PYTHONUTF8 = '1'
python -X utf8 scripts/build_definitions.py --chunks-version v3_s30_pages
python -X utf8 scripts/build_definitions.py --chunks-version v3_s30_pages_p020
python -X utf8 -m pytest -o addopts= -q tests/test_definition_extraction.py

# M2：单测与开发集检索 A/B（不触碰留出集）
python -X utf8 -m pytest -o addopts= -q --tb=short
python -X utf8 scripts/evaluate_definition_channel.py --split dev --top-k 5

# M3：图谱 v3 隔离构建、校验与导入核验
python -X utf8 scripts/extract_graph.py --version v3 --all --chunks-version v3_s30_pages_p020
# 首次才构建并导入，已有产物直接验证
python -X utf8 scripts/build_curated_graph.py --version v3
python -X utf8 scripts/build_curated_graph.py --version v3 --validate-only
python -X utf8 scripts/import_curated_graph.py --version v3 --execute
python -X utf8 scripts/import_curated_graph.py --version v3 --verify-only

# M4：冻结参数后的留出集单次对比，已完成时不要重跑
python -X utf8 scripts/evaluate_definition_channel.py --split heldout --top-k 5
```

---

## 5. 风险清单与对策

| 风险 | 影响 | 缓解对策 |
| --- | --- | --- |
| **意图门禁过宽导致误触发（S27 教训）** | 定义槽位挤掉常规题或数值题的真实金标。 | 负例熔断优先 + 槽位硬上限（≤2）+ 最低置信分门槛 + 负例探针集强制 0 误触发校验。 |
| **定义句抽取噪音（把泛提及当定义）** | 召回无关短句污染证据。 | 严限 `zone == "body"`、句型与章节标题/实体共现双重约束、支持 `definition_review.csv` 核验。 |
| **切块升级导致 `chunk_id` 漂移** | 旧定义条目指向错误子块。 | 每条条目持久化 `chunk_uid` 与 `manifest.json` 绑定 `chunk_version`，运行时强校验不匹配即拒启。 |
| **破坏既有图谱与测试回归** | 影响 K1 / V3 已验收结果。 | 默认关闭开关、图谱扩展隔离在 `curated_v3`、保留 v1/v2 白名单与冻结哈希、每里程碑全量 `pytest`。 |
