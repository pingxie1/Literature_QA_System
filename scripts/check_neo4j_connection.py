"""Neo4j 连接自检（只读，不写入任何数据）。

检查顺序：.env 配置读取 → neo4j 驱动 → 连通性 → ``MATCH (n) RETURN count(n)``。

用法：
    python scripts/check_neo4j_connection.py

退出码 0 表示全部通过，1 表示有检查未通过（输出里会给出对应处理建议）。
"""

from __future__ import annotations

import sys

from _bootstrap import ROOT  # noqa: F401


def main() -> int:
    # ---------- 1/4 配置 ----------
    try:
        from src.config.settings import load_config
    except ModuleNotFoundError as exc:
        print(f"[1/4] 读取配置失败：缺少 {exc.name}，先运行 python -m pip install -r requirements.txt")
        return 1

    try:
        config = load_config().neo4j
    except Exception as exc:  # noqa: BLE001
        print(f"[1/4] 读取配置失败：{exc}")
        return 1

    uri = config.uri or ""
    print(
        f"[1/4] 配置：uri={uri or '(空)'}  user={'已填' if config.user else '(空)'}  "
        f"password={'已填' if config.password else '(空)'}  database={config.database}  "
        f"dataset_id={config.dataset_id}  curated_dir={config.curated_dir}"
    )

    if not uri or uri.startswith("mock:"):
        print("      没有配置真实的 NEO4J_URI（当前程序会退回内存 Mock）。")
        print("      请在本项目根目录的 .env 里补上下面四行后重试：")
        print("        NEO4J_URI=bolt://localhost:7687")
        print("        NEO4J_USER=neo4j")
        print("        NEO4J_PASSWORD=<创建实例时设的密码>")
        print("        NEO4J_DATABASE=neo4j")
        return 1
    if not config.user or not config.password:
        print("      NEO4J_USER 或 NEO4J_PASSWORD 为空，请在 .env 里补全。")
        return 1

    # ---------- 2/4 驱动 ----------
    try:
        import neo4j
        from neo4j import GraphDatabase
        from neo4j.exceptions import AuthError, ServiceUnavailable
    except ModuleNotFoundError:
        print("[2/4] 未安装 neo4j 驱动。运行：python -m pip install \"neo4j>=5.14\"")
        return 1
    print(f"[2/4] 驱动：neo4j {neo4j.__version__}")

    # ---------- 3/4 连接 ----------
    try:
        driver = GraphDatabase.driver(uri, auth=(config.user, config.password))
    except Exception as exc:  # noqa: BLE001
        print(f"[3/4] URI 无法解析：{exc}")
        print("      本地 Desktop 实例请用 bolt://localhost:7687（不是 neo4j+s://）。")
        return 1

    try:
        driver.verify_connectivity()
        print("[3/4] 连接成功 ✓")
    except AuthError:
        driver.close()
        print("[3/4] 认证失败：用户名或密码不对。")
        print("      Desktop 本地实例的用户名固定为 neo4j；密码是创建实例时设的。")
        print("      忘记密码：Desktop 里先 Stop 实例 → 实例卡片 … 菜单 → Security → 重置密码。")
        return 1
    except ServiceUnavailable as exc:
        driver.close()
        print(f"[3/4] 连不上：{exc}")
        print("      检查：① 实例是否已 Start（状态 running）② 端口是否 7687")
        print("      ③ 把 URI 的 localhost 换成 127.0.0.1 再试一次")
        return 1
    except Exception as exc:  # noqa: BLE001
        driver.close()
        print(f"[3/4] 连接异常：{type(exc).__name__}: {exc}")
        return 1

    # ---------- 4/4 只读查询 ----------
    try:
        with driver.session(database=config.database) as session:
            count = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            print(f"[4/4] MATCH (n) RETURN count(n) → {count}")
            try:
                labels = session.run(
                    "CALL db.labels() YIELD label RETURN collect(label) AS labels"
                ).single()["labels"]
                print(f"      节点标签：{sorted(labels) if labels else '（无）'}")
                records = session.run(
                    "CALL dbms.components() YIELD name, versions, edition "
                    "RETURN name, versions[0] AS version, edition"
                ).data()
                if records:
                    info = records[0]
                    print(f"      服务端：{info['name']} {info['version']} ({info['edition']})")
            except Exception:  # noqa: BLE001
                print("      （补充信息查询失败，不影响上面的结论）")
    except Exception as exc:  # noqa: BLE001
        print(f"[4/4] 查询失败：{type(exc).__name__}: {exc}")
        print("      若提示 database 不存在：数据库名通常就是 neo4j（.env 里 NEO4J_DATABASE=neo4j）。")
        return 1
    finally:
        driver.close()

    print()
    if count == 0:
        print("全部通过：连接正常。库是空的（count = 0 属预期；导入图谱后应能看到 Paper 等节点）。")
    else:
        print(f"全部通过：连接正常，库中已有 {count} 个节点。")
    return 0


if __name__ == "__main__":
    sys.exit(main())