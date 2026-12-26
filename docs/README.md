# 文档索引

先查[项目现状](PROJECT_STATUS.md)了解数据和发布范围。计划、里程碑与测试结果统一记录在[优化历史](OPTIMIZATION_HISTORY.md)，第 15–16 节给出两份问答计划、上游语料 V2.2 与离线增量图谱的对应关系。

## 现状与演进

| 文档 | 用途 |
|---|---|
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | 项目现状（2026-12-26 最新口径与 K1 基线）、当前限制、测试与评测口径 |
| [OPTIMIZATION_HISTORY.md](OPTIMIZATION_HISTORY.md) | 全轮次优化过程与验收总记录（含 K1、图谱 V2/V3、复核自动化 V2 至 V2.2、定义通道、V1–V4、GLM-5.3 与云端重排） |

## 架构、数据与运维

| 文档 | 用途 |
|---|---|
| [INTERFACES.md](INTERFACES.md) | 模块调用关系、核心数据结构与公开接口/脚本入口 |
| [CORPUS_INGEST.md](CORPUS_INGEST.md) | 正式语料接入、复核门禁与全文 PDF 页码映射协议 |
| [NEO4J_SETUP.md](NEO4J_SETUP.md) | Neo4j 安装、连接检查与本机 `curated_v1`/`v2`/`v3` 实例运维 |
| [GIT_WORKFLOW.md](GIT_WORKFLOW.md) | Git 提交规范与 `commit-msg` 钩子约定 |

## 论文素材与代码依赖档案

| 文档 | 用途 |
|---|---|
| [THESIS_INNOVATIONS.md](THESIS_INNOVATIONS.md) | 毕业论文创新点、研究对标、实验边界与答辩演示清单 |
| [REVIEW_K1_REPORT.md](REVIEW_K1_REPORT.md) | K1 阶段 552 条图谱复核逐条裁决原件（`scripts/build_curated_graph.py` 默认读取） |
