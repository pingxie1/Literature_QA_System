"""Neo4j 适配器。

未配置 ``bolt`` 地址时使用进程内 Mock，方便在不连接正式数据库时测试导入和查询。
标签与关系类型只允许白名单值进入查询字符串，其余值一律参数化。
"""

from __future__ import annotations

from typing import Any

from src.exceptions import ConfigError, DependencyError, GraphQueryError
from src.schemas.entity import ENTITY_TYPES, Entity
from src.schemas.relation import RELATION_TYPES, Relation

_FORBIDDEN_QUERY_FRAGMENTS = (" detach delete ", " drop ", " load csv ")


class Neo4jClient:
    """连接、执行和关闭。Mock 模式不需要 neo4j 驱动。"""

    def __init__(
        self,
        uri: str | None = None,
        user: str | None = None,
        password: str | None = None,
        database: str = "neo4j",
    ) -> None:
        self.uri = uri
        self.user = user
        self.password = password
        self.database = database
        self._driver: Any = None
        self._mock = not uri or uri.startswith("mock:")
        self._entities: dict[str, Entity] = {}
        self._relations: dict[str, Relation] = {}
        self._connected = False

    def connect(self) -> None:
        """建立连接。Mock 模式只切换状态，不访问网络。"""

        if self._mock:
            self._connected = True
            return
        if not self.user or not self.password:
            raise ConfigError("Neo4j 用户名或密码未配置，已拒绝连接。")
        try:
            from neo4j import GraphDatabase
        except ImportError as exc:
            raise DependencyError("未安装 neo4j 驱动。当前阶段不连接正式数据库。") from exc
        self._driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))
        self._driver.verify_connectivity()
        self._connected = True

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None
        self._connected = False

    def execute_query(self, query: str, parameters: dict | None = None) -> list[dict]:
        """执行查询。Mock 模式只接受本模块生成的白名单语句。"""

        if not self._connected:
            raise GraphQueryError("尚未连接。请先调用 connect()。")
        self._guard_query(query)
        params = parameters or {}
        if self._mock:
            return self._execute_mock(query, params)
        assert self._driver is not None
        with self._driver.session(database=self.database) as session:
            result = session.run(query, params)
            return [record.data() for record in result]

    def merge_entity(self, entity: Entity) -> str:
        """按 ``entity_id`` 合并节点。不会按名称查找或合并其他节点。"""

        label = _require_label(entity.entity_type.value)
        query = (
            f"MERGE (n:{label} {{entity_id: $entity_id}}) "
            "SET n.canonical_name = $canonical_name, n.aliases = $aliases "
            "RETURN n.entity_id AS entity_id"
        )
        rows = self.execute_query(
            query,
            {
                "entity_id": entity.entity_id,
                "canonical_name": entity.canonical_name,
                "aliases": list(entity.aliases),
            },
        )
        return str(rows[0]["entity_id"])

    def merge_relation(self, relation: Relation) -> str:
        """按 ``relation_id`` 合并关系。已有且证据不同的记录由上层拒绝，这里不覆盖。"""

        rel_type = _require_relation(relation.relation_type.value)
        query = (
            "MATCH (source {entity_id: $source_id}) "
            "MATCH (target {entity_id: $target_id}) "
            f"MERGE (source)-[r:{rel_type} {{relation_id: $relation_id}}]->(target) "
            "SET r.evidence = $evidence, r.paper_id = $paper_id, "
            "r.section = $section, r.page = $page "
            "RETURN r.relation_id AS relation_id"
        )
        rows = self.execute_query(
            query,
            {
                "source_id": relation.source_id,
                "target_id": relation.target_id,
                "relation_id": relation.relation_id,
                "evidence": relation.evidence,
                "paper_id": relation.paper_id,
                "section": relation.section,
                "page": relation.page,
            },
        )
        if not rows:
            raise GraphQueryError(
                f"关系端点不存在，已拒绝写入: {relation.source_id} -> {relation.target_id}"
            )
        return str(rows[0]["relation_id"])

    def get_entity(self, entity_id: str) -> Entity | None:
        rows = self.execute_query(
            "MATCH (n {entity_id: $entity_id}) "
            "RETURN n.entity_id AS entity_id, n.entity_type AS entity_type, "
            "n.canonical_name AS canonical_name, n.aliases AS aliases LIMIT 1",
            {"entity_id": entity_id},
        )
        if not rows:
            return None
        row = rows[0]
        return Entity.model_validate(row)

    def get_relation(self, relation_id: str) -> Relation | None:
        rows = self.execute_query(
            "MATCH ()-[r {relation_id: $relation_id}]->() "
            "RETURN r.relation_id AS relation_id, r.source_id AS source_id, "
            "r.target_id AS target_id, r.relation_type AS relation_type, "
            "r.evidence AS evidence, r.paper_id AS paper_id, "
            "r.section AS section, r.page AS page LIMIT 1",
            {"relation_id": relation_id},
        )
        if not rows:
            return None
        return Relation.model_validate(rows[0])

    def relation_count(self) -> int | None:
        """当前已装载的关系条数。``None`` 表示无法统计（非 Mock 且未实现计数）。"""

        if not self._connected:
            return None
        if self._mock:
            return len(self._relations)
        return None

    def neighbors(self, entity_ids: list[str], max_hops: int = 2, limit: int = 5) -> list[dict]:
        """从一组实体出发收集限定跳数内的关系。跳数被限制在 1 到 3。"""


        hops = min(max(int(max_hops), 1), 3)
        rows = self.execute_query(
            "MATCH path = (start)-[*1..$max_hops]-(other) "
            "WHERE start.entity_id IN $entity_ids "
            "RETURN relationships(path) AS rels LIMIT $limit",
            {"entity_ids": list(entity_ids), "max_hops": hops, "limit": int(limit) * 4},
        )
        # Mock 实现直接返回扁平关系；真实驱动返回的是另一种结构。
        # Stage 0 只保证 Mock。真实多跳查询在接入 Neo4j 后按同样的返回字段适配。
        if rows and "relation_id" in rows[0]:
            unique: dict[str, dict] = {}
            for row in rows:
                unique[str(row["relation_id"])] = row
            return list(unique.values())[:limit]
        return rows[:limit]

    def _guard_query(self, query: str) -> None:
        lowered = f" {query.lower()} "
        if any(fragment in lowered for fragment in _FORBIDDEN_QUERY_FRAGMENTS):
            raise GraphQueryError("查询包含被禁止的写库或装载语句。")
        if "$" not in query and "MATCH" not in query.upper() and "MERGE" not in query.upper():
            raise GraphQueryError("拒绝无法识别的查询。")

    def _execute_mock(self, query: str, parameters: dict) -> list[dict]:
        upper = query.upper()
        compact = upper.replace(" ", "")
        if "MERGE(N:" in compact and "ENTITY_ID" in compact:
            return self._mock_merge_entity(query, parameters)
        if "MERGE(SOURCE)-[R:" in compact:
            return self._mock_merge_relation(query, parameters)
        if "START.ENTITY_IDIN$ENTITY_IDS" in compact:
            return self._mock_neighbors(parameters)
        if "N.ENTITY_IDASENTITY_ID" in compact:
            entity = self._entities.get(str(parameters.get("entity_id")))
            if entity is None:
                return []
            return [
                {
                    "entity_id": entity.entity_id,
                    "entity_type": entity.entity_type.value,
                    "canonical_name": entity.canonical_name,
                    "aliases": list(entity.aliases),
                }
            ]
        if "R.RELATION_IDASRELATION_ID" in compact:
            relation = self._relations.get(str(parameters.get("relation_id")))
            if relation is None:
                return []
            return [_relation_row(relation)]
        raise GraphQueryError("Mock 客户端拒绝未登记的查询模板。请使用客户端方法，不要拼接 Cypher。")

    def _mock_merge_entity(self, query: str, parameters: dict) -> list[dict]:
        label = _label_from_query(query)
        entity = Entity(
            entity_id=str(parameters["entity_id"]),
            entity_type=label,
            canonical_name=str(parameters["canonical_name"]),
            aliases=list(parameters.get("aliases") or []),
        )
        self._entities[entity.entity_id] = entity
        return [{"entity_id": entity.entity_id}]

    def _mock_merge_relation(self, query: str, parameters: dict) -> list[dict]:
        if parameters["source_id"] not in self._entities or parameters["target_id"] not in self._entities:
            return []
        rel_type = _relation_from_query(query)
        relation = Relation(
            relation_id=str(parameters["relation_id"]),
            source_id=str(parameters["source_id"]),
            target_id=str(parameters["target_id"]),
            relation_type=rel_type,
            evidence=str(parameters["evidence"]),
            paper_id=str(parameters["paper_id"]),
            section=parameters.get("section"),
            page=parameters.get("page"),
        )
        self._relations[relation.relation_id] = relation
        return [{"relation_id": relation.relation_id}]

    def _mock_neighbors(self, parameters: dict) -> list[dict]:
        starts = set(parameters.get("entity_ids") or [])
        max_hops = int(parameters.get("max_hops") or 1)
        frontier = set(starts)
        seen_nodes = set(starts)
        collected: dict[str, dict] = {}
        for hop in range(1, max_hops + 1):
            next_frontier: set[str] = set()
            for relation in self._relations.values():
                if relation.source_id in frontier or relation.target_id in frontier:
                    if relation.relation_id not in collected:
                        row = _relation_view(relation, self._entities)
                        row["hops"] = hop
                        collected[relation.relation_id] = row
                    other = relation.target_id if relation.source_id in frontier else relation.source_id
                    if other not in seen_nodes:
                        next_frontier.add(other)
                        seen_nodes.add(other)
            frontier = next_frontier
            if not frontier:
                break
        return list(collected.values())


def _require_label(label: str) -> str:
    if label not in ENTITY_TYPES:
        raise GraphQueryError(f"实体类型不在白名单内: {label}")
    return label


def _require_relation(rel_type: str) -> str:
    if rel_type not in RELATION_TYPES:
        raise GraphQueryError(f"关系类型不在白名单内: {rel_type}")
    return rel_type


def _label_from_query(query: str) -> str:
    start = query.find("MERGE (n:")
    if start < 0:
        raise GraphQueryError("无法识别实体标签。")
    label = query[start + len("MERGE (n:") :].split(" ", 1)[0]
    return _require_label(label)


def _relation_from_query(query: str) -> str:
    marker = "MERGE (source)-[r:"
    start = query.find(marker)
    if start < 0:
        raise GraphQueryError("无法识别关系类型。")
    rel_type = query[start + len(marker) :].split(" ", 1)[0]
    return _require_relation(rel_type)


def _relation_row(relation: Relation) -> dict:
    return {
        "relation_id": relation.relation_id,
        "source_id": relation.source_id,
        "target_id": relation.target_id,
        "relation_type": relation.relation_type.value,
        "evidence": relation.evidence,
        "paper_id": relation.paper_id,
        "section": relation.section,
        "page": relation.page,
    }


def _relation_view(relation: Relation, entities: dict[str, Entity]) -> dict:
    row = _relation_row(relation)
    source = entities.get(relation.source_id)
    target = entities.get(relation.target_id)
    row["source_name"] = source.canonical_name if source else relation.source_id
    row["target_name"] = target.canonical_name if target else relation.target_id
    return row
