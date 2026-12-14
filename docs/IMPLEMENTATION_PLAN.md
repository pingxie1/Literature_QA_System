# 分步实施计划（EXECUTABLE PLAN）

> 依据：`docs/DESIGN_CHUNKING_ENTITY_EXTRACTION_FINAL.md`（下称 FINAL）。
> 本文件只回答三件事：**按什么顺序做、每步怎么验证、做砸了怎么退**。
> 运行环境：`E:/anaconda/python.exe`（pydantic 2.10.3 齐全；默认 python 无依赖且网络受限）。

---

## 0. 开工先冻结的 4 条执行口径

FINAL 有 3 处留下了两种实现都合规的余地，另有 1 条验收需改判。开工前一次性定死，避免中途返工。

| 编号 | 决定 | 理由 |
| --- | --- | --- |
| **D-1** | `build_chunks()` **只返回子块**；父块由独立 `build_parents(children, cfg)` 生成并由调用方写盘 | §7.1 原文「父块另由 pack_parents 或返回值属性提供」二义。不给 `list` 挂属性，避免调用方拿不到父块 |
| **D-2** | P001 直通 = `shutil.copy2` 原样复制，**不做任何重新序列化**；`extraction_version` 写入同目录 `P001_meta.json`，不改进原文件 | 验收第 7 条要求「逐字节一致」，任何 `json.dump` 都会改键序/缩进导致必然失败 |
| **D-3** | `prompt_builder` 在 `parent is None` 时**整段不输出**「上下文」区块，不留空标题 | 避免空段被模型当证据，也避免 token 浪费 |
| **D-4** | 验收第 7 条改判为：`P001_graph.json` 与基线**字节完全一致**（不做任何字段例外） | 配合 D-2，版本号外置后才可能真正做到 |

4 条同时写进 `src/chunking/builder.py` 模块 docstring 与 `docs/IMPLEMENTATION_PLAN.md`（本文件），后续审计以本文件为准。

---

## 1. 阶段总览

| 阶段 | 内容 | 步数 | 预计 | 可独立验证 |
| --- | --- | --- | --- | --- |
| **P-1** | 基线冻结 | 2 | 0.5d | pytest 31 项 + 5 脚本退出码 |
| **M0** | 契约与证据基础 | 5 | 1d | 79 条注记被拒 + P001 往返无损 |
| **M1** | Chunking v3 | 6 | 3d | 164/164 + 19/19 可重建 |
| **M2** | 校验器 R1–R12 | 2 | 1d | P001 人工产物 0 error |
| **M3** | 确定性通道 + Shadow | 3 | 2d | 19 篇骨架图谱 + 4 项对照指标 |
| **M4** | 检索衔接（父块必做） | 2 | 1.5d | `Matched.child` 未被覆盖 |
| **M5** | LLM 通道 | 3 | 2d | P002 分层抽样 30 条达标 |
| **M6** | 合并交付 + 图谱导入 | 3 | 1d | §9.3 全达标 + `ACTIVE` 可切 |

合计 **12 人日**（不含人工抽样与离线装包）。M4 只依赖 M1，可与 M2/M3 并行。

**首个 3 天闭环（强烈建议先只做这三步）**：S3 → S6 → S11 的单篇版（`--paper P001`）。
理由：`is_quotable`（S3）、表格网格（S6）、单篇可重建（S11 单篇）分别代表三条链的最高风险点，各用 1 天验证，比顺序推完 5 个模块再一起调试省至少 1 天。

---

## P-1 基线冻结

### S1 · 冻结当前状态

```bash
cd "D:/毕设/Literature_QA_System"
E:/anaconda/python.exe -m pytest -q 2>&1 | tail -3
for s in check_corpus build_chunks build_vector_index build_knowledge_graph run_evaluation; do
  E:/anaconda/python.exe scripts/$s.py >/dev/null 2>&1; echo "$s exit=$?"
done
```

**完成判据**：`31 passed`；5 个脚本 `exit=0`。
**产出**：把上述输出粘到 `docs/PRE_IMPL_BASELINE.md`（含 `7902` 块、`19` 篇 admissible、索引条数）。

**为什么必须先做**：M1 会改 `chunk_id` 与切块规则，没有基线就无法区分「新引入的错」和「本来就这样」。

### S2 · 建版本快照

```bash
cd "D:/毕设" && python -c "import shutil; shutil.make_archive('Literature_QA_System_pre_v3','zip','Literature_QA_System')"
```

**完成判据**：`Literature_QA_System_pre_v3.zip` 存在且 >1MB。
**回退方式**：任何阶段出现无法定位的回归，解压覆盖即可，不依赖 git。

---

## M0 契约与证据基础（1d）

### S3 · `is_quotable` 与证据白名单 ⭐ 最高收益

**改**：新建 `src/schemas/evidence.py`。
**核心逻辑**（FINAL §6.1、config `extraction.evidence`）：

1. `field` 命中 `denylist_fields`（`paper.venue`/`doi`/`year`/`arxiv_id`/`arxiv_version`）→ `is_quotable=False`
2. `field` 不在 `source_whitelist` → `False`
3. 命中校对注记模式（`文本中 ... 出现次数为 0`、`未检索到`、`全文未出现`、`无`）→ `False`
4. `len(normalize_for_match(q)) < 8` → `False`

**验证**：

```bash
E:/anaconda/python.exe -c "
import json,glob,os
from src.schemas.evidence import is_quotable
def walk(o,p=None,out=None):
    out=[] if out is None else out
    if isinstance(o,dict):
        if isinstance(o.get('evidence'),dict): out.append((p,o['evidence']))
        for k,v in o.items():
            if k!='evidence': walk(v,(p+'.'+k) if p else k,out)
    elif isinstance(o,list):
        for i,v in enumerate(o): walk(v,'%s[%d]'%(p,i),out)
    return out
rej=0; tot=0
for f in sorted(glob.glob('data/extraction/P0*.json')):
    for p,e in walk(json.load(open(f,encoding='utf-8'))['paper']):
        tot+=1
        if not is_quotable(e.get('quote',''), p.split('[')[0]): rej+=1
print('证据总数',tot,'被拒',rej)
"
```

**完成判据**：被拒数 **79–95**（实测 79 条书目注记 + 少量类型被拒；若 <79 说明白名单漏配，若 >150 说明误杀正文）。
**配单测**：`tests/test_evidence.py::test_bibliographic_field_rejected` / `test_uncitable_note_filtered`。

### S4 · 交换格式双向映射

**改**：新建 `src/schemas/graph_exchange.py`，实现 `to_internal()` / `from_internal()`（FINAL §4.3）。
**验证**：

```bash
E:/anaconda/python.exe -c "
import json
from src.schemas.graph_exchange import to_internal, from_internal
src='D:/毕设/语料库准备_V2/知识图谱/P001_graph.json'
d=json.load(open(src,encoding='utf-8'))
back=from_internal(to_internal(d))
print('entities',len(back['entities']),len(d['entities']))
print('relations',len(back['relations']),len(d['relations']))
print('review_items',len(back.get('review_items',[])),len(d.get('review_items',[])))
print('equal_keys', set(back)==set(d))
"
```

**完成判据**：三处计数全等（79 / 81 / 6），键集合相同。
**注意**：`relation.evidence` 内部是 `str`、基线是 `list`，映射时用 `evidence_detail` 承接列表、`evidence` 取首条，**不要**把列表塞进 `str` 字段。

### S5 · ID 登记表

**改**：新建 `src/extraction/ids.py`（`IdAllocator`），落盘 `data/graph/{ver}/_run_state/Pxxx_ids.json`（FINAL §4.2 格式）。
**验证**：同一篇连续分配两次 → 第二次 `created=0`；打乱通道顺序后既有 ID 不变。
**完成判据**：`tests/test_extraction_idempotent.py::test_id_registry_stable` 通过。

### S6 · 版本化目录

**改**：`src/paths.py` 加 `active_dir(kind)` / `set_active(kind, ver)`，`data/{chunks,graph,indexes}/ACTIVE` 存单行版本号。
**验证**：写 `v1`、`v3` 两个目录 → `set_active('chunks','v3')` → `active_dir('chunks')` 指 v3，v1 目录仍在。
**完成判据**：`tests/test_paths_version.py::test_active_dir_switch` 通过；**任何代码不得 `rmtree` 版本目录**（回滚只改 ACTIVE）。

### S7 · M0 收口

```bash
E:/anaconda/python.exe -m pytest tests/test_evidence.py tests/test_paths_version.py tests/test_extraction_idempotent.py -q
```

**完成判据**：全绿，且 S1 的 31 项无回归。

---

## M1 Chunking v3（3d）

### S8 · `table_parser` 纯函数（先做，不进管线）⭐

**改**：新建 `src/chunking/table_parser.py`：`convert_html_table(html) -> TableConversion`，含 `expand_grid`（FINAL §5.2）。
**两条路径**：lxml 优先（Anaconda 有 5.3.0），缺失时回落 `html.parser`，`used_parser` 字段记录实际走哪条。

**验证（必须先做这张最难的）**：

```bash
E:/anaconda/python.exe -m pytest tests/test_table_parser.py -q
```

**完成判据**：
- P001 表 2（附录 C 原串，11 列交错）→ 矩形网格，**第 4 行列数 = 首行列数**
- `colspan=6` 展开出的 6 格共享同一 `origin_col`
- `rowspan` 纵向填充值正确（不出现空串被误当缺值）
- 非闭合 HTML → `ok=False`，`content` 回落原文，**不抛异常**
- `test_lxml_and_stdlib_agree`：两条路径输出网格全等

**风险处置**：若 P001 表 2 三次改仍对不齐，**停止**并把该表单独列为 `known_partial`，在 `build_report.json` 标出——FINAL 允许降级，不允许静默丢失。不要为了过测去调整期望值。

### S9 · `parser` v3

**改**：`src/chunking/parser.py`，区域状态机（`BODY`/`REFERENCES`/`TABLE`/`APPENDIX`）+ `section_instance_id` + `Table N:` 题注（新增 `TABLE_CAPTION`）+ 参考文献逐条成块（新增 `REFERENCE_ENTRY`）+ 附录 `建议: yes/no` 向下继承。
**验证**：

```bash
E:/anaconda/python.exe -c "
from src.corpus.loader import load_corpus
from src.chunking.parser import parse_document
from src.paths import PAPERS_META_DIR
from collections import Counter
c=Counter(); cap=0; tbl=0
for p in load_corpus(PAPERS_META_DIR):
    for b in parse_document(p):
        c[b['block_type']]+=1
print(dict(c))
"
```

**完成判据**：`table` 块 = **164**；`table_caption` ≥ **152**；`reference_entry` ≈ **1817**；`heading` 不再单独成块（或明确标 `indexable=False`）。
**配单测**：`tests/test_chunking_v3.py::test_zone_by_markers` / `test_table_block_from_html` / `test_section_instance_id_distinguishes_same_path` / `test_appendix_suggestion_inherited`。

### S10 · 句子切分

**改**：`src/chunking/splitter.py` 加 `split_sentences()`（缩写表、小数、URL、LaTeX 保护、括号平衡扫描）。
**验证**：`"".join(split_sentences(t))` 归一化后 == `t`，逐篇 19 次全过。
**完成判据**：`test_sentence.py` 6 个用例全过，含 `(Ferrucci (2012); Moldovan et al. (2003), inter alia)` 不被切开。

### S11 · 父子打包 + `overlap_prefix_chars`

**改**：新建 `src/chunking/packer.py`：`pack_children()` / `pack_parents()`（按 D-1 拆分）。
**死规则**：`overlap_prefix_chars` 与 `content_hash` 必须在**同一个 `flush()`** 内写入。

**验证（单篇先行）**：

```bash
E:/anaconda/python.exe scripts/build_chunks.py --paper P001 --version v3
```

**完成判据（单篇）**：拼接子块并按 `overlap_prefix_chars` 去重后 == block 序列归一化文本；每个子块 `parent_id` 有效。

### S12 · 全量重切

```bash
E:/anaconda/python.exe scripts/build_chunks.py --version v3
```

**完成判据**（FINAL §5.11）：
- 子块 8000–8700，父块 1650–2100
- `table` 164/164，`table_caption` ≥152，`heading` 索引块 0
- 索引块 6000–6800（较 7902 降 14–24%）
- **19/19 篇**「去重叠可重建」通过
- 100% 子块有有效 `parent_id`
- `chunk.page` 非 null 数 = 0
- `build_report.json` 记录每条降级（含 `table_shape`、`used_parser`）

**失配处置**：若重建测试个别篇失败，按篇输出首个不一致的 block 序号与字符位置，定位到具体 `flush()`；允许最多 2 轮修复。

### S13 · M1 收口

```bash
E:/anaconda/python.exe -m pytest -q
E:/anaconda/python.exe scripts/build_vector_index.py --version v3
```

**完成判据**：全绿（含 `test_chunking.py` 中 2 条断言按「预期修订」改理由并注明）；索引脚本 `exit=0` 且 `reference` 类块为 0。

---

## M2 校验器（1d）

### S14 · R1–R12 实现

**改**：新建 `src/extraction/validators.py`，`validate_doc(doc, ctx) -> ValidationReport`。
**关键规则**：
- R1a 正文证据走 `normalize_for_match` 子串；R1b 表格证据走 `table_cell` 坐标（**不能**要求子串）
- R5/R10 修正一律落 `review_items` 并标 `auto_fixed`（FINAL FIX-10）
- R12：`APPLIED_TO` 要求**两端名称同句共现**在 quote 内
- R4：`METHOD_ROLE_TYPES` 与 `PROPOSES`/`USES` 一致性

### S15 · 口径对齐验证

```bash
E:/anaconda/python.exe -m pytest tests/test_validators.py -q
E:/anaconda/python.exe -c "
import json
from src.extraction.validators import validate_doc
d=json.load(open('data/graph/v1/P001_graph.json',encoding='utf-8')) if __import__('os').path.exists('data/graph/v1/P001_graph.json') else json.load(open('D:/毕设/语料库准备_V2/知识图谱/P001_graph.json',encoding='utf-8'))
r=validate_doc(d,None); print(r.summary())
"
```

**完成判据**：对 P001 人工产物 **0 error**。若出现 error，说明校验口径比人工基线更严，改校验器而不是改人工数据。

---

## M3 确定性通道 + Shadow（2d）

### S16 · A 种子通道

**改**：新建 `src/extraction/seed_channel.py`。
**三条硬规则**（FIX-1 / FIX-2 / FIX-3）：
1. `method.proposed[0]` → **PROPOSES**（`role=proposed_contribution`）；`proposed[1:]` + 全部 `used_not_proposed` → **USES**
2. **A 通道不产 `APPLIED_TO`**（`policy: off`）；`evidence_coupled` 下需两端同句共现，无证据则不建边
3. 证据来源经 `is_quotable` 过滤，被拒条目进 `review_items` 而非静默丢弃

**验证**：P001 → `PROPOSES` 恰好 1 条且源为 `P001_M001`；`USES` 9 条；`APPLIED_TO` recall ≥0.6（目标 3/5 起）。

### S17 · C CITES 通道

**改**：新建 `src/extraction/references_parser.py`（参考条目 → 首作者姓/年份/后缀/标题片段）
与 `src/extraction/cites_channel.py`（`scan_citations()` 括号平衡扫描 + 两级匹配）。

**目标不是语料内 19 篇**：FINAL §6.2 规定 CITES 指向 `P{paper_id}_CITEDnnn` 的**被引文献实体**，
建边条件为「正文有引用 + 参考文献有条目 + 身份可确认」三者同时满足。
基线 P001 的 48 条 CITES 正是这样来的（48 个外部 Paper 实体），
若按「只连语料内」实现，P001 只会有 1 条（Guu 2020），S18 的 IoU ≥0.8 判据必崩。

**验证**：`(A, 2019; B, 2020)` → 2 条；嵌套括号样例 → 2 条；同名同年无后缀 → 落 `citation_matching` 不建边；
解析不出年份/标题的参考条目 → 落 `citation_matching` 不建实体。

**完成判据**：`tests/test_cites.py` 全过；P001 产出 CITES 条数与基线 48 条的 IoU ≥0.80。

### S18 · Shadow 对照

**改**：`scripts/extract_graph.py`（新增）支持 `--paper P001 --shadow`，产物落 `data/graph/v2/_shadow/P001_auto.json`，**不覆盖**人工产物。

```bash
E:/anaconda/python.exe scripts/extract_graph.py --paper P001 --shadow --skip-llm
E:/anaconda/python.exe scripts/extract_graph.py --all --skip-llm
```

**完成判据**：19 篇全产出；`test_p001_shadow.py` 两条通过（`P001_graph.json` 字节不变 + `PROPOSES` 集合与基线一致）；对照报告含 CITES IoU（≥0.8）。

---

## M4 检索衔接（1.5d，可与 M2/M3 并行）

### S19 · 索引过滤 + 父块回填

**改**：`src/retrieval/index_text.py`（`filter_indexable` / `render_index_text`，S11 已落地，
原计划写的 `src/chunking/indexing.py` 与实现不符）接入 `scripts/build_vector_index.py` 与 `BM25Searcher`；
`src/retrieval/parent.py` 加 `expand_to_parents()`；`qa_pipeline._retrieve` 返回 `list[Matched]`；
`prompt_builder` 双段渲染（遵守 D-3）。检索出口必须带出子块 `parent_id`，否则父块挂不上。
**状态**：已完成（273 passed，见 `PRE_IMPL_BASELINE.md` S19 节；`tests/test_search_parent.py` 16 项）。

### S20 · 客户端语义不变

```bash
E:/anaconda/python.exe -m pytest tests/test_search_parent.py tests/test_pipeline.py -q
```

**状态**：已完成（23 passed；五条判据逐条有测试，见 `PRE_IMPL_BASELINE.md` S20 节）。
**注意**：`retrieval.parent_context` 放在 `retrieval` 下而不是 `chunking`，否则会改动切块产物指纹。

**完成判据**：
- `Matched.child.content` 未被父块替换
- 同父块多子块命中 → 只带 1 份上下文
- `AnswerResult.citations` 仍指向 `child.chunk_id`
- `enabled:false` 时行为与当前版本逐字段一致
- `top_k` 保持 5（**不降额**）

---

## M5 LLM 通道（2d，需 API key）

### S21 · `llm_channel` + 缓存

> **注意（2026-12-14 补记）**：本节说的是**抽取层**通道（`src/extraction/llm_channel.py`，
> 产物是实体/关系草稿）。运行时**生成层**通道已先做，落在
> `src/generation/llm_channel.py` + `llm_cache.py`，见 `PRE_IMPL_BASELINE.md` S21 节。
> 两条链路同名不同物：抽取层的缓存键含 `schema_version` / `chunking_version`，
> 生成层的键含 `prompt_version` / 完整提示词哈希。**不要合并**，否则改切块会误命中问答缓存。

**改**：新建 `src/extraction/llm_channel.py` + `prompts/extract-v1.md`（FINAL 附录 E）。
**缓存键**必须含：model / prompt_hash / input_hash / schema_version / chunking_version。
**无 key 行为**：整层跳过，`extraction_summary.status=PARTIAL` + `reason`，导入时打印告警（FIX-13）。

### S22 · P002 试跑与抽样

> **注意（2026-12-14 补记）**：本节是**抽取层**的 P002 抽样（实体/关系 P/R、Wilson 区间）。
> 运行时问答层的 P002 端到端试跑已单独完成，记录在 `PRE_IMPL_BASELINE.md` S22 节。
> 两者不要互相替代：运行层已实测（341 passed + 真实 API），抽取层尚未开始。

```bash
E:/anaconda/python.exe scripts/extract_graph.py --paper P002   # 含 LLM
```

**完成判据**（FINAL §9.3-3）：分层抽实体 15 + 关系 15，Entity P ≥0.85、Relation P ≥0.80、Evidence Acc ≥0.85、PROPOSES/USES 混淆 ≤10%，**报告须带 Wilson 95% 区间**。
**若未达标**：只调 prompt 与 R12 阈值，不扩到全量。

### S23 · 全量 18 篇

```bash
E:/anaconda/python.exe scripts/extract_graph.py --all
```

**完成判据**：批失败率 ≤2%；成本与时长回填 `docs/`（预估 320–350 批、120–140 万输入 token）。

---

## M6 合并交付（1d）

### S24 · 合并 + 终校验

`src/extraction/merge.py`：种子优先（`seed_wins_on_conflict`），同对异 `role` 保留两条；终校验 R1–R12 无 error 级未决项。

### S25 · 图谱导入

```bash
E:/anaconda/python.exe scripts/build_knowledge_graph.py --source graph --version v2
```

**完成判据**：读出 `entities.jsonl`/`relations.jsonl` → `build_graph()`；`review_items` 未处理数打印；无 Neo4j 时走 `mock:` 内存（**当前环境必须走这条**）。

### S26 · 切活跃版本 + 交付

```bash
E:/anaconda/python.exe -c "from src.paths import set_active; set_active('chunks','v3'); set_active('graph','v2')"
E:/anaconda/python.exe -m pytest -q
for s in check_corpus build_chunks build_vector_index build_knowledge_graph; do E:/anaconda/python.exe scripts/$s.py >/dev/null; echo "$s exit=$?"; done
```

**完成判据**：FINAL 附录 H 的 15 项逐条打勾；`v1` 目录仍在（回滚只改 ACTIVE）。

---

## 全局纪律

| 项 | 规则 |
| --- | --- |
| 环境 | 一律 `E:/anaconda/python.exe`；`requirements.txt` 只加注释说明 lxml 可选，**不新增必装依赖** |
| 失败重试 | 同一问题连续 3 次未修 → 停止，输出「现象 + 已试方案 + 怀疑根因」 |
| 阈值 | 阈值是验收线，**不得为了让测试通过而下调**；降级必须在报告里显式记录 |
| 回滚 | 只改 `data/*/ACTIVE`；禁止 `rm -rf` 版本目录 |
| 数据源 | `data/raw`、`data/extraction`、`data/metadata` 只读；一切产物写 `data/{chunks,graph,indexes}/{ver}` |
| 提交粒度 | 每步一个可回滚点；S8/S11/S16 三处单独留快照 |

## 唯一可能卡死的外部依赖

`faiss` / `sentence-transformers` / `neo4j` 当前全部缺失且网络装不上。影响：

- **不阻塞** M0–M4（哈希向量 + 纯 Python BM25 已够跑通链路）
- **阻塞** 「双路检索优于单路」的实验结论（毕设核心论证）
- 需在 S1 当天并行确认离线安装途径（离线 wheel / 他机拷贝），最迟 M4 收口前解决

---

## 立即开工建议

按 **S1 → S3 → S8 → S11（单篇）** 走三天闭环。S3 的 `is_quotable` 是当前性价比最高的一步：它直接决定图谱证据是否可信，且半天内就能用真实数据验出对错。
