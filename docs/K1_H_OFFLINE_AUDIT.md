# K1 H 离线评测复核报告（H4 Audit）

- **状态**：复核完成（H5 续修后）
- **本机时间**：2026-12-19 约 19:40（Asia/Shanghai）
- **分支 / HEAD**：`opt/phase-k1` / `73239997e82b63232aeea961956dba3b1af5ee8c`
- **原 H4 报告**：`docs/K1_H_OFFLINE_EVALUATION_REPORT.md`（未改；SHA-256 `9d411655b31534d8463996c22d56e097dc8bda959a67b96e4c4a7cb3d2be57b3`）
- **指标版本**：`h5_metric_v2_full_gold_idcg`

---

## 1. 原结论：保留 vs 纠正

### 保留

1. ALL48 paper top_k=5 下 A/C/D：**Recall@5=0.8500、MRR@5=0.6722**，逐题持平。
2. 自然题 top_k=5 下图证据常被截断；S1 可命中实体但 final_graph 常为 0。
3. 引用专项：26 独立探针 / 80 配置记录；NL paper top_k=5 → 20/71；title+intent cand50 → 64/71；NL cand50 → 71/71。
4. 重排占历史耗时约 98.6%。
5. gold 全 verified=false；答案层未评；ALL48-B 目录级、ALL48 global、非 P002 top_k=10 未跑。

### 纠正

1. **nDCG**：完整 gold IDCG 下 ALL48 nDCG@5=**0.7125**（旧 0.7231）。
2. **空 chunk_id**：历史缺 `final_result_ids` 时标 UNKNOWN；不得自动当图，也不得当“无图失败”。
3. **补测**（新目录）：P008 C top_k=5 空槽为 GRAPH；P002 metrics 异常在 **top_k=10** 第10位为 GRAPH（top_k=5 C 无图）。
4. **重排归因**：`dissection_title_S1.json` fused=rerank=18–24；BGE 未直接压低图槽。
5. **cand50** 同时改 top_k 与 graph_candidate_k。
6. **负例** 不得用 recall=1.0 解释成功。
7. **G 阶段 top_k=20 留 4 vs H 留 3**：**尚未**用受控同候选对照分离因果；仅能列出候选深度/混合/检测口径等**假说**，不得升级为已证实原因。

---

## 2. 自然题独立复算

| 运行 | 模式 | n | Recall@k | MRR@k | nDCG 旧 | nDCG 修正 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| ALL48 paper topk5 | A/C/D | 48 | 0.8500 | 0.6722 | 0.7231 | **0.7125** |
| P002 paper topk5 | ABCD | 12 | 0.8167 | 0.8083 | 0.8328 | 0.7907 |
| P002 paper topk10 | ABCD | 12 | R@10=0.9167 | 0.8222 | 0.8618 | 0.8305 |
| P002 global topk5 | A/C | 12 | 0.6125 | 0.5583 | 0.6040 | 0.5451 |
| H0（`final_results`） | hybrid/hybrid_kg | 96 | 0.8500 | — | — | — |

配对 ALL48 A–C / A–D：tied 48。请求 top_k=5 不报告未测 @10。

---

## 3–4. 异常与补测

- 历史：P008 C topk5、P002 metrics C topk10 空槽 + 空 graph_ranks + 常无 result_ids → UNKNOWN。
- 新目录 `H5_accept_anom_AC_topk5`（**flawed 证据保留**）：结果正确显示 P008 图槽，但 results 8 行/4 键重复，progress.completed=8，errors 含 print NameError，却曾发布 DONE。**该目录未改**；当前验收门禁会拒绝（progress 不一致）。
- `H5_accept_P002metrics_topk10_AC`：C 第10位 `graph:P002_R025`。

---

## 5. 图证据阶段变化

只读复验 `H3_ablation_P002_...`/`dissection_title_S1.json`：fused 与 rerank 均为 18–24；top20 留 3；top5 留 0。未重跑大消融。

---

## 6. 引用专项

历史 26/80。本轮小验收新目录 `H5_accept_citation_small_posneg`：正例 `cite:P002:scope_nl` final 图 2 条（R025/R034），recall_at_final=2/7；负例 `cite:neg:same_title_ids` 无图、无实体。

---

## 7. 边界与成本（不自动跑）

ALL48-B≈25min；ALL48 global A/C≈45–55min；完整引用 80≈36–60min；答案层需另授权。

## 8. 无法恢复

历史无 result_ids 的空槽身份；答案缓存 0 命中。

---

原 H4 主叙事成立；nDCG、空槽身份、重排归因、cand50、负例口径及 G/H 留存差异表述按上文纠正。
