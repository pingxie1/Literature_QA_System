# S27 运行时健壮性与检索策略补充实验

## 结论

本轮没有改动语料、切块、索引、图谱或引用校验。新增两项低风险运行时修复：

- 日志文件不可写时降级到 stderr，不再阻断应用导入/问答；
- 本地模型相对路径固定锚定到工程根目录，不再随启动 cwd 漂移。

检索侧补充了通道保底对照实验，结论仍是**不采用**：在没有损失 Q1/Q2 的前提下，无法同时稳定保住 Q4 的两个金标块。

## 通道保底对照（2026-12-15）

固定配置：P002、扩展查询、vector/bm25 各 top30、RRF k=60、本地 BGE reranker 重排，5 题黄金块合计 13、要点合计 13。

| 选择器 | gold Recall@5 | 要点覆盖 | 说明 |
| --- | ---: | ---: | --- |
| 生产 baseline（rerank top5） | 9/13 | 12/13 | 当前实现 |
| rerank 前4 + BM25 补1 | 7/13 | 12/13 | Q1/Q2 掉块 |
| rerank 前3 + BM25 补2 | 8/13 | 12/13 | Q4 2/2，但 Q1/Q2 掉块 |
| rerank 前2 + BM25 补3 | 8/13 | 11/13 | 要点也下降 |
| rerank 前3 + BM25 1 + vector 1 | 8/13 | 12/13 | 无净增益 |
| rerank 前3 + BM25 1 + RRF 1 | 9/13 | 12/13 | Q4 仍 1/2 |
| rerank 前4 + RRF 1 | 9/13 | 12/13 | 无净增益 |
| rerank 前3 + RRF 2 | 9/13 | 12/13 | 无净增益 |

Q4 的两个金标：`c0045` 位于重排前5；`c0055` 只在 BM25 top30 内、重排约第 30。强行给 BM25 补位会在 Q1/Q2 上挤出更相关的块，因此生产路径继续保持纯 rerank top5。

## 代码改动

- `src/paths.py`：新增 `resolve_project_path(value)`，相对路径一律相对 `PROJECT_ROOT` 解析，绝对路径原样返回。
- `src/embedding/bge_m3.py`、`src/embedding/local_model.py`、`src/retrieval/reranker.py`：加载本地模型前统一使用上述解析。
- `src/logging_utils.py`：`FileHandler` 创建或目录创建抛出 `OSError` 时记录警告并保留 stderr handler，不再让日志故障中断运行。
- `tests/test_runtime_robustness.py`：覆盖日志降级、相对路径锚定和两个模型适配器的缺失目录报错。

## 验证状态

新增测试在 `--noconftest` 下通过 3 项；本机工作区/临时目录的 Windows 权限使 pytest 自动 `tmp_path` fixture 无法创建目录，因此本轮未能复跑需要 `conftest.py` 的全量测试。代码改动未触及检索、切块、引用校验与图谱逻辑。S23 基线为 365 passed。

## 仍待解决

1. Q4 的 `c0055` 需要更细粒度切块或专用指标子句索引，不能靠继续调重排分数解决。
2. Q1 的 `c0032` 在扩展查询下进入融合池但重排名次约第 15；提高 RRF 权重会牺牲 Q2。
3. 本机 pytest 无法创建临时目录属于运行环境权限问题，不是测试断言失败；后续需在权限正常的终端或完全权限模式下复跑全量测试。
