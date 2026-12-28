"""Curated v2 的固定关系模板。参数只包含数据，不将问题拼成查询。"""
import re
from itertools import groupby, zip_longest

from src.knowledge_graph.curated_import import supports_defined_as
from src.retrieval.entity_strategy import relation_intent
from src.retrieval.query_expand import expand_query_for_retrieval
from src.retrieval.entity_matcher import _name_in_text

KINDS = ("PROPOSES", "USES", "USES_DATASET", "EVALUATES_WITH", "APPLIED_TO", "CITES", "CITES_INBOUND", "AUTHORED_BY", "DEFINED_AS")


def _template(kind):
    if kind not in KINDS:
        raise ValueError(kind)
    if kind == "DEFINED_AS":
        return (
            "CYPHER 25 MATCH (s:KGInstance {dataset_id: $ds})-[r:DEFINED_AS {dataset_id: $ds}]->"
            "(t:KGInstance {dataset_id: $ds}) "
            "MATCH (s)-[:INSTANCE_OF {dataset_id: $ds}]->(gs:KGGlobal {dataset_id: $ds}) "
            "WHERE ($pid IS NULL OR r.paper_id = $pid) "
            "AND (size($ids)=0 OR s.entity_id IN $ids OR t.entity_id IN $ids OR gs.global_id IN $groups) "
            "AND (size($roles)=0 OR r.role IN $roles) "
            "RETURN s.canonical_name AS source_name, t.canonical_name AS target_name, "
            "s.entity_id AS source_id, t.entity_id AS target_id, r.paper_id AS paper_id, "
            "r.relation_id AS relation_id, type(r) AS relation_type, r.role AS role, "
            "r.definition_summary AS definition_summary, r.definition_entry_id AS definition_entry_id, "
            "r.chunk_ids AS chunk_ids, r.evidence_text AS evidence_text, r.pdf_pages AS pdf_pages, "
            "r.page AS page, r.section AS section, r.evidence_json AS evidence_json "
            "ORDER BY paper_id, relation_id LIMIT $limit")
    anchor = "s" if kind == "APPLIED_TO" else "t"
    join = "" if kind == "CITES" else (
        f"MATCH ({anchor})-[:INSTANCE_OF {{dataset_id: $ds}}]->(g:KGGlobal {{dataset_id: $ds}}) ")
    constraint = "AND s.entity_id IN $ids " if kind == "CITES" else (
        f"AND (size($ids)=0 OR {anchor}.entity_id IN $ids OR g.global_id IN $groups) ")
    source, target, edge = "", "", kind
    if kind == "CITES_INBOUND":
        # 当前冻结投影中 Paper 只有 group_id。兼容同时投影到 KGGlobal 的库。
        source, target, edge = "Paper:", "Paper:", "CITES"
        join = "OPTIONAL " + join + "WITH s,t,r,g "
        constraint = "AND (t.entity_id IN $ids OR t.group_id IN $groups OR g.global_id IN $groups) "
    elif kind == "AUTHORED_BY":
        source, target, join = "Paper:", "Author:", ""
        constraint = "AND (size($ids)=0 OR t.entity_id IN $ids OR toLower(t.canonical_name) IN $author_names) "
    return (
        f"CYPHER 25 MATCH (s:{source}KGInstance {{dataset_id: $ds}})-[r:{edge} {{dataset_id: $ds}}]->"
        f"(t:{target}KGInstance {{dataset_id: $ds}}) " + join +
        "WHERE ($pid IS NULL OR r.paper_id = $pid) " + constraint +
        "RETURN s.canonical_name AS source_name, t.canonical_name AS target_name, "
        "s.variant AS source_variant, t.variant AS variant, t.global_name AS global_name, "
        "s.entity_id AS source_id, t.entity_id AS target_id, r.paper_id AS paper_id, "
        "r.relation_id AS relation_id, type(r) AS relation_type, r.evidence_text AS evidence_text, "
        "r.evidence AS evidence, r.pdf_pages AS pdf_pages, r.page AS page, r.section AS section, "
        "r.evidence_json AS evidence_json, r.review_key AS review_key "
        "ORDER BY paper_id, relation_id LIMIT $limit")


TEMPLATES = {k: _template(k) for k in KINDS}

# 绑定两端的逐篇实例，按全局概念对齐。每个结果携带两份原文，重排不会拆散证据。
SHARED_QUERY = """
CYPHER 25 MATCH (p:Paper:KGInstance {dataset_id:$ds, entity_id:$paper})
 -[a:USES_DATASET|EVALUATES_WITH|USES {dataset_id:$ds}]->(x:KGInstance {dataset_id:$ds})
 -[:INSTANCE_OF {dataset_id:$ds}]->(g:KGGlobal {dataset_id:$ds})
 <-[:INSTANCE_OF {dataset_id:$ds}]-(y:KGInstance {dataset_id:$ds})
 <-[b:USES_DATASET|EVALUATES_WITH|USES {dataset_id:$ds}]-(q:Paper:KGInstance {dataset_id:$ds})
WHERE type(a)=$kind AND type(b)=$kind AND a.paper_id <> b.paper_id
WITH a{.relation_id,.paper_id,.pdf_pages,.evidence_text,.section,
         target_name:x.canonical_name} AS reference,
       b{.relation_id,.paper_id,.pdf_pages,.evidence_text,.section,.page,
         source_id:q.entity_id,source_name:q.canonical_name,target_id:y.entity_id,
         target_name:y.canonical_name,relation_type:type(b)} AS other,
       g.canonical_name AS concept
ORDER BY other.paper_id, concept, reference.relation_id, other.relation_id
WITH other.paper_id AS pid, collect({ref:reference, peer:other, name:concept}) AS pairs
UNWIND range(0, size(pairs)-1) AS pos
RETURN pairs[pos].ref AS reference, pairs[pos].peer AS other, pairs[pos].name AS concept
ORDER BY pos, pid
LIMIT $limit
"""


def _shared_rows(client, paper, kind, limit):
    if not client.is_mock:
        return client.execute_query(SHARED_QUERY, dict(ds=client.dataset_id, paper=paper,
                                                       kind=kind, limit=limit))
    rows = list(_mock_rows(client, kind, dict(pid=None, ids=[], groups=[])))
    pairs = []
    for ref in rows:
        if ref["source_id"] != paper:
            continue
        group = client.v2_nodes[ref["target_id"]]["projected"]
        for other in rows:
            if (other["paper_id"] != ref["paper_id"] and group
                    and client.v2_nodes[other["target_id"]]["projected"] == group):
                pairs.append(dict(reference=ref, other=other, concept=ref["global_name"]))
    pairs.sort(key=lambda p: (p["other"]["paper_id"], p["concept"],
                              p["reference"]["relation_id"], p["other"]["relation_id"]))
    groups = [list(rows) for _, rows in groupby(pairs, lambda p: p["other"]["paper_id"])]
    return [p for batch in zip_longest(*groups) for p in batch if p][:limit]


def _shared_results(client, paper, kind, limit):
    pairs = _shared_rows(client, paper, kind, limit)
    return [dict(pair["other"], reference=pair["reference"], concept=pair["concept"], hops=2,
                 evidence=pair["reference"]["evidence_text"] + "\n" + pair["other"]["evidence_text"])
            for pair in pairs]


def _mock_rows(client, kind, params):
    ids, groups = set(params["ids"]), set(params["groups"])
    edge_type = "CITES" if kind == "CITES_INBOUND" else kind
    for edge in client.v2_edges.values():
        if edge["relation_type"] != edge_type or (params["pid"] and params["pid"] != edge["paper_id"]):
            continue
        src, dst = (client.v2_nodes[edge[key]] for key in ("source_id", "target_id"))
        if kind == "DEFINED_AS":
            if params["roles"] and edge["role"] not in params["roles"]:
                continue
            if dst["entity_id"] in ids:
                yield dict(edge, source_name=src["canonical_name"], target_name=dst["canonical_name"])
                continue
        anchor = src if kind in {"APPLIED_TO", "CITES", "DEFINED_AS"} else dst
        if kind == "CITES_INBOUND":
            if (dst["entity_id"] not in ids and dst.get("group_id") not in groups
                    and dst["projected"] not in groups):
                continue
        elif kind == "AUTHORED_BY":
            if ids and dst["entity_id"] not in ids and dst["canonical_name"].lower() not in params["author_names"]:
                continue
        elif kind != "CITES" and not anchor["projected"]:
            continue
        elif ids and anchor["entity_id"] not in ids and anchor["projected"] not in groups:
            continue
        yield dict(edge, source_name=src["canonical_name"], target_name=dst["canonical_name"],
                   source_variant=src.get("variant"), variant=dst.get("variant"),
                   global_name=dst["global_name"])


def search_defined_as(client, *, paper_id=None, ids=(), groups=(), roles=(), limit=10):
    if not supports_defined_as(client.dataset_id) or not (paper_id or ids) or limit <= 0:
        return []
    params = dict(ds=client.dataset_id, pid=paper_id, ids=list(ids), groups=list(groups),
                  roles=list(roles), limit=limit)
    return client.execute_query(TEMPLATES["DEFINED_AS"], params)


def search_v2(client, entities, query, limit):
    intent = relation_intent(query, include_definitions=False) or "CITES"
    papers = [e.entity_id for e in entities if e.entity_id.endswith("_PAPER")]
    concepts = [e for e in entities if e.entity_type.value in {"Dataset", "Metric", "Method", "Task"}]
    if len(papers) > 1:
        return []
    pid = papers[0][:4] if papers else None
    groups, author_names = [], []
    if intent == "CITES_INBOUND":
        targets = [e for e in entities if e.entity_type.value == "Paper"]
        if not targets:
            return []
        pid = None
        ids = [e.entity_id for e in targets]
        groups = sorted({e.group_id for e in targets if getattr(e, "group_id", None)})
    elif intent == "AUTHORED_BY":
        authors = [e for e in entities if e.entity_type.value == "Author"]
        if not pid and not authors:
            return []
        ids = [e.entity_id for e in authors]
        author_names = sorted({e.canonical_name.lower() for e in authors})
    elif intent == "CITES":
        if not papers:
            return []
        ids = papers
    else:
        if (pid and intent in {"USES_DATASET", "EVALUATES_WITH", "USES"}
                and re.search(r"相同|共同|一样|共享", query)
                and re.search(r"哪些(?:论文|文献)|其[他它](?:论文|文献)|[与和]\s*P\d{3}", query, re.I)):
            return _shared_results(client, papers[0], intent, limit)
        types = {e.entity_type.value for e in concepts}
        if intent == "USES":
            if "Dataset" in types and re.search(r"使用|用[了过]|采用|uses?", query, re.I):
                intent = "USES_DATASET"
            elif "Metric" in types and "Method" not in types:
                intent = "EVALUATES_WITH"
        anchor = {"EVALUATES_WITH": "Metric", "USES_DATASET": "Dataset"}.get(intent, "Method")
        concepts = [e for e in concepts if e.entity_type.value == anchor]
        if not pid and not concepts:
            return []
        ids = [e.entity_id for e in concepts]
    if concepts and intent not in {"CITES", "CITES_INBOUND", "AUTHORED_BY"}:
        # 父名称与公用别名可跨版本汇总。特定变体只匹配实际使用该变体的实例。
        params = dict(ds=client.dataset_id, ids=ids)
        if client.is_mock:
            matched = [client.v2_nodes[i] for i in ids if i in client.v2_nodes]
        else:
            matched = client.execute_query(
                "CYPHER 25 MATCH (n:KGInstance {dataset_id: $ds})-[:INSTANCE_OF {dataset_id: $ds}]->"
                "(g:KGGlobal {dataset_id: $ds}) WHERE n.entity_id IN $ids "
                "RETURN DISTINCT g.global_id AS projected, g.canonical_name AS global_name, "
                "n.variant AS variant", params)
        groups = sorted({m["projected"] for m in matched if m["projected"] and
                         (not m.get("variant") or _name_in_text([m["global_name"]], query.casefold())
                          and m["variant"].casefold() not in query.casefold())})
    # 对限定任务的数据集问句，只按同篇任务证据中的真实名称提权。
    task_text = ""
    if pid and intent == "USES_DATASET" and not ids:
        expanded = expand_query_for_retrieval(query).casefold()
        if expanded != query.casefold():
            task_params = dict(ds=client.dataset_id, pid=pid, groups=[], ids=[], limit=limit * 3)
            tasks = (_mock_rows(client, "APPLIED_TO", task_params) if client.is_mock
                     else client.execute_query(TEMPLATES["APPLIED_TO"], task_params))
            task_text = " ".join(t["evidence_text"] for t in tasks
                                 if _name_in_text([t["target_name"]], expanded)).casefold()
    params = dict(ds=client.dataset_id, ids=ids, pid=pid, groups=groups,
                  author_names=author_names, limit=limit if pid and not task_text else limit * 3)
    kinds = [intent]
    if concepts and intent in {"USES", "PROPOSES"} and pid:
        kinds.append("USES" if intent == "PROPOSES" else "PROPOSES")
    rows = []
    for kind in kinds:
        values = (_mock_rows(client, kind, params) if client.is_mock
                  else client.execute_query(TEMPLATES[kind], params))
        if client.is_mock:
            values = sorted(values, key=lambda r: (r["paper_id"], r["relation_id"]))[:params["limit"]]
        for row in values:
            if kind not in {"CITES", "CITES_INBOUND"}:
                row["evidence"] = row["evidence_text"]
                row["target_name"] = display_name(row["target_name"], row.get("variant"), row["global_name"])
                row["source_name"] = display_name(row["source_name"], row.get("source_variant"))
            rows.append(row)
    if task_text:
        rows.sort(key=lambda r: not _name_in_text([r["target_name"], r["global_name"]], task_text))
    if pid is None and len(rows) > 1:
        batches = [list(batch) for _, batch in groupby(rows, lambda r: r["paper_id"])]
        rows = [row for turn in zip_longest(*batches) for row in turn if row]
    return rows[:limit]


def display_name(name, variant, parent=None):
    if not variant:
        return name
    if variant == "WebQSP":
        return "WebQuestions（WebQSP）"
    if variant == "Open":
        return f"{parent or name}（open 设置）"
    if variant.casefold() in name.casefold():
        return name
    return f"{name}（{variant}）"
