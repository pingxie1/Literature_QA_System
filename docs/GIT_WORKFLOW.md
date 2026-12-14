# 提交规范

适用于 `Literature_QA_System`（私有库 `pingxie1/Literature_QA_System`）。
单人毕设项目，不做 code review 流程，但**提交历史要能被复核者当证据读**：
每条提交都应说明「为什么改、改了什么、拿什么实测数字证明」。

## 1. 传输方式

**只走 SSH**（`git@github.com:pingxie1/Literature_QA_System.git`）。
本机 `github.com:443` 经代理返回 `502 Tunnel failed`、直连超时，HTTPS 推送必失败；
`github.com:22` 正常。凭据为 `~/.ssh/id_ed25519`（无口令），`git push` 免交互。

## 2. 提交信息格式

```
<type>(<scope>): <subject>

<body>

<footer>
```

- 第一行必填，`body` 与 `footer` 按需；
- 第一行**不超过 72 字符**（中文按 1 字符计），**不加句号**，不用 emoji；
- 一个提交只做一件事。功能改动不与无关格式化、无关重命名混在一起。

## 3. type

| type | 用途 |
| --- | --- |
| `feat` | 新增能力（一个阶段的实现落地点） |
| `fix` | 修缺陷。**必须写清原实现哪里错、错到什么程度** |
| `refactor` | 不改对外行为的重构；有行为变化就不许用这个 type |
| `test` | 只动测试（补断言、补用例） |
| `docs` | 只动文档 |
| `chore` | 构建脚本、依赖、配置、钩子等杂项 |
| `perf` | 只做性能优化，附前后数字 |
| `build` | 产物、构建链、版本化目录（如 `data/chunks/v3` 的生成脚本） |
| `revert` | 回滚某次提交，body 里写被回滚的 sha 与原因 |

不使用 `wip` / `update` / `fix bug` 这类无信息 type。半成品不入库，用 `git stash` 或临时分支。

## 4. scope

两种取值，二选一：

- **阶段号**：`s01` … `s25`（对应 `docs/IMPLEMENTATION_PLAN.md`），跨模块的阶段交付用它；
- **模块名**：`chunking` / `extraction` / `retrieval` / `kg` / `generation` / `pipeline` / `config` / `schemas` / `ui` / `scripts` / `tests` / `docs`，单点修复用它。

可省略 scope（如 `chore: 初始化仓库`），但**不要自造**新 scope。

## 5. subject

- 中文，动词开头，写「做了什么」而不是「改了哪些文件」；
- 具体到能被检索：写「数字引用支持 `[31-33]` 区间」而不是「完善引用解析」。

| 反例 | 正例 |
| --- | --- |
| `fix: 修复一些问题` | `fix(extraction): 参考文献标题误取出版方（5 篇系统性错）` |
| `feat: 更新检索` | `feat(retrieval): 索引侧过滤引用条目并回填父块` |
| `docs: 改文档` | `docs: 记录 S21 缓存键与失效规则` |

## 6. body

按需写，但**涉及行为变化时必须写**，包含三段：

1. **为什么**：原实现的问题或被要求的目标；
2. **怎么做**：关键取舍，以及与设计文档的差异（差异必须显式写出，不许静默偏离）；
3. **怎么证明**：实测数字。`pytest` 总数、IoU、错误率、条数、耗时等。

硬性要求：

- 不许写「优化了性能」「提升稳定性」这类无数值的结论；
- 不许写与代码不符的结论（FIX-10：宁可标注「未解决」，也不静默粉饰）；
- 多条用 `- ` 列表，每条一行讲完。

## 7. footer

| 键 | 何时写 | 例 |
| --- | --- | --- |
| `Refs:` | 有对应的阶段号 / 设计条款 / 缺陷编号 | `Refs: S22`、`Refs: FIX-4, D-3` |
| `Tests:` | 提交时的全量测试结果 | `Tests: 339 passed, 0 failed` |
| `Breaks:` | 有对外契约或产物格式变化 | `Breaks: AnswerResult 新增 runtime 字段（可选）` |
| `Baseline:` | 涉及产物指纹 / 基线文件变更 | `Baseline: cdd58eab… 未变` |

## 8. 什么时候提交

- **每个阶段验收通过后立刻提交**（`docs/IMPLEMENTATION_PLAN.md` 的 S 编号即天然分界）；
- 提交前必须跑过对应测试，全量测试通过才允许 `Tests: … passed`；
- 实验数字未复核完不提交结论性内容；
- 长任务中途需要留存，用 `git stash` 或 `exp/<主题>` 分支，不用 `wip` 提交污染 main。

## 9. 分支与标签

- `main` **只承载验收通过的状态**，单人项目直推，但推送前先本地跑测试；
- 有风险的改造（如重写切块、换 embedding）走 `exp/<主题>` 分支，验收后再合并；
- 里程碑打附注标签，命名 `v0.<阶段号>-s<NN>`：

```bash
git tag -a v0.21-s21 -m "S21 完成：LLM 通道 + 缓存；339 passed"
git push origin v0.21-s21
```

- **已推送的提交不改写**：不 `--amend`、不 `push --force` 到 `main`。改错了就追加一个 `fix` 提交。

## 10. 禁止入库的内容

`.gitignore` 已覆盖，此处点名，别用 `-f` 强加：

- `.env`（含 `LLM_API_KEY`）、任何密钥/令牌/口令；
- `data/raw/`、`data/chunks/`、`data/graph/`、`data/extraction/`、`data/metadata/` 下的语料与派生产物；
- `storage/vector_db/`、`storage/cache/`、`storage/logs/`；
- 单文件超过 5MB 的产物（当前仓库 0.76MB，要保持这个量级）；
- 本机绝对路径写进源码（`D:/毕设/...` 只允许出现在文档的数据来源说明里）。

提交前自检：

```bash
git status --porcelain
git diff --cached --name-only | grep -E "^\.env$|^data/(raw|chunks|graph|extraction)/|^storage/" && echo "✗ 有不该提交的文件"
```

## 11. 格式校验（钩子）

`.githooks/commit-msg` 校验 type / scope 形式、subject 长度与结尾句号。
首次克隆后启用一次：

```bash
git config core.hooksPath .githooks
```

钩子只做格式检查，**不检查 body 内容质量**——数字是否真实仍靠人（也就是你）核对。
特殊场景需绕过时用 `git commit --no-verify`，并在同一条提交说明里写明绕过原因。

## 12. 标准流程

```bash
git status                      # 确认改动范围
E:/anaconda/python.exe -m pytest -q   # 全量测试
git add -A
git diff --cached --name-only   # 再过一眼文件清单
git commit -m "feat(s22): 批量试跑支持按篇续跑" -m "为什么：…" -m "Refs: S22
Tests: 339 passed"
git push
```

## 13. 示例

```
fix(cites): 数字引用按编号而非位置映射

原实现把 [31] 当作「第 31 个引用标记」而非参考文献第 31 条，
导致 6 篇论文 CITES 恒为 0（占 32%），且部分边指向出版方而非标题。

- 新增 number_index，按参考文献序号匹配；
- 标题取双候选并加出版方特征判据（PURE_PUBLICATION）。

实测 CITES 400 → 1654，0 篇为 0，标题可疑 0/1774，P001 IoU 1.00。

Refs: S17.5
Tests: 257 passed, 0 failed
```

```
feat(s19): 检索结果附带父块上下文

子块仍是唯一引用单位，父块只补语境（FIX-4 / D-3）。

- vector/bm25 检索把 parent_id 带进 metadata（此前在出口被丢掉）；
- 同父块只渲染一份上下文，无父块时整段不输出。

实测 75 命中 / 70 份上下文，提示词 3.8–4.0×；top_k 不降额。

Refs: S19, FIX-4, D-3
Tests: 273 passed, 0 failed
```
