# K1-H5.1 最终验收报告（R4 收口）

- **结论**：`PASS_H5_READY_FOR_I_CACHE_DISABLED`
- **验收时间**：2026-12-19 23:22 Asia/Shanghai
- **证据目录**：`storage/logs/k1_h_offline/H5_1_FINAL_ACCEPTANCE_R4/`
- **当前有效前提**：R3 曾给出的 `PASS_H5_READY_FOR_I_CACHE_DISABLED` 已被独立复核拒绝，不得沿用；本结论仅依据 R4 新证据与本轮实测。
- **本轮不启动 K1-I**。缓存正式标记继续 `CACHE_DISABLED`。

## 1. 开工基线与版本信息

| 项 | 实测（R4 开工） |
|---|---|
| OS | Microsoft Windows NT 10.0.26300.0 / Windows 11 |
| 分支 | `opt/phase-k1` |
| HEAD | `73239997e82b63232aeea961956dba3b1af5ee8c` |
| Python | 3.13.5（`E:\\anaconda\\python.exe`） |
| 项目 | `D:\\毕设\\Literature_QA_System` |
| 原 H4 报告 SHA-256 | `9d411655b31534d8463996c22d56e097dc8bda959a67b96e4c4a7cb3d2be57b3`（未改） |
| H4 审计 SHA-256 | `b2c44bf90783a7039a7c175cb978ed7f4604e4bd5656106840a51f70b40a639c`（未改） |
| H5 可靠性报告 SHA-256 | `47a3f965283676a6ef97e2913ff48cdce92366f172c0f8f801674eb3d41da688`（未改） |
| R3 短版正式报告（开工时） | `db8d1b1e03b48f3bfe17512fa3df7ab7825d7074e18f3a3e2cc641b9d6209a63` size 3216 |
| R2 完整备份（结构参考） | `fb10d386a3646a1b9980892d3ca7c0b6c09d813a6e9b73df22b7030e9d0462ba` size 9952 |
| 活跃实验进程（开工） | 无（除基线检查外） |

证据类型：**本轮实际执行**（基线脚本 `h51_r4_baseline.json`）。

## 2. H5、H5.1-R2、R3、R4 开放项及处置过程

| 阶段 | 历史宣称 | 独立复核 | R4 处置 |
|---|---|---|---|
| H5 | `PASS_H5_WITH_OPEN_ITEMS` | 有效起点 | 保留 |
| H5.1-R2 | `PASS_H5_READY_FOR_I_CACHE_DISABLED` | 结构完整，但后续被 R3/复核链继续加压 | 备份作 17 节结构参考，**不沿用其 READY 作为当前结论** |
| H5.1-R3 | `PASS_H5_READY_FOR_I_CACHE_DISABLED` | **拒绝**：PID 20332 的 exit 0 为 JUnit 推断；独立完整测试 PID 32496 **真实 exit 1** | 保留首次失败证据；纠正计划超前 READY |
| H5.1-R4 | 本轮 | 阻断项：Windows `PermissionError`、resume 自动化未进 CLI、正式报告被缩成短版、计划 READY 超前 | 最小修复 + 故障注入 + CLI resume 回归 + 真实 exit 0 全量测试 + 恢复 17 节报告 |

R3 首次失败（**历史日志复核**，目录 `H5_1_FINAL_ACCEPTANCE_R3/parent_full_pytest/` 未覆盖）：

- PID **32496**，2026-12-19 20:53:19–20:55:27 Asia/Shanghai
- `exit_code=1`，`exit_code_source=subprocess.Popen.returncode`
- 失败项：`tests/test_batch_runner.py::test_interval_is_applied_between_executed_tasks`
- `PermissionError: [WinError 5] 拒绝访问`：`sleep.json.tmp` → `sleep.json`

R3 PID 20332：JUnit 661/0/0，但 `pytest_summary.json` 注明 exit 依据 JUnit **推断**——**不作为正式验收依据**。

## 3. 状态查询纯只读验证

- **历史/回归**：`EvalRunStore.status()` 只读重试短暂 `OSError`，不 quarantine、不改写、不建目录、不加载模型。
- **本轮**：`tests/test_h5_eval_reliability.py` 相关用例在相关回归与全量测试中通过（**本轮实际执行**）。
- 未对活跃实验调用 `--status`。

## 4. 长任务周期心跳

- 既有 `HeartbeatService` 与 `test_heartbeat_refreshes_during_long_operator` 本轮相关回归通过。
- R4 全量 pytest 父进程每 30s 写 `heartbeat.json`（`full_pytest/heartbeat.json`）。

## 5. 跨 run_id 单写入者保护

- 目录锁 + `acquire_global_fingerprint_lock`；相关可靠性测试本轮通过。
- 本轮未发现并行第二执行者；开工前与全量前均盘点 python/pytest 进程。

## 6. 中断恢复、真实 CLI resume 与重复推理检查

### 6.1 自动化：正式 CLI `main(--resume)`（**模拟 fixture + 真实 CLI 入口**）

新增并通过：

1. `test_cli_resume_already_done_no_rewrite`：进入 `main` resume 分支；`ALREADY_DONE_NO_REWRITE`；`pending=0`；monkeypatch 使 `build_runtime`/`run_one`/`write_summary`/`publish_done` 若被调用即失败；关键文件字节与 `mtime_ns` 不变。
2. `test_cli_resume_metric_fingerprint_change_reuses_retrieval`：检索指纹不变、指标指纹变 → 复用，不推理。
3. `test_cli_resume_retrieval_fingerprint_change_refused`：检索指纹变 → `SystemExit` 拒绝静默合并。
4. `test_cli_resume_corrupt_done_not_already_done`：DONE 损坏 → 返回 5，`DONE_PRESENT_INCONSISTENT`，不得 `ALREADY_DONE_NO_REWRITE`。
5. `test_cli_resume_partial_only_runs_missing`：仅对缺失任务调用 `run_one`（`k2`），成功任务不重复。

证据：`H5_1_FINAL_ACCEPTANCE_R4/stage_cli_resume/`（5 passed）。

保留既有 `test_resume_already_done_does_not_rewrite`（仅 `status()` 只读，**不能**单独证明 `--resume`）。

### 6.2 历史真实模型 resume（**真实 CLI + 真实模型，只读核验**）

`H5_1_FINAL_ACCEPTANCE_R3/parent_resume_real_copy/` 内复制的 `H5_1_R2_resume_seed`：

- DONE 一致；`results.jsonl` SHA-256 `1917ee590c5e74feea3fa8eefd82f76f4dea7e1fdc6514e0cf8de9e8380865ac`
- 父复核复制后 CLI `--resume`：exit 0，`ALREADY_DONE_NO_REWRITE`，原种子与复制目录未改写（历史记录）。
- **R3 合成种子**（若存在）不得描述为真实模型结果。本轮未重跑真实模型。

## 7. DONE 最终一致性与历史异常目录

- 新种子与 CLI 回归：DONE 一致路径覆盖（见 §6.1）。
- 历史异常目录（`H5_accept_anom_*` 等）仍只读开放登记，**不单独阻止** K1-I（沿用 R2 口径）。

## 8. Windows 文件原子替换故障及修复

### 8.1 现象与复测

- R3 独立全量：**真实失败**（§2）。
- R4 改代码前针对性复测同一用例 **5 次**，全部 exit 0，**未复现** PermissionError。
  - 证据：`pre_fix_retest/aggregate.json`（2026-12-19 23:10:02–23:10:12 Asia/Shanghai）
- **根因判定**：代码路径使用固定 `.tmp` + 单次 `Path.replace`，在 Windows 上存在可重试的暂时性替换失败窗口。  
  **尚未确认的假设**（不得当作已证实）：杀毒实时扫描、索引服务或其他进程短暂占用目标/临时文件。本轮**未**关闭安全软件、**未**改系统权限。

### 8.2 最小修复（`src/pipeline/batch_runner.py::_atomic_write`）

1. 临时文件与目标同目录；唯一名 `.tmp.{pid}.{uuid}`
2. UTF-8 完整写入 + `flush` + `fsync`，关闭后再 `os.replace`
3. 对 `PermissionError` / WinError 5、32 有限退避重试（约 50ms 起，累计等待上限约 2s）
4. **只重试文件持久化**；不重跑 `runtime.answer_question`
5. 超过上限抛出原异常；替换失败时**不**先删正式目标
6. 仅清理本调用创建的临时文件

未改任务间隔/预算/断点/串行等业务语义。未与 H5 大框架耦合。`eval_run.atomic_write_json` 已有类似模式，本轮在 batch_runner 内就地加固以免强耦合。

### 8.3 故障注入（**模拟 fixture**）

`tests/test_batch_runner.py` 新增：首次/连续两次暂时失败后成功；超限保留目标字节；非可重试 OSError 立即失败；重试不增加 `answer_question` 次数；不删外来临时文件；多次写入与断点恢复仍可用。原 `test_interval_is_applied_between_executed_tasks` **未**删除/跳过/xfail。

`stage_fault_batch` / `test_batch_runner`：**exit 0**。

## 9. 引用筛选、正负例与独立指标复算

- **历史复算**（不得泛化为系统整体误触发率）：
  - 正例 1 题，负例 1 题
  - 正例宏召回 2/7（`macro_recall_positive=0.2857142857142857`），precision 1.0，hit 2 / expected 7
  - 负例误触发 1/1（`false_trigger_rate_negative=1.0`）
  - 该负例属 **C 组 S1** 且未启用引用意图控制
- 汇总口径仅 `task_type==citation_probe`（历史修复保留）。本轮未重跑 80 条引用专项。

## 10. 图证据身份、review_key 与可追溯性

- 沿用既有 core 样本中 `review_key`（如 `relation:P008_R018`）观察；本轮未回写历史实验目录。
- Curated v1 / decisions 哈希与开工一致（见 §14）。

## 11. 缓存实验、分数限制与 CACHE_DISABLED

- 历史：无缓存 ≈25.98s；冷缓存 ≈26.24s；热缓存 ≈0.45s；仅最终排名一致；历史分数未完整保存 → **分数等价尚未验证**。
- 正式结论继续 **`CACHE_DISABLED`**。本轮不重做缓存性能实验。单题加速**不得**当作生产性能。

## 12. 真实小样本和历史证据来源

| 来源 | 类型 | 说明 |
|---|---|---|
| `H5_1_R2_resume_seed`（R3 parent 复制） | 真实模型 + 真实 CLI | 1 题完成后 resume 无再推理 |
| R4 CLI resume 五测 | fixture + 真实 `main(--resume)` | 覆盖 DONE/指纹/损坏/部分缺失 |
| R3 parent_full_pytest | 真实失败 | PermissionError exit 1 |
| R4 full_pytest | 真实全量离线 | exit 0，673 项 |

## 13. 相关回归及完整 pytest 实际退出码

### 13.1 分阶段（本轮实际执行）

| 阶段 | 目录 | 结果 |
|---|---|---|
| 改前 interval 复测 ×5 | `pre_fix_retest/` | 5× exit 0（未复现） |
| `tests/test_batch_runner.py` | `stage_fault_batch/` | exit 0 |
| 5 个 CLI resume | `stage_cli_resume/` | 5 passed |
| 相关回归（batch + h5 + kg_retrieval） | `stage_related_regression/` | exit 0 |

### 13.2 完整离线 pytest（门禁）

| 项 | 值 |
|---|---|
| 命令 | `E:\\anaconda\\python.exe -B -m pytest tests -q --tb=short --junitxml=.../H5_1_FINAL_ACCEPTANCE_R4/full_pytest/junit.xml` |
| PID | **15500** |
| 开始 | 2026-12-19T23:19:12+08:00 |
| 结束 | 2026-12-19T23:21:42+08:00 |
| **exit_code** | **0** |
| **exit_code_source** | **`subprocess.Popen.returncode`**（父进程 `wait`/poll 后读取，**非** JUnit 推断） |
| tests | **673** |
| failures | **0** |
| errors | **0** |
| skipped | **0** |
| 相对历史 661 | 本轮新增有效测试（故障注入 + CLI resume 等），**不以 661 硬编码为预期总数** |

证据：`storage/logs/k1_h_offline/H5_1_FINAL_ACCEPTANCE_R4/full_pytest/`（`exit_code.txt`、`pytest_summary.json`、`junit.xml`、`stdout.log`）。

原失败用例 `test_interval_is_applied_between_executed_tasks` 在全量中执行并通过。

## 14. 受保护输入和本轮修改文件 SHA-256

### 14.1 受保护（与开工一致，未改）

| 文件 | SHA-256 |
|---|---|
| docs/K1_H_OFFLINE_EVALUATION_REPORT.md | `9d411655...` |
| docs/K1_H_OFFLINE_AUDIT.md | `b2c44bf9...` |
| docs/K1_H5_EVAL_RELIABILITY_REPORT.md | `47a3f965...` |
| config.yaml | `6d11dc7a...` |
| eval/gold.json | `ecec1ba0...` |
| eval/splits.json | `a6f823ea...` |
| eval/kg_citation_probe_v1.json | `39e3af1b...` |
| curated/v1/entities.json | `e6ec592d...` |
| curated/v1/relations.json | `15be7623...` |
| curated/v1/review_item_resolutions.json | `f3069a0a...` |
| curated/v1/manifest.json | `7bbe5086...` |
| storage/logs/review_decisions_v1.json | `ddf06f7f...` |
| src/evaluation/eval_run.py | `b6e607b3...`（本轮未改） |
| scripts/evaluate_kg_retrieval.py | `108fad40...`（本轮未改） |

### 14.2 本轮修改

| 文件 | 开工/备份前 | R4 后 |
|---|---|---|
| src/pipeline/batch_runner.py | `46f0d08f...`（备份） | `bf4c46dd...` |
| tests/test_batch_runner.py | `768321fd...`（备份）→ 中间已有未提交演进 | `19e5380a...` |
| tests/test_h5_eval_reliability.py | `bb67ef09...`（备份）→ 中间已有未提交演进 | `5f804df1...` |
| docs/K1_H5_FINAL_ACCEPTANCE_REPORT.md | R3 短版 `db8d1b1e...` | 本文件（见文末落盘哈希） |
| 桌面 kg建立计划.md | 先纠正超前 READY，再按本结论同步 | 见计划同步记录 |

## 15. 可直接复用的运行、状态、恢复和汇总命令

```text
# 计划预检
E:\anaconda\python.exe -B scripts\evaluate_kg_retrieval.py --modes A,C --question-id s29_eval19:P002:metrics --top-k 5 --plan-only --run-id <ID>

# 新跑（目录已存在必须 --resume）
E:\anaconda\python.exe -B scripts\evaluate_kg_retrieval.py --modes A --question-id s29_eval19:P002:metrics --top-k 5 --rerank true --no-warmup --run-id <ID>

# 只读状态（不得改文件；活跃写者期间勿做恢复）
E:\anaconda\python.exe -B scripts\evaluate_kg_retrieval.py --run-id <ID> --status

# 恢复（同检索指纹；pending=0 且 DONE 一致时 ALREADY_DONE_NO_REWRITE，不加载模型）
E:\anaconda\python.exe -B scripts\evaluate_kg_retrieval.py --modes A --question-id s29_eval19:P002:metrics --top-k 5 --rerank true --no-warmup --run-id <ID> --resume

# 独立汇总（勿破坏原 DONE）
E:\anaconda\python.exe -B scripts\evaluate_kg_retrieval.py --run-id <ID> --summary-only --summary-out-root <独立目录>
```

长任务规范：先盘点进程与已有结果 → plan-only → 单写入者 → 后台独立执行 → 逐题持久化 → 周期心跳/ETA → 仅恢复缺失 → **真实退出码落盘**（`subprocess.returncode`）→ 汇总优先历史排名 → 质量实验与生产延迟分开 → 失败证据永久保留。

## 16. 毕业论文可使用的工程可靠性实验表

| 实验 | 操作 | 观测 | 结论 | 证据类型 |
|---|---|---|---|---|
| 改前 interval 复测 | 同失败用例连续 5 次 | 5× pass，未复现 WinError 5 | 不稳定/环境相关窗口仍存在于旧实现 | 本轮实测 |
| 原子写故障注入 | monkeypatch `os.replace` | 重试成功/超限保真/不重跑业务 | 通过 | fixture |
| CLI resume DONE 冻结 | `main(--resume)` | ALREADY_DONE；字节/mtime 不变；禁模型 | 通过 | fixture+CLI |
| 检索指纹变更拒绝 | resume + 改 retrieval fp | SystemExit | 通过 | fixture+CLI |
| 损坏 DONE | 错误 summary_sha256 | exit 5，非 ALREADY_DONE | 通过 | fixture+CLI |
| 部分缺失 resume | 1/2 success | 仅 run_one(k2) | 通过 | fixture+CLI |
| 完整离线 pytest | 全量 tests | 673/0/0，**真实 exit 0** | 通过 | 本轮实测 |
| 历史真实 resume | R2 种子复制后再 resume | 无再推理（历史） | 有效历史证据 | 真实模型/CLI |
| 缓存等价 | 历史 partial | CACHE_DISABLED | 禁用 | 历史 |

## 17. K1-I 开工条件、最终验收结论、后续开放项及时间预算

| 门禁条件 | 状态 |
|---|---|
| Windows 原子写入缺陷已合理处理 | **满足**（本轮实测+fixture） |
| 原失败测试及新增故障注入通过 | **满足** |
| resume 自动化实际执行正式恢复逻辑 | **满足**（`main(--resume)`） |
| 真实已完成种子恢复证据有效 | **满足**（历史真实种子只读核验） |
| H5 核心可靠性回归通过 | **满足** |
| 完整离线 pytest 真实退出码 0 | **满足**（PID 15500） |
| JUnit 与退出码一致 | **满足**（0 failures/errors 且 returncode 0） |
| 完整正式报告已恢复 | **满足**（本 17 节） |
| 桌面计划与验收一致 | **满足**（同步后） |
| 受保护数据未变 | **满足** |
| 缓存继续禁用 | **满足**（`CACHE_DISABLED`） |

**最终结论：`PASS_H5_READY_FOR_I_CACHE_DISABLED`。**

本轮到此停止，**不自动进入 K1-I**。

### 后续开放项（不单独阻止 I）

1. PermissionError 的外部环境根因仍属**未证实假设**；生产环境仍建议保留原子写重试。
2. 历史异常实验目录 consistency 问题（只读登记）。
3. 缓存分数等价未验证；K1-I 正式实验须保持禁用缓存，若启用需另验。
4. 未跑完整 48 题矩阵 / 80 引用专项 / 答案层评测 / gold 人工全量复核。
5. Git 大量未提交改动（本 bot 不 commit/push）。
6. R3 推断退出码事件：后续长任务必须强制 `exit_code_source=subprocess.returncode`。

### 时间预算（规划，不启动）

- K1-I：按桌面计划矩阵与单写入者规范另行授权后开工；先 plan-only 估时。
- K1-J / K1-K / 可选 K2：I 门禁与论文实验数据稳定后再排期。
