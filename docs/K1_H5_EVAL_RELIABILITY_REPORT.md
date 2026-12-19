# K1 H5 评测可靠性与效率报告（续修）

- **最终状态**：`PASS_H5_WITH_OPEN_ITEMS`
- **本机时间**：2026-12-19 约 19:45（Asia/Shanghai）
- **分支 / HEAD**：`opt/phase-k1` / `73239997e82b63232aeea961956dba3b1af5ee8c`
- **配套审计**：`docs/K1_H_OFFLINE_AUDIT.md`

---

## 1. Git 基线与改动

未 commit/push。本轮相对续修前关键变更：

| 路径 | 作用 |
| --- | --- |
| `src/evaluation/eval_run.py` | 成功幂等写入、相同重复报告、冲突阻断、acceptance_gate、DONE 门禁、progress=唯一成功数 |
| `scripts/evaluate_kg_retrieval.py` | 落盘后日志失败不重跑；跳过已成功键；DONE 仅门禁通过 |
| `tests/test_h5_eval_reliability.py` | 扩展 C1 fixture（含中断恢复对照、图占槽 Recall） |
| 本报告与审计报告 | 对齐复读证据 |

备份：`C:\Users\Administrator\AppData\Local\Temp\k1_h5_fix_backup2\`

---

## 2–4. H4 纠正与异常

见审计报告。要点：nDCG@5=0.7125；P008/P002 空槽补测；**旧** `H5_accept_anom_AC_topk5` 保留为 flawed 证据（8 行/4 键，progress=8，NameError×4，DONE 曾误发）。当前 `acceptance_gate` 对其返回 ok=False。

---

## 5. 图证据排名阶段

历史消融只读：融合后已 18–24，重排不变，截断决定是否进入 top_k。**G/H 留 4 vs 3 仍为未受控验证的假说。**

---

## 6. 引用

历史 26/80。新跑：`storage/logs/k1_h_offline/H5_accept_citation_small_posneg/`（2 tasks，rows=2 unique=2，progress.completed=2，DONE acceptance.progress_ok=true）。

---

## 7. 耗时瓶颈

历史 360 行：rerank ≈98.63%。

---

## 8–9. 断点恢复

实现：计划键−成功键；成功优先于落后 progress；尾部半行隔离；冲突/损坏/指纹变化不静默合并；`write_success` 对已落盘相同载荷返回 `skipped_identical` 不再追加；日志异常不触发重推理。

Fixture：`test_uninterrupted_vs_simulated_interrupt_resume` — 任务丢失 0、已完成不重复写入推理结果、汇总按唯一键、排名/指标一致。另覆盖：progress 落后、尾部半行、中间损坏、同键冲突、活跃锁、过期死锁接管、失败后仍有成功则非 unresolved、progress 不一致拒 DONE、summary 唯一计数、指纹字段比较、缓存失效。

---

## 10–11. 缓存

`H5_accept_cache_nocache_cold_hot`：耗时 no≈25.98s / cold≈26.24s / hot≈0.45s；**排名一致**。保存的 `rerank_scores` 全为 **null**，**分数一致性未能从落盘证据验证**，不得声称已验证。hit_rate=0.5 为冷+热累计口径。热缓存延迟≠生产延迟。

---

## 12. 真实验收目录

| run_id | 说明 |
| --- | --- |
| `H5_accept_anom_AC_topk5` | flawed 证据（保留不改） |
| `H5_accept_P002metrics_topk10_AC` | P002 topk10 图槽 |
| `H5_accept_cache_nocache_cold_hot` | 缓存三态（分数未落盘） |
| `H5_accept_citation_small_posneg` | 引用正/负小验收（新，一致 DONE） |

Neo4j 只读曾确认：curated_v1，81/71，is_mock=false。

---

## 13. 测试

| 套件 | 结果 |
| --- | --- |
| `tests/test_h5_eval_reliability.py` + `test_kg_retrieval_evaluation.py` | **29 passed**，exit 0 |
| 完整 offline pytest | PID 35496，log `Temp\k1_h5_fix\pytest_full_h5fix.txt`，约 **648** dots，**FULL_EXIT 0** |

---

## 14. 受保护哈希（续修末）

原 H4 报告 / gold / config / curated×4 / decisions / probe / splits：与任务书预期一致（见文末复核命令输出）。评测脚本哈希已变（允许）。

---

## 15. 未完成

1. 大规模矩阵未跑。  
2. 旧 flawed 目录不回写修复（按要求保留）。  
3. 缓存分数未验证。  
4. G/H 留存差异未做受控对照。  
5. 代码未提交。

---

## 16. K1-I 建议

用新入口分 run_id；先 plan-only；单写入者+resume；质量矩阵可开经等价验证的缓存；延迟表禁用缓存。全量四模式 paper topk5≈90min 检索量级。

---

## 可复制命令

```bat
cd /d D:\毕设\Literature_QA_System

REM 自然题
E:\anaconda\python.exe scripts\evaluate_kg_retrieval.py --plan-only --modes A,C --scope paper --split P002 --top-k 5 --run-id H5_demo_natural
E:\anaconda\python.exe scripts\evaluate_kg_retrieval.py --modes A,C --scope paper --split P002 --top-k 5 --run-id H5_demo_natural
E:\anaconda\python.exe scripts\evaluate_kg_retrieval.py --status --run-id H5_demo_natural
E:\anaconda\python.exe scripts\evaluate_kg_retrieval.py --resume --modes A,C --scope paper --split P002 --top-k 5 --run-id H5_demo_natural
E:\anaconda\python.exe scripts\evaluate_kg_retrieval.py --summary-only --run-id H5_demo_natural

REM 消融式多模式（示例）
E:\anaconda\python.exe scripts\evaluate_kg_retrieval.py --plan-only --modes A,B,C,D --scope paper --split P002 --top-k 5 --run-id H5_demo_ablation

REM 引用探针
E:\anaconda\python.exe scripts\evaluate_kg_retrieval.py --plan-only --probe-file eval\kg_citation_probe_v1.json --modes C --scope paper --top-k 5 --run-id H5_demo_probe
```

心跳：长任务持锁期间 `run.lock`/`progress.json` 更新 stage/current_task/completed；每题成功后立即刷新；ETA 样本不足为 unknown。

---

## 最终状态

**`PASS_H5_WITH_OPEN_ITEMS`**

核心可靠性代码与 fixture、指标纠错、引用小验收与门禁已成立；因缓存分数未验证、旧 flawed 目录仍在、大规模矩阵与 G/H 假说未闭合，不给 READY_FOR_I。本轮停止，不进入 K1-I。
