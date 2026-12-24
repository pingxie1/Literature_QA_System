# Neo4j 本地安装与连接验证教程（Windows · Desktop 2.3.3）

> 目标：装好 Desktop → 建本地实例并启动 → 装 neo4j Python 驱动 → 配 `.env` → 最小连接测试 + `MATCH (n) RETURN count(n)` 验证。
> 预计 15–25 分钟；本文所有验证都是只读的，不会往库里写数据。

## 0. 现在的状态（开始前对照）

本机已使用命令行实例 `litqa-local`，并隔离导入 `curated_v1`、`curated_v2` 与 `curated_v3` 三套数据集。当前 [config.yaml](../config.yaml) 默认指向 **`curated_v3`**（可通过 `.env` 覆盖回退）。下面第 1–7 节仍保留给新机器从零安装。已有环境先跑 `python scripts/check_neo4j_connection.py`，不要按“空库 count=0”判断 Curated 是否就绪；运行期还要核对 `dataset_id`、节点/关系计数和清单摘要。

| 项 | 现状 |
|---|---|
| 本机实例 | `E:\Neo4j\litqa-local`，Neo4j 2026.10.2 enterprise，Bolt `127.0.0.1:7687` |
| 默认数据集 | `dataset_id=curated_v3`（20 篇、2,443 逐篇实体、2,456 关系含 `DEFINED_AS`、278 全局概念、370 `INSTANCE_OF`，共 2,721 节点 / 2,826 边） |
| 历史隔离数据集 | `curated_v2`（20 篇、2,441 实体 / 2,454 关系，7 类关系）；`curated_v1`（81 Paper / 71 CITES，K1 冻结基线） |
| `.env` | 需配置 `NEO4J_URI` / `NEO4J_USER` / `NEO4J_PASSWORD` / `NEO4J_DATABASE`；可选 `NEO4J_DATASET_ID` / `NEO4J_CURATED_DIR` 覆盖默认版本；`.env` 不入库 |
| `config.yaml` | `neo4j.uri: null`、`neo4j.database: neo4j`、`neo4j.dataset_id: curated_v3`、`neo4j.curated_dir: data/graph/curated/v3`（`src/config/settings.py` 会用 `.env` 覆盖） |
| 驱动 | 项目环境已使用 neo4j 6.4.1；新环境仍需自行安装 |
| 启停 | `E:\Neo4j\litqa-local-start.bat` / `litqa-local-stop.bat`，详见第 8 节 |

---

## 1. 安装 Neo4j Desktop 2.3.3

### 1.1 运行安装程序

1. 双击 `E:\neo4j\neo4j-desktop-2.3.3-x64.exe`
2. 安装目录改成 **`E:\Neo4j\Desktop`**（纯英文、不带空格；不要装到中文路径）
3. 一路下一步装完，桌面/开始菜单会有 **Neo4j Desktop** 图标

命令行（静默）安装也可以，注意 `/D=` 必须是**最后一个参数且不加引号**：

```bat
E:\neo4j\neo4j-desktop-2.3.3-x64.exe /S /D=E:\Neo4j\Desktop
```

### 1.2 首次启动

- 首次打开可能要求**登录 Neo4j 账号并确认 Developer 许可**（Desktop 自带免费 Developer 版，限单人单机开发用，毕设够用），按界面提示走即可
- 如果之前设过 `NEO4J_DESKTOP_DATA_PATH` 环境变量，数据会放在那个路径；没设就是默认的 `C:\Users\Administrator\.Neo4jDesktop2\`

### 1.3（可选）把数据目录挪到 E 盘 —— 必须在第一次建实例之前

```powershell
setx NEO4J_DESKTOP_DATA_PATH "E:\Neo4j\data"
```

然后**重开 Desktop** 生效。⚠️ 已有实例不会迁移到新位置；没建实例之前设最省事。

---

## 2. 创建并启动本地实例

1. Desktop 左侧 **Instances** → **Create instance**（或首页 Get started）
2. **Instance name**：`litqa-local`（纯英文）
3. **Neo4j version**：选 **5.26 LTS** 或直接默认（最新）。Desktop 2.3 支持 5.1 及以上；**不是默认版本时 Desktop 要先联网下载资源**，网络慢就多用默认
4. **Username 固定是 `neo4j`，改不了**；**Password 自己设**，Neo4j 要求至少 8 位，建议纯字母数字（例如 `Litqa2026`），设完记下来
5. 点 **Create** → 实例卡片出现（新实例先标 New）→ 点 **Start** → 等状态变成 **Running**
6. 卡片上的 **… → Overview** 能看到 **Connection URI：`bolt://localhost:7687`**；也可以点 **Open** 进 Neo4j Browser（`http://localhost:7474`）

> Desktop 2 **同一时间只能跑一个本地实例**（都占 7687 端口）。如果电脑上还有 Desktop 1.x 的实例在跑，先 Stop 掉。

### 2.1 验证端口在监听

```powershell
netstat -ano | findstr 7687
```

应该看到类似 `TCP  127.0.0.1:7687  0.0.0.0:0  LISTENING  <PID>`（也可能显示 `[::1]:7687`，都正常）。

### 2.2 先在 Browser 里手工确认一遍（可选但推荐）

1. 浏览器打开 `http://localhost:7474`
2. Connect URL 填 `bolt://localhost:7687`，用户名 `neo4j` + 你设的密码
3. 执行：

```cypher
MATCH (n) RETURN count(n);
```

预期返回 **0** —— 新库是空的，返回 0 就说明连上了。

顺手看一眼服务端版本：

```cypher
CALL dbms.components() YIELD name, versions, edition RETURN name, versions[0], edition;
```

### 2.3（可选）给 Neo4j 手动设内存上限

你机器 32 GB，不设也能跑；设了更可控。在实例的 **… → Open → Instance folder** 里找 `conf\neo4j.conf`，加上：

```properties
server.memory.heap.initial_size=1g
server.memory.heap.max_size=1g
server.memory.pagecache.size=512m
```

改完 **Stop → Start** 重启实例生效。这点文献量（19 篇）1G 堆绰绰有余。

---

## 3. 安装 neo4j Python 驱动

在项目根目录开终端（VS Code：Terminal → New Terminal，确认当前目录在项目里）：

```bat
cd /d D:\毕设\Literature_QA_System
python --version
python -c "import dotenv, pydantic, yaml; print('项目依赖 ok')"
```

若上面报缺包，先补项目依赖：

```bat
python -m pip install -r requirements.txt
```

装驱动：

```bat
python -m pip install "neo4j>=5.14"
```

- 当前 PyPI 最新是 **neo4j 6.4.1**（要求 Python ≥ 3.10），你的 Python 3.10 / 3.13 都满足，直接装就行
- 国内慢可以加镜像：`python -m pip install "neo4j>=5.14" -i https://pypi.tuna.tsinghua.edu.cn/simple`

验证：

```bat
python -c "import neo4j; print('neo4j driver', neo4j.__version__)"
```

> 用 `python -m pip` 而不是裸 `pip`，能保证"装到的就是待会儿跑的那个 Python"。如果后面跑脚本还报 `No module named 'neo4j'`，多半是装到了另一个 Python 上。
>
> 可选：把 `requirements.txt` 里的 `# neo4j>=5.14` 去掉前面的 `#`，让依赖留痕（那行原本注释着"可选运行依赖：mock 测试不需要"）。

---

## 4. 配置 `.env`（绝不提交密钥）

### 4.1 追加四行

打开 `D:\毕设\Literature_QA_System\.env`（已有的 `LLM_API_KEY` 等三行不要动），在末尾追加：

```dotenv
# Neo4j 本地 Desktop 实例
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=你设的密码
NEO4J_DATABASE=neo4j
```

### 4.2 要点

- 变量名是 **`NEO4J_USER`**（`src/config/settings.py` 读的是这个；Aura 导出的 TXT 里写的是 `NEO4J_USERNAME`，别照抄错名）
- 等号两边**不要空格**，值**不要加引号**
- 密码建议**纯字母数字**——避免 `#`、空格、`$` 之类让 `.env` 解析出岔子
- **不要写进 `config.yaml`**：那里 `neo4j.uri` 留 `null` 就行，敏感信息只放 `.env`
- `.env` 已在 `.gitignore` 第 1 行 → `git status` 里看不到它；**永远不要 `git add -f .env`**，也别把它传到 GitHub / 群里 / 答辩材料里
- 将来若想切到 Aura 云实例：换成 Aura 的 `neo4j+s://9e44f44c.databases.neo4j.io` + 用户/库名 `9e44f44c`；两套不要同时留着

### 4.3 确认配置已被读到（只测"配置项在不在"，不连库）

```bat
python scripts/check_readiness.py
```

输出里 `neo4j` 段应为 `uri_configured: true`、`credentials_configured: true`。这个脚本自己注明 `connectivity not tested`，所以还要做下一步的连接测试。

---

## 5. 最小连接测试 + count 验证

### 5.1 三步最小测试（不依赖项目代码）

```python
from neo4j import GraphDatabase

driver = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", "你设的密码"))
driver.verify_connectivity()          # 握手 + 认证；失败会抛异常

with driver.session() as s:
    print(s.run("MATCH (n) RETURN count(n) AS c").single()["c"])

driver.close()
```

存成 `check_min.py` 跑，或直接 `python -c`。预期打印 `0`。

### 5.2 用项目自己的配置入口（更接近正式接库）

在项目根目录跑（`python` 里粘贴）：

```python
from neo4j import GraphDatabase
from src.config.settings import load_config

cfg = load_config().neo4j
print(cfg.uri, cfg.database)                      # 确认 .env 读到了

driver = GraphDatabase.driver(cfg.uri, auth=(cfg.user, cfg.password))
driver.verify_connectivity()
with driver.session(database=cfg.database) as s:
    print(s.run("MATCH (n) RETURN count(n) AS c").single()["c"])
driver.close()
```

### 5.3 现成脚本（推荐）

仓库里已加好 `scripts/check_neo4j_connection.py`，一条命令走完 4 步（配置 → 驱动 → 连接 → count）：

```bat
python scripts/check_neo4j_connection.py
```

通过时输出类似：

```
[1/4] 配置：uri=bolt://localhost:7687  user=已填  password=已填  database=neo4j
[2/4] 驱动：neo4j 6.4.1
[3/4] 连接成功 ✓
[4/4] MATCH (n) RETURN count(n) → 0
      节点标签：（无）
      服务端：Neo4j Kernel 5.26.x (community)

全部通过：连接正常。库是空的（count = 0 属预期；导入图谱后应能看到 Paper 等节点）。
```

退出码 `0` 即通过（cmd 里 `echo %ERRORLEVEL%`，PowerShell 里 `$LASTEXITCODE`）。失败时会给出具体原因和处理建议。

---

## 6. 常见报错对照表

| 现象 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: No module named 'neo4j'` | 驱动没装，或装到了另一个 Python | 在项目目录用同一个 `python -m pip install "neo4j>=5.14"`，再用 `python -c "import neo4j"` 复查 |
| `AuthError` / 认证失败 | 密码或用户名不对 | 用户名固定 `neo4j`；Stop 实例 → 卡片 **… → Security** → 重置密码 |
| `ServiceUnavailable` / `Connection refused` | 实例没启动 / 端口不对 / 解析问题 | 确认实例 Running；用 `netstat -ano \| findstr 7687` 看端口；把 URI 的 `localhost` 换成 `127.0.0.1` 再试 |
| `SSL` / `Bolt` 握手类错误 | 本地实例用了 `neo4j+s://`（TLS） | **本地用 `bolt://localhost:7687`**；只有 Aura 才用 `neo4j+s://` |
| `Database not found: xxx` | `NEO4J_DATABASE` 填错 | 本地默认库名就是 `neo4j`，填 `neo4j` |
| `check_readiness` 里 `uri_configured: false` | `.env` 不在项目根目录、变量名写错、等号后有空格 | 核对文件名 `.env`、变量 `NEO4J_URI` |
| 启动实例失败 | 端口被占 / 内存不足 | 看 **… → Open → neo4j.log**；关掉占 7687 的旧实例，或调小堆 |
| 运行脚本 `python-dotenv` 缺失提示 | 项目基础依赖没装 | `python -m pip install -r requirements.txt` |

---

## 7. 通过之后：还差什么才能算"接库完成"

`check_neo4j_connection.py` 通过只说明 **环境通了**，项目代码目前还没切到真库：

1. `scripts/build_knowledge_graph.py`、`scripts/import_shadow_graph_mock.py`、`src/pipeline/qa_pipeline.py` 里 `Neo4jClient(uri="mock://...")` 都是**写死内存 Mock** 的，还没有真导入入口
2. `src/knowledge_graph/neo4j_client.py` 接真库前有两处要适配：
   - `neighbors()` 的 `MATCH path = (start)-[*1..$max_hops]-(other)` —— Cypher **不支持把跳数写成参数**，真库会报语法错误（hops 已钳 1–3，直接拼进字符串或换 APOC 即可）
   - 真实驱动返回 `relationships(path)` 的结构，与 `graph_search()` 期望的扁平 `relation_id / evidence` 字段不一致，会 KeyError
3. Aura 免费实例 72 小时无活动自动暂停、暂停超 30 天会被删；本地实例则要记得 Stop/Start

也就是说：先别急着宣称"已接库"。把上面 1–2 的改动做了、真导入一遍 19 篇图谱、再用 `MATCH (n) RETURN count(n)` 看到节点数增长，才算闭环。

---

## 附：Desktop 本地与 Aura 云二选一

| | Desktop 本地实例（本教程） | Aura Free 云实例（E:\neo4j 里的 TXT） |
|---|---|---|
| URI | `bolt://localhost:7687` | `neo4j+s://9e44f44c.databases.neo4j.io` |
| 用户名 / 库名 | `neo4j` / `neo4j` | `9e44f44c` / `9e44f44c` |
| 网络 | 离线可用，答辩稳 | 要联网，延迟稍高 |
| 休眠 | 你自己 Start | 72h 无活动自动暂停；暂停超 30 天删除 |
| 额度 | 本机资源（32 GB 足够） | 20 万节点 / 40 万关系 |

两套不能同时占同一个 `.env`；想切换时改动那 4 行即可。

---

## 8. 本次实际做法（方案 B：命令行实例，2026-12-18 完成）

因为 Desktop 界面无法脚本化，实例是**用 Desktop 缓存的 Neo4j 2026.10.2 直接建的命令行实例**，不在 Desktop 的 Instances 列表里：

| 项 | 实际值 |
|---|---|
| 实例目录 | `E:\Neo4j\litqa-local`（从缓存复制的 Enterprise 2026.10.2，Java 用 Desktop 缓存的 zulu25） |
| 监听地址 | 只监听本机回环：`127.0.0.1:7687`（Bolt）/ `127.0.0.1:7474`（HTTP） |
| 内存上限 | heap 1g、pagecache 512m、事务内存默认（已写进 `conf/neo4j.conf` 末尾） |
| 启动 | 双击 `E:\Neo4j\litqa-local-start.bat`（会开一个控制台窗口，保持开着） |
| 停止 | 双击 `E:\Neo4j\litqa-local-stop.bat`（结束监听 7687 的进程） |
| Python 驱动 | 装在 `E:\anaconda\python.exe`（项目当前环境）：neo4j 6.4.1 |
| `.env` | 已写入 `NEO4J_URI=bolt://localhost:7687`、`NEO4J_USER=neo4j`、`NEO4J_PASSWORD`（见 .env）、`NEO4J_DATABASE=neo4j` |

注意：

- 启动脚本里设置了 `JAVA_HOME`（Desktop 缓存的 zulu25）和 `NEO4J_ACCEPT_LICENSE_AGREEMENT=yes`（Desktop 自己启动 DBMS 时也会设这个变量）
- 这个实例**已占用 7687 端口**；如果想改用 Desktop 界面里 Create instance 的实例，先跑 `litqa-local-stop.bat` 再在 Desktop 里 Start，两者不要同时开
- 验证命令：`E:\anaconda\python.exe scripts/check_neo4j_connection.py`。空库时 `count(n)` 为 0；导入 Curated v1 之后节点数不再是 0，须同时核对 `dataset_id=curated_v1`

内容由AI生成

---
AIGC:
  Label: "1"
  ContentProducer: 001191340100MA8QP9WJ5400000
  ProduceID: d8815146-eefd-47b4-8911-34fbce5fffb6:eb60c98c-2e84-4813-8d17-121c873df14c
  ReservedCode1: ""
  ContentPropagator: 001191340100MA8QP9WJ5400000
  PropagateID: d8815146-eefd-47b4-8911-34fbce5fffb6:eb60c98c-2e84-4813-8d17-121c873df14c
  ReservedCode2: ""
---

## Curated v1 / v2 / v3 导入与只读复验

项目专用实例建议使用 `E:\Neo4j\litqa-local`。三套数据集以 `dataset_id` 命名空间隔离共存，互不覆盖：

```powershell
# 只读复验（推荐优先运行）
python -X utf8 scripts/import_curated_graph.py --version v3 --verify-only
python -X utf8 scripts/import_curated_graph.py --version v2 --verify-only
python -X utf8 scripts/import_curated_graph.py --version v1 --verify-only

# 首次导入新版本时按 dry-run → execute → verify-only 顺序执行
python -X utf8 scripts/import_curated_graph.py --version v3 --dry-run
python -X utf8 scripts/import_curated_graph.py --version v3 --execute
python -X utf8 scripts/import_curated_graph.py --version v3 --verify-only
```

当前线上默认指向 `dataset_id=curated_v3`（`data/graph/curated/v3`）。导入与验收经过见 [KG_EXTRACTION_V3_REPORT.md](KG_EXTRACTION_V3_REPORT.md)、[DEFINITION_CHANNEL_REPORT.md](DEFINITION_CHANNEL_REPORT.md) 与 [OPTIMIZATION_HISTORY.md](OPTIMIZATION_HISTORY.md)。检查节点总数不能代替运行期对 `dataset_id`、计数和清单摘要的验证。
