# K1 Neo4j 集成报告（G1/G2）

生成时间：2026-12-19 13:50:00 +0800（Asia/Shanghai）

## 1. 当前环境及实际 Neo4j 版本

- 本机实例：E:\neo4j\litqa-local（项目专用）
- 服务端：Neo4j Kernel **2026.10.2 (enterprise)**
- Bolt：127.0.0.1:7687；HTTP：127.0.0.1:7474
- Python neo4j driver：6.4.1
- Java：OpenJDK 25 / Neo4j Desktop runtime zulu25 JRE
- 配置：通过项目 .env 加载 NEO4J_URI/USER/PASSWORD/DATABASE（报告不写密码）
- 数据库名：neo4j；数据集命名空间：dataset_id=curated_v1

## 2. 原有代码缺口

- relation_count() 真实模式返回 None
- neighbors() 真实驱动返回结构与 mock 不一致，且未按数据集隔离
- build_runtime() 固定 mock://reviewed-corpus，EntityMatcher 使用 paper:P00x 假 ID
- 状态判定几乎只看关系数量，无法区分 EMPTY/PARTIAL/READY（针对 Curated）
- 无 Curated 专用导入脚本与幂等、冲突、逐对象验收

## 3. 数据集隔离方案

- 节点/关系均带 dataset_id、dataset_version、manifest_sha256
- 唯一身份：(dataset_id, entity_id) / (dataset_id, relation_id)
- 约束：Paper(dataset_id, entity_id) 与 CITES(dataset_id, relation_id) 复合唯一（IF NOT EXISTS）
- 禁止按标题去重；P007_CITED002 与 P008_CITED011 同名不同节点

## 4. 导入数据模型与字段映射

- 输入：data/graph/curated/v1/{entities,relations,review_item_resolutions,manifest}.json
- source_entity_id → source_id；target_entity_id → target_id
- 实体保留：canonical/original 名称、aliases、description、paper_id、name_resolved、resolution keys、external、evidence
- 关系保留：review_key、shadow_path、confidence、target_resolved、human_decision、reviewer、reviewed_at、完整 evidence
- 只导入 81 Paper + 71 CITES；不导入 271 条 resolutions 为图谱事实
- 禁止：P017_R026/P017_R034、USES/PROPOSES/Method

## 5. 完整证据存储及回查

- 展示文本：Relation.evidence / 节点属性 evidence（代表性引用）
- 完整集合：evidence_json（稳定可逆 JSON 字符串）
- 另存 external_json、name_resolution_review_keys_json
- graph_search metadata 携带 relation_id、review_key、evidence_json

## 6. 可重复运行的导入命令

```bat
cd /d D:\毕设\Literature_QA_System
E:\anaconda\python.exe -B scripts/import_curated_graph.py --validate-only
E:\anaconda\python.exe -B scripts/import_curated_graph.py --dry-run
E:\anaconda\python.exe -B scripts/import_curated_graph.py --execute
E:\anaconda\python.exe -B scripts/import_curated_graph.py --verify-only
```

默认不加 --execute 时等同 --validate-only（不写库）。

## 7. 首次和第二次导入数量

| 轮次 | before entities/relations | after | verify |
| --- | --- | --- | --- |
| 第 1 次 | 0 / 0 | 81 / 71 | ok=true |
| 第 2 次（幂等） | 81 / 71 | 81 / 71 | ok=true |

271 条 resolutions 均未导入。

## 8. 节点、关系及来源一致性

- Paper=81，CITES=71，来源论文 10，目标 Paper 71，悬空 0
- 未授权关系类型 0；驳回边 P017_R026/P017_R034 不存在
- 逐对象交叉验证：missing/mismatch/evidence 全部为空

## 9. 运行时接入方式

- Neo4jConfig 新增 dataset_id、curated_dir（可用环境变量覆盖）
- build_runtime：真实 URI → 真实客户端 + Curated EntityMatcher（81）；mock/未配置 → 旧最小 mock
- 真实连接失败不静默回退 mock
- QAPipeline.close() 释放连接
- neighbors(..., direction="outgoing"); graph_search 明确出边

## 10. 真实查询及 P002 七条关系验证

预期：P002_R025,P002_R034,P002_R042,P002_R043,P002_R050,P002_R051,P002_R071

| 层 | 结果 |
| --- | --- |
| A 原始 Cypher | 7/7 全匹配 |
| B neighbors | 7/7 全匹配 |
| C graph_search | 7/7 全匹配 |
| D EntityMatcher 完整标题 | 命中 P002_PAPER |
| E build_runtime | is_mock=False，dataset=curated_v1，KG_READY，81 实体 |
| F retrieve(hybrid_kg) | 默认配置、本地向量、重排开启。完整标题查询时，top_k=20 的图谱通道召回 7 条；最终返回保留 4 条 |
| G | 融合和去重后 7 条都在。默认重排后，完整标题查询的 7 条分别位于第 14、16、18、19、22、24、26 名，因此 top_k=20 只保留前 4 条，top_k=5 保留 0 条。这是排序截断，不是融合把图结果合并或丢弃 |

正例：P017=24、P008=12。负例：P001/不存在 ID → 0 条。

## 11. 图谱召回、融合和重排

- 图谱层可召回完整 7 条（limit 足够、一跳出边）
- 去重按 relation_id（chunk_id=None 不会把所有图结果压成一条）
- 独立复核使用默认配置：embedding=local，rerank 开启，graph_max_hops=2。图谱通道在 top_k=20 时召回全部 7 条；RRF 融合和按 relation_id 去重后仍为 7 条；重排不删除候选，只改变顺序。最终 top_k=20 上下文保留 P002_R025、P002_R034、P002_R042、P002_R043。查询改成标题加 citations 时，最终保留 5 条，少了 P002_R051 和 P002_R071。未改排序参数。
- 仍可通过 result_id=graph:{relation_id} 与 metadata 回查

## 12. 空库、断连、空/部分装载降级

- 离线单测覆盖：EMPTY / PARTIAL / UNAVAILABLE、dataset 隔离。真实客户端在运行时建立后被关闭时，hybrid_kg 返回 5 条文本结果，图谱结果 0，状态刷新为 KG_UNAVAILABLE，原因记录为“图谱不可用（KG_UNAVAILABLE），本次实际只有向量 + BM25。”
- 修复前，客户端关闭后 hybrid_kg 会抛出 GraphQueryError，且流水线仍保留启动时的 KG_READY。现已在检索前重算状态；非 READY 或图查询失败时跳过图谱通道，继续向量和 BM25，并记录降级原因。启动阶段真实连接失败仍抛出错误，不会回退 mock，因此数据库在 build_runtime 之前就不可用时，文本检索运行时不会被建立。
- 未清空真实库制造空库；负例用 mock/隔离测试

## 13. 自动化测试

命令：

```bat
E:\anaconda\python.exe -B -m pytest tests/test_import_curated_graph.py tests/test_neo4j_curated_runtime.py tests/test_build_curated_graph.py tests/test_knowledge_graph.py tests/test_pipeline.py tests/test_pipeline_retrieve.py tests/test_pipeline_runtime.py tests/test_retrieval.py -q
```

结果：相关回归 85 项通过，其中导入测试 20 项，运行时测试 7 项。完整离线测试集收集 619 项；首次运行 618 项通过，1 项因 Windows 临时文件重命名被拒绝访问而失败，单独重跑通过。该失败不是断言失败。

## 14. 当前图谱能力限制

- 仅 Curated v1 已确认 CITES 引用子图（81/71），无 Method/USES/PROPOSES
- 154 条 FIX 未自动应用到图谱
- 208 条引用告警未补边
- Neo4j 对全 NULL 的 page 属性可能发出 UNRECOGNIZED 警告（不影响查询正确性）
- 正式 H 对照实验、答案质量评测未执行
- 默认重排会改变顺序；P002 的 7 条图证据在融合后仍全部保留，但最终 top_k 截断后只留下排名靠前的部分


- neighbors 的 direction="incoming" 目前没有单独实现，会按出边模式执行；正式 graph_search 固定使用 outgoing，因此不会把反向遍历写成反向引用。
- 写入中途失败的事务回滚没有单独自动化测试；导入本身把 81 个节点和 71 条关系放在同一个写事务中。

## 15. 未完成事项及 H 阶段入口条件

未完成（需另授权）：

- H 正式检索对照实验
- K2 图谱扩展
- 计划文档首页状态同步（不在本轮修改桌面计划）
- Streamlit/运维可观测性增强

H 启动条件（本轮结论）：

1. Curated v1 文件级产物未改动（哈希见最终验收）
2. 本机 Neo4j 已装载 curated_v1 且 verify ok / KG_READY
3. build_runtime 真实后端可匹配 P00x_PAPER 并返回 CITES 证据
4. 相关离线回归通过

**本轮状态：PASS_G1_G2_WITH_OPEN_ITEMS。真实导入和出向图检索已通过；H 尚未启动。H 需要注意默认重排会把部分图证据排到最终 top-k 之外，以及启动前数据库不可用时 build_runtime 仍会失败。**
