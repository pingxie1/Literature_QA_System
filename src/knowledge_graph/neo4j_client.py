"""Neo4j 适配器。

未配置 ``bolt`` 地址时使用进程内 Mock，方便在不连接正式数据库时测试导入和查询。
标签与关系类型只允许白名单值进入查询字符串，其余值一律参数化。

真实模式下支持 ``dataset_id`` 命名空间隔离（Curated v1 使用 curated_v1）。
"""

from __future__ import annotations

from typing import Any

from src.exceptions import ConfigError, DependencyError, GraphQueryError
from src.knowledge_graph.curated_import import is_projected_dataset, supports_defined_as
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
        dataset_id: str | None = None,
        connection_timeout: float | None = None,
    ) -> None:
        self.uri = uri
        self.user = user
        self.password = password
        self.database = database
        self.dataset_id = dataset_id
        self.connection_timeout = connection_timeout
        self._driver: Any = None
        self._mock = not uri or str(uri).startswith("mock:")
        self.v2_nodes = {}
        self.v2_edges = {}
        self._entities: dict[str, Entity] = {}
        self._relations: dict[str, Relation] = {}
        self._entity_meta: dict[str, dict[str, Any]] = {}
        self._relation_meta: dict[str, dict[str, Any]] = {}
        self._connected = False
        self.partial_load = False
        self.dataset_verified = False
        self.last_error: str | None = None

    @property
    def is_mock(self) -> bool:
        return self._mock

    @property
    def connected(self) -> bool:
        return self._connected

    def connect(self) -> None:
        """建立连接。Mock 模式只切换状态，不访问网络。"""

        self.last_error = None
        if self._mock:
            self._connected = True
            return
        if not self.user or not self.password:
            raise ConfigError("Neo4j 用户名或密码未配置，已拒绝连接。")
        try:
            from neo4j import GraphDatabase
        except ImportError as exc:
            raise DependencyError("未安装 neo4j 驱动。当前阶段不连接正式数据库。") from exc
        try:
            options = {}
            if self.connection_timeout is not None:
                options.update(connection_timeout=self.connection_timeout,
                               connection_acquisition_timeout=self.connection_timeout)
            self._driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password), **options)
            self._driver.verify_connectivity()
            self._connected = True
        except Exception as exc:  # noqa: BLE001
            self._connected = False
            self.last_error = f"{type(exc).__name__}: 连接失败"
            if self._driver is not None:
                try:
                    self._driver.close()
                except Exception:  # noqa: BLE001
                    pass
                self._driver = None
            raise GraphQueryError(self.last_error) from exc

    def close(self) -> None:
        driver, self._driver = self._driver, None
        self._connected = False
        self.dataset_verified = False
        if driver is not None:
            driver.close()

    def reconnect(self) -> None:
        """丢弃失效连接池。调用方必须重新验证数据集后才能恢复检索。"""
        if self.is_mock:
            raise GraphQueryError("离线图谱不支持自动重连。")
        try:
            self.close()
        except Exception:
            # 旧驱动已从客户端分离，关闭错误不阻止重建连接。
            pass
        self.partial_load = False
        self.connect()

    def execute_query(self, query: str, parameters: dict | None = None) -> list[dict]:
        """执行查询。Mock 模式只接受本模块生成的白名单语句。"""

        if not self._connected:
            raise GraphQueryError("尚未连接。请先调用 connect()。")
        self._guard_query(query)
        params = parameters or {}
        if self._mock:
            return self._execute_mock(query, params)
        assert self._driver is not None
        try:
            with self._driver.session(database=self.database) as session:
                result = session.run(query, params)
                return [record.data() for record in result]
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{type(exc).__name__}: 查询失败"
            raise GraphQueryError(self.last_error) from exc

    def execute_write(self, work) -> Any:
        """在真实驱动上执行写事务；Mock 下直接调用 work(FakeTx)。"""

        if not self._connected:
            raise GraphQueryError("尚未连接。请先调用 connect()。")
        if self._mock:
            return work(_MockTx(self))
        assert self._driver is not None
        try:
            with self._driver.session(database=self.database) as session:
                return session.execute_write(work)
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{type(exc).__name__}: 写事务失败"
            raise GraphQueryError(self.last_error) from exc

    def ensure_curated_constraints(self) -> None:
        """为 Curated 数据集创建兼容约束（幂等）。"""

        statements = [
            (
                "CREATE CONSTRAINT curated_paper_dataset_entity IF NOT EXISTS "
                "FOR (n:Paper) REQUIRE (n.dataset_id, n.entity_id) IS UNIQUE"
            ),
            (
                "CREATE CONSTRAINT curated_cites_dataset_relation IF NOT EXISTS "
                "FOR ()-[r:CITES]-() REQUIRE (r.dataset_id, r.relation_id) IS UNIQUE"
            ),
        ]
        for query in statements:
            self.execute_query(query, {})

    def merge_entity(self, entity: Entity, *, props: dict[str, Any] | None = None) -> str:
        """按 entity_id（及可选 dataset_id）合并节点。不会按名称查找或合并其他节点。"""

        label = _require_label(entity.entity_type.value)
        extra = dict(props or {})
        dataset_id = extra.pop("dataset_id", self.dataset_id)
        if dataset_id:
            query = (
                f"MERGE (n:{label} {{dataset_id: $dataset_id, entity_id: $entity_id}}) "
                "SET n.canonical_name = $canonical_name, n.aliases = $aliases, "
                "n.entity_type = $entity_type, "
                "n.original_canonical_name = $original_canonical_name, "
                "n.description = $description, n.paper_id = $paper_id, "
                "n.name_resolved = $name_resolved, "
                "n.name_resolution_review_keys_json = $name_resolution_review_keys_json, "
                "n.external_json = $external_json, n.evidence_json = $evidence_json, "
                "n.dataset_version = $dataset_version, n.manifest_sha256 = $manifest_sha256 "
                "RETURN n.entity_id AS entity_id"
            )
            rows = self.execute_query(
                query,
                {
                    "dataset_id": dataset_id,
                    "entity_id": entity.entity_id,
                    "canonical_name": entity.canonical_name,
                    "aliases": list(entity.aliases),
                    "entity_type": entity.entity_type.value,
                    "original_canonical_name": extra.get("original_canonical_name"),
                    "description": extra.get("description"),
                    "paper_id": extra.get("paper_id"),
                    "name_resolved": extra.get("name_resolved"),
                    "name_resolution_review_keys_json": extra.get(
                        "name_resolution_review_keys_json"
                    ),
                    "external_json": extra.get("external_json"),
                    "evidence_json": extra.get("evidence_json"),
                    "dataset_version": extra.get("dataset_version"),
                    "manifest_sha256": extra.get("manifest_sha256"),
                },
            )
        else:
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

    def merge_relation(self, relation: Relation, *, props: dict[str, Any] | None = None) -> str:
        """按 relation_id（及可选 dataset_id）合并关系。"""

        rel_type = _require_relation(relation.relation_type.value)
        extra = dict(props or {})
        dataset_id = extra.pop("dataset_id", self.dataset_id)
        if dataset_id:
            query = (
                "MATCH (source {dataset_id: $dataset_id, entity_id: $source_id}) "
                "MATCH (target {dataset_id: $dataset_id, entity_id: $target_id}) "
                f"MERGE (source)-[r:{rel_type} {{dataset_id: $dataset_id, relation_id: $relation_id}}]->(target) "
                "SET r.evidence = $evidence, r.paper_id = $paper_id, "
                "r.section = $section, r.page = $page, "
                "r.source_id = $source_id, r.target_id = $target_id, "
                "r.relation_type = $relation_type, "
                "r.review_key = $review_key, r.shadow_path = $shadow_path, "
                "r.confidence = $confidence, r.target_resolved = $target_resolved, "
                "r.human_decision = $human_decision, r.reviewer = $reviewer, "
                "r.reviewed_at = $reviewed_at, r.evidence_json = $evidence_json, "
                "r.dataset_version = $dataset_version, r.manifest_sha256 = $manifest_sha256 "
                "RETURN r.relation_id AS relation_id"
            )
            rows = self.execute_query(
                query,
                {
                    "dataset_id": dataset_id,
                    "source_id": relation.source_id,
                    "target_id": relation.target_id,
                    "relation_id": relation.relation_id,
                    "evidence": relation.evidence,
                    "paper_id": relation.paper_id,
                    "section": relation.section,
                    "page": relation.page,
                    "relation_type": relation.relation_type.value,
                    "review_key": extra.get("review_key", relation.metadata.get("review_key")),
                    "shadow_path": extra.get("shadow_path", relation.metadata.get("shadow_path")),
                    "confidence": extra.get("confidence", relation.metadata.get("confidence")),
                    "target_resolved": extra.get(
                        "target_resolved", relation.metadata.get("target_resolved")
                    ),
                    "human_decision": extra.get(
                        "human_decision", relation.metadata.get("human_decision")
                    ),
                    "reviewer": extra.get("reviewer", relation.metadata.get("reviewer")),
                    "reviewed_at": extra.get("reviewed_at", relation.metadata.get("reviewed_at")),
                    "evidence_json": extra.get(
                        "evidence_json", relation.metadata.get("evidence_json")
                    ),
                    "dataset_version": extra.get("dataset_version"),
                    "manifest_sha256": extra.get("manifest_sha256"),
                },
            )
        else:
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
        if self.dataset_id:
            rows = self.execute_query(
                "MATCH (n {dataset_id: $dataset_id, entity_id: $entity_id}) "
                "RETURN n.entity_id AS entity_id, coalesce(n.entity_type, 'Paper') AS entity_type, "
                "n.canonical_name AS canonical_name, n.aliases AS aliases LIMIT 1",
                {"dataset_id": self.dataset_id, "entity_id": entity_id},
            )
        else:
            rows = self.execute_query(
                "MATCH (n {entity_id: $entity_id}) "
                "RETURN n.entity_id AS entity_id, n.entity_type AS entity_type, "
                "n.canonical_name AS canonical_name, n.aliases AS aliases LIMIT 1",
                {"entity_id": entity_id},
            )
        if not rows:
            return None
        row = rows[0]
        if row.get("entity_type") is None:
            row = {**row, "entity_type": "Paper"}
        return Entity.model_validate(row)

    def get_relation(self, relation_id: str) -> Relation | None:
        if self.dataset_id:
            rows = self.execute_query(
                "MATCH ()-[r {dataset_id: $dataset_id, relation_id: $relation_id}]->() "
                "RETURN r.relation_id AS relation_id, "
                "coalesce(r.source_id, startNode(r).entity_id) AS source_id, "
                "coalesce(r.target_id, endNode(r).entity_id) AS target_id, "
                "coalesce(r.relation_type, type(r)) AS relation_type, "
                "r.evidence AS evidence, r.paper_id AS paper_id, "
                "r.section AS section, r.page AS page, "
                "r.review_key AS review_key, r.evidence_json AS evidence_json LIMIT 1",
                {"dataset_id": self.dataset_id, "relation_id": relation_id},
            )
        else:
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
        row = dict(rows[0])
        metadata = {}
        if row.get("review_key") is not None:
            metadata["review_key"] = row.pop("review_key")
        else:
            row.pop("review_key", None)
        if row.get("evidence_json") is not None:
            metadata["evidence_json"] = row.pop("evidence_json")
        else:
            row.pop("evidence_json", None)
        if self.dataset_id and row.get("relation_type") is None:
            row["relation_type"] = "CITES"
        relation = Relation.model_validate(row)
        if metadata:
            relation.metadata.update(metadata)
        return relation

    def relation_count(self) -> int | None:
        """当前数据集（或 Mock 全量）已装载的关系条数。None 表示无法统计。"""

        if not self._connected:
            return None
        if self._mock:
            if not self.dataset_id:
                return len(self._relations)
            return sum(
                1
                for rid in self._relations
                if self._relation_meta.get(rid, {}).get("dataset_id") in (None, self.dataset_id)
            )
        try:
            if self.dataset_id:
                rows = self.execute_query(
                    "MATCH ()-[r]->() WHERE r.dataset_id = $dataset_id "
                    "RETURN count(r) AS count",
                    {"dataset_id": self.dataset_id},
                )
            else:
                rows = self.execute_query("MATCH ()-[r]->() RETURN count(r) AS count", {})
            return int(rows[0]["count"])
        except GraphQueryError:
            return None

    def entity_count(self) -> int | None:
        if not self._connected:
            return None
        if self._mock:
            if not self.dataset_id:
                return len(self._entities)
            return sum(
                1
                for eid in self._entities
                if self._entity_meta.get(eid, {}).get("dataset_id") in (None, self.dataset_id)
            )
        try:
            if self.dataset_id:
                rows = self.execute_query(
                    "MATCH (n) WHERE n.dataset_id = $dataset_id RETURN count(n) AS count",
                    {"dataset_id": self.dataset_id},
                )
            else:
                rows = self.execute_query("MATCH (n) RETURN count(n) AS count", {})
            return int(rows[0]["count"])
        except GraphQueryError:
            return None

    def neighbors(
        self,
        entity_ids: list[str],
        max_hops: int = 2,
        limit: int = 5,
        *,
        direction: str = "outgoing",
    ) -> list[dict]:
        """从一组实体出发收集限定跳数内的关系。

        direction:
          - outgoing：沿真实边方向前进（CITES 出边），正式检索默认。
          - incoming：沿真实边反向遍历，但返回的 source/target 仍是存储边方向。
          - both：双向遍历并按 relation_id 去重。

        G3.1_DIRECTION_FIX
        """

        hops = min(max(int(max_hops), 1), 3)
        limit = max(int(limit), 0)
        direction = str(direction or "outgoing").strip().lower()
        if direction not in {"outgoing", "incoming", "both"}:
            raise ValueError(
                f"非法 direction={direction!r}，仅支持 outgoing/incoming/both"
            )
        if limit == 0 or not entity_ids:
            return []
        if self._mock:
            rows = self._mock_neighbors(
                {
                    "entity_ids": list(entity_ids),
                    "max_hops": hops,
                    "limit": limit * 4,
                    "direction": direction,
                }
            )
            return self._dedupe_neighbor_rows(rows, limit)

        if direction == "outgoing":
            pattern = f"(start)-[*1..{hops}]->(other)"
        elif direction == "incoming":
            pattern = f"(start)<-[*1..{hops}]-(other)"
        else:
            pattern = f"(start)-[*1..{hops}]-(other)"
        dataset_filter = ""
        params: dict[str, Any] = {"entity_ids": list(entity_ids), "limit": limit * 8}
        if self.dataset_id:
            dataset_filter = (
                "AND start.dataset_id = $dataset_id "
                "AND all(rel IN relationships(path) WHERE rel.dataset_id = $dataset_id) "
                "AND all(node IN nodes(path) WHERE node.dataset_id = $dataset_id) "
            )
            params["dataset_id"] = self.dataset_id
        # source/target 始终取存储边方向；page 用 properties() 避免缺属性告警。
        query = (
            f"MATCH path = {pattern} "
            "WHERE start.entity_id IN $entity_ids "
            f"{dataset_filter}"
            "WITH path, relationships(path) AS rels "
            "UNWIND range(0, size(rels)-1) AS idx "
            "WITH rels[idx] AS r, idx + 1 AS hops "
            "WITH r, hops, startNode(r) AS snode, endNode(r) AS enode, properties(r) AS rprops "
            "RETURN r.relation_id AS relation_id, "
            "coalesce(r.relation_type, type(r)) AS relation_type, "
            "coalesce(r.source_id, snode.entity_id) AS source_id, "
            "coalesce(r.target_id, enode.entity_id) AS target_id, "
            "snode.canonical_name AS source_name, "
            "enode.canonical_name AS target_name, "
            "r.paper_id AS paper_id, "
            "r.evidence AS evidence, "
            "r.section AS section, "
            "rprops['page'] AS page, "
            "rprops['review_key'] AS review_key, "
            "rprops['evidence_json'] AS evidence_json, "
            "hops AS hops "
            "ORDER BY hops ASC, r.relation_id ASC "
            "LIMIT $limit"
        )
        rows = self.execute_query(query, params)
        return self._dedupe_neighbor_rows(rows, limit)

    def verify_dataset_integrity(
        self,
        *,
        expected_entities: int,
        expected_relations: int,
        expected_manifest_sha256: str | None = None,
    ) -> dict[str, Any]:
        """检查目标数据集装载是否完整。不修改任何数据。"""

        result: dict[str, Any] = {
            "ok": False,
            "dataset_id": self.dataset_id,
            "entity_count": self.entity_count(),
            "relation_count": self.relation_count(),
            "expected_entities": expected_entities,
            "expected_relations": expected_relations,
            "dangling": None,
            "unauthorized_types": [],
            "manifest_ok": True,
            "partial": False,
            "reason": None,
        }
        if not self._connected:
            result["reason"] = "not_connected"
            self.dataset_verified = False
            return result
        ec = result["entity_count"]
        rc = result["relation_count"]
        if ec is None or rc is None:
            result["reason"] = "count_unavailable"
            self.dataset_verified = False
            return result
        if ec == 0 and rc == 0:
            result["reason"] = "empty"
            self.partial_load = False
            self.dataset_verified = False
            return result
        if self.dataset_id and not self._mock:
            dangling_rows = self.execute_query(
                "MATCH ()-[r]->() WHERE r.dataset_id = $dataset_id "
                "AND (NOT EXISTS { MATCH (s {dataset_id:$dataset_id, entity_id:coalesce(r.source_id, startNode(r).entity_id)}) } "
                "OR NOT EXISTS { MATCH (t {dataset_id:$dataset_id, entity_id:coalesce(r.target_id, endNode(r).entity_id)}) }) "
                "RETURN count(r) AS count",
                {"dataset_id": self.dataset_id},
            )
            result["dangling"] = int(dangling_rows[0]["count"])
            type_rows = self.execute_query(
                "MATCH ()-[r]->() WHERE r.dataset_id = $dataset_id "
                "AND type(r) <> 'CITES' RETURN DISTINCT type(r) AS t",
                {"dataset_id": self.dataset_id},
            )
            result["unauthorized_types"] = [row["t"] for row in type_rows]
            if expected_manifest_sha256:
                man_rows = self.execute_query(
                    "MATCH (n) WHERE n.dataset_id = $dataset_id "
                    "RETURN collect(DISTINCT n.manifest_sha256) AS hashes",
                    {"dataset_id": self.dataset_id},
                )
                hashes = [h for h in (man_rows[0]["hashes"] or []) if h]
                result["manifest_ok"] = hashes == [expected_manifest_sha256]
        if (
            ec == expected_entities
            and rc == expected_relations
            and (result["dangling"] in (None, 0))
            and not result["unauthorized_types"]
            and result["manifest_ok"]
        ):
            result["ok"] = True
            self.partial_load = False
            self.dataset_verified = True
            return result
        if ec > 0 or rc > 0:
            result["partial"] = True
            result["reason"] = "partial_or_mismatch"
            self.partial_load = True
            self.dataset_verified = False
            return result
        result["reason"] = "mismatch"
        self.dataset_verified = False
        return result

    def verify_dataset_detail(self, *, expected_manifest_sha256: str | None = None) -> dict[str, Any]:
        """昂贵的全量一致性检查。不要在每次检索路径调用。 G3.1_INTEGRITY_DETAIL"""

        report: dict[str, Any] = {
            "ok": False,
            "dataset_id": self.dataset_id,
            "physical_endpoint_mismatches": [],
            "missing_review_key": 0,
            "missing_evidence": 0,
            "relation_manifest_mismatch": 0,
            "node_manifest_mismatch": 0,
            "unauthorized_types": [],
            "duplicate_entity_ids": [],
            "reason": None,
        }
        if self._mock or not self.dataset_id or not self._connected:
            report["reason"] = "not_applicable"
            return report
        phys = self.execute_query(
            "MATCH (s)-[r]->(t) WHERE r.dataset_id = $dataset_id "
            "AND (coalesce(r.source_id, '') <> coalesce(s.entity_id, '') "
            "OR coalesce(r.target_id, '') <> coalesce(t.entity_id, '')) "
            "RETURN r.relation_id AS relation_id, r.source_id AS attr_source, "
            "s.entity_id AS phys_source, r.target_id AS attr_target, t.entity_id AS phys_target "
            "LIMIT 50",
            {"dataset_id": self.dataset_id},
        )
        report["physical_endpoint_mismatches"] = phys
        miss = self.execute_query(
            "MATCH ()-[r]->() WHERE r.dataset_id = $dataset_id "
            "RETURN "
            "sum(CASE WHEN coalesce(r.review_key, '') = '' THEN 1 ELSE 0 END) AS missing_review_key, "
            "sum(CASE WHEN coalesce(r.evidence, '') = '' THEN 1 ELSE 0 END) AS missing_evidence, "
            "sum(CASE WHEN $manifest IS NOT NULL AND coalesce(r.manifest_sha256, '') <> $manifest THEN 1 ELSE 0 END) AS relation_manifest_mismatch",
            {"dataset_id": self.dataset_id, "manifest": expected_manifest_sha256},
        )
        if miss:
            report["missing_review_key"] = int(miss[0].get("missing_review_key") or 0)
            report["missing_evidence"] = int(miss[0].get("missing_evidence") or 0)
            report["relation_manifest_mismatch"] = int(miss[0].get("relation_manifest_mismatch") or 0)
        if expected_manifest_sha256:
            node_miss = self.execute_query(
                "MATCH (n) WHERE n.dataset_id = $dataset_id "
                "AND coalesce(n.manifest_sha256, '') <> $manifest "
                "RETURN count(n) AS c",
                {"dataset_id": self.dataset_id, "manifest": expected_manifest_sha256},
            )
            report["node_manifest_mismatch"] = int(node_miss[0]["c"])
        types = self.execute_query(
            "MATCH ()-[r]->() WHERE r.dataset_id = $dataset_id AND type(r) <> 'CITES' "
            "RETURN DISTINCT type(r) AS t",
            {"dataset_id": self.dataset_id},
        )
        report["unauthorized_types"] = [row["t"] for row in types]
        dups = self.execute_query(
            "MATCH (n) WHERE n.dataset_id = $dataset_id "
            "WITH n.entity_id AS eid, count(*) AS c WHERE c > 1 RETURN eid, c",
            {"dataset_id": self.dataset_id},
        )
        report["duplicate_entity_ids"] = dups
        report["ok"] = (
            not report["physical_endpoint_mismatches"]
            and report["missing_review_key"] == 0
            and report["missing_evidence"] == 0
            and report["relation_manifest_mismatch"] == 0
            and report["node_manifest_mismatch"] == 0
            and not report["unauthorized_types"]
            and not report["duplicate_entity_ids"]
        )
        if not report["ok"]:
            report["reason"] = "detail_mismatch"
        return report

    def _dedupe_neighbor_rows(self, rows: list[dict], limit: int) -> list[dict]:
        unique: dict[str, dict] = {}
        for row in rows:
            rid = str(row.get("relation_id") or "")
            if not rid:
                continue
            flat = {
                "relation_id": rid,
                "relation_type": str(row.get("relation_type") or "CITES"),
                "source_id": str(row.get("source_id")),
                "target_id": str(row.get("target_id")),
                "source_name": str(row.get("source_name") or row.get("source_id")),
                "target_name": str(row.get("target_name") or row.get("target_id")),
                "paper_id": str(row.get("paper_id") or ""),
                "evidence": str(row.get("evidence") or ""),
                "section": row.get("section"),
                "page": row.get("page"),
                "hops": int(row.get("hops") or 1),
                "review_key": row.get("review_key"),
                "evidence_json": row.get("evidence_json"),
            }
            prev = unique.get(rid)
            if prev is None or int(flat["hops"]) < int(prev["hops"]):
                unique[rid] = flat
        ordered = sorted(unique.values(), key=lambda item: (item["hops"], item["relation_id"]))
        return ordered[:limit]

    def _guard_query(self, query: str) -> None:
        lowered = f" {query.lower()} "
        if any(fragment in lowered for fragment in _FORBIDDEN_QUERY_FRAGMENTS):
            raise GraphQueryError("查询包含被禁止的写库或装载语句。")
        if "CREATE CONSTRAINT" in query.upper():
            return
        if "$" not in query and "MATCH" not in query.upper() and "MERGE" not in query.upper():
            raise GraphQueryError("拒绝无法识别的查询。")

    def _execute_mock(self, query: str, parameters: dict) -> list[dict]:
        upper = query.upper()
        compact = upper.replace(" ", "")
        if supports_defined_as(self.dataset_id) and "[r:DEFINED_AS " in query and "MATCH (s:KGInstance" in query:
            from src.retrieval.relation_search import TEMPLATES, _mock_rows
            if query != TEMPLATES["DEFINED_AS"] or parameters["ds"] != self.dataset_id:
                raise GraphQueryError("非法定义查询模板或数据集")
            rows = _mock_rows(self, "DEFINED_AS", parameters)
            return sorted(rows, key=lambda r: (r["paper_id"], r["relation_id"]))[:parameters["limit"]]
        if query.startswith("CYPHER 25 UNWIND $rows AS row ") and is_projected_dataset(self.dataset_id):
            written = 0
            for row in parameters["rows"]:
                if row["dataset_id"] != self.dataset_id:
                    raise GraphQueryError("跨数据集写入")
                if "MERGE (n:KGInstance " in query:
                    label = _require_label(row["entity_type"])
                    self._mock_merge_entity(f"MERGE (n:{label} ", row)
                    projected = row["group_id"] if "INSTANCE_OF" in query else None
                    self.v2_nodes[row["entity_id"]] = dict(row, projected=projected)
                elif "MERGE (source)-[r:" in query:
                    if not self._mock_merge_relation(query, row):
                        continue
                    self.v2_edges[row["relation_id"]] = row
                else:
                    raise GraphQueryError("未知投影模板")
                written += 1
            return [{"written": written}]
        if "CREATECONSTRAINT" in compact:
            return []
        if "MERGE(N:" in compact and "ENTITY_ID" in compact:
            return self._mock_merge_entity(query, parameters)
        if "MERGE(SOURCE)-[R:" in compact:
            return self._mock_merge_relation(query, parameters)
        if "START.ENTITY_IDIN$ENTITY_IDS" in compact or "ENTITY_ID IN $ENTITY_IDS" in upper:
            return self._mock_neighbors(parameters)
        if "COUNT(R)" in compact or "COUNT(N)" in compact:
            if "COUNT(R)" in compact:
                return [{"count": self.relation_count() or 0}]
            return [{"count": self.entity_count() or 0}]
        if "N.ENTITY_IDASENTITY_ID" in compact or "N.ENTITY_ID AS ENTITY_ID" in upper:
            entity = self._entities.get(str(parameters.get("entity_id")))
            if entity is None:
                return []
            if self.dataset_id or parameters.get("dataset_id"):
                ds = parameters.get("dataset_id") or self.dataset_id
                meta = self._entity_meta.get(entity.entity_id, {})
                if meta.get("dataset_id") not in (None, ds):
                    return []
            return [
                {
                    "entity_id": entity.entity_id,
                    "entity_type": entity.entity_type.value,
                    "canonical_name": entity.canonical_name,
                    "aliases": list(entity.aliases),
                }
            ]
        if "R.RELATION_IDASRELATION_ID" in compact or "R.RELATION_ID AS RELATION_ID" in upper:
            relation = self._relations.get(str(parameters.get("relation_id")))
            if relation is None:
                return []
            if self.dataset_id or parameters.get("dataset_id"):
                ds = parameters.get("dataset_id") or self.dataset_id
                meta = self._relation_meta.get(relation.relation_id, {})
                if meta.get("dataset_id") not in (None, ds):
                    return []
            row = _relation_row(relation)
            meta = self._relation_meta.get(relation.relation_id, {})
            if "review_key" in meta:
                row["review_key"] = meta.get("review_key")
            if "evidence_json" in meta:
                row["evidence_json"] = meta.get("evidence_json")
            return [row]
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
        self._entity_meta[entity.entity_id] = {
            "dataset_id": parameters.get("dataset_id"),
            "original_canonical_name": parameters.get("original_canonical_name"),
            "description": parameters.get("description"),
            "paper_id": parameters.get("paper_id"),
            "name_resolved": parameters.get("name_resolved"),
            "name_resolution_review_keys_json": parameters.get(
                "name_resolution_review_keys_json"
            ),
            "external_json": parameters.get("external_json"),
            "evidence_json": parameters.get("evidence_json"),
            "dataset_version": parameters.get("dataset_version"),
            "manifest_sha256": parameters.get("manifest_sha256"),
        }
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
        self._relation_meta[relation.relation_id] = {
            "dataset_id": parameters.get("dataset_id"),
            "review_key": parameters.get("review_key"),
            "shadow_path": parameters.get("shadow_path"),
            "confidence": parameters.get("confidence"),
            "target_resolved": parameters.get("target_resolved"),
            "human_decision": parameters.get("human_decision"),
            "reviewer": parameters.get("reviewer"),
            "reviewed_at": parameters.get("reviewed_at"),
            "evidence_json": parameters.get("evidence_json"),
            "dataset_version": parameters.get("dataset_version"),
            "manifest_sha256": parameters.get("manifest_sha256"),
        }
        return [{"relation_id": relation.relation_id}]

    def _mock_neighbors(self, parameters: dict) -> list[dict]:
        starts = set(parameters.get("entity_ids") or [])
        max_hops = int(parameters.get("max_hops") or 1)
        direction = str(parameters.get("direction") or "both")
        frontier = set(starts)
        seen_nodes = set(starts)
        collected: dict[str, dict] = {}
        for hop in range(1, max_hops + 1):
            next_frontier: set[str] = set()
            for relation in self._relations.values():
                meta = self._relation_meta.get(relation.relation_id, {})
                if self.dataset_id and meta.get("dataset_id") not in (None, self.dataset_id):
                    continue
                matched = False
                other = None
                # G3.1_MOCK_DIRECTION_FIX
                if direction == "outgoing":
                    if relation.source_id in frontier:
                        matched = True
                        other = relation.target_id
                elif direction == "incoming":
                    if relation.target_id in frontier:
                        matched = True
                        other = relation.source_id
                elif direction == "both":
                    if relation.source_id in frontier or relation.target_id in frontier:
                        matched = True
                        other = (
                            relation.target_id
                            if relation.source_id in frontier
                            else relation.source_id
                        )
                else:
                    raise ValueError(
                        f"非法 direction={direction!r}，仅支持 outgoing/incoming/both"
                    )
                if not matched:
                    continue
                if relation.relation_id not in collected:
                    row = _relation_view(relation, self._entities)
                    row["hops"] = hop
                    row["review_key"] = meta.get("review_key")
                    row["evidence_json"] = meta.get("evidence_json")
                    collected[relation.relation_id] = row
                if other is not None and other not in seen_nodes:
                    next_frontier.add(other)
                    seen_nodes.add(other)
            frontier = next_frontier
            if not frontier:
                break
        return list(collected.values())


class _MockTx:
    def __init__(self, client: Neo4jClient) -> None:
        self._client = client

    def run(self, query: str, parameters: dict | None = None):
        rows = self._client.execute_query(query, parameters or {})
        return _MockResult(rows)


class _MockResult:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def data(self):
        return list(self._rows)

    def single(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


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
    rest = query[start + len("MERGE (n:") :]
    label = rest.split("{", 1)[0].split(" ", 1)[0].strip()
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
