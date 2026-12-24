"""Unified retrieval result identity: TEXT / GRAPH / UNKNOWN."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


def _meta(obj: Any) -> dict:
    if isinstance(obj, Mapping):
        meta = obj.get("metadata") or {}
        return meta if isinstance(meta, dict) else {}
    meta = getattr(obj, "metadata", None) or {}
    return meta if isinstance(meta, dict) else {}


def _get(obj: Any, key: str, default=None):
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _child(obj: Any) -> Any | None:
    meta = _meta(obj)
    for key in ("expanded_child", "child", "source_result", "original"):
        if key in meta and meta[key] is not None:
            return meta[key]
        direct = _get(obj, key, None)
        if direct is not None and key in {"expanded_child", "child"}:
            return direct
    return None


def _extract_fields(cur: Any) -> dict[str, Any]:
    meta = _meta(cur)
    rid = _get(cur, "result_id", None) or meta.get("result_id")
    st = _get(cur, "source_type", None) or meta.get("source_type")
    if st is None:
        channel = _get(cur, "channel", None)
        if channel is not None:
            st = channel
    cid = _get(cur, "chunk_id", None) or meta.get("chunk_id")
    rel = meta.get("relation_id") or _get(cur, "relation_id", None)
    review = meta.get("review_key") or _get(cur, "review_key", None)
    path = meta.get("retrieval_path")
    ev = meta.get("evidence_json") or _get(cur, "evidence_json", None)

    # Matched exposes child with the authoritative retrieval metadata.
    child_obj = _get(cur, "child", None)
    if child_obj is not None:
        cmeta = _meta(child_obj)
        rid = rid or _get(child_obj, "result_id", None) or cmeta.get("result_id")
        st = st or _get(child_obj, "source_type", None) or cmeta.get("source_type")
        cid = cid if cid is not None else (_get(child_obj, "chunk_id", None) or cmeta.get("chunk_id"))
        rel = rel or cmeta.get("relation_id") or _get(child_obj, "relation_id", None)
        review = review or cmeta.get("review_key") or _get(child_obj, "review_key", None)
        path = path or cmeta.get("retrieval_path")
        ev = ev or cmeta.get("evidence_json") or _get(child_obj, "evidence_json", None)

    return {
        "result_id": rid,
        "source_type": st,
        "chunk_id": cid,
        "relation_id": rel,
        "review_key": review,
        "retrieval_path": path,
        "evidence_json": ev,
    }


def classify_result(obj: Any) -> dict[str, Any]:
    """Classify one result. Empty chunk_id alone is NOT proof of GRAPH."""

    stack = [obj]
    child = _child(obj)
    if child is not None:
        stack.append(child)

    evidence: dict[str, Any] = {
        "result_id": None,
        "source_type": None,
        "relation_id": None,
        "review_key": None,
        "chunk_id": None,
        "retrieval_path": None,
        "evidence_json_present": False,
        "from_expanded_child": False,
    }

    graph_votes = 0
    text_votes = 0
    for idx, cur in enumerate(stack):
        fields = _extract_fields(cur)
        rid = fields["result_id"]
        st = fields["source_type"]
        cid = fields["chunk_id"]
        rel = fields["relation_id"]
        review = fields["review_key"]
        path = fields["retrieval_path"]
        ev = fields["evidence_json"]

        if idx == 0:
            evidence.update(
                {
                    "result_id": rid,
                    "source_type": st.value if hasattr(st, "value") else st,
                    "relation_id": rel,
                    "review_key": review,
                    "chunk_id": cid,
                    "retrieval_path": path,
                    "evidence_json_present": bool(ev),
                }
            )
        else:
            evidence["from_expanded_child"] = True
            if not evidence["relation_id"] and rel:
                evidence["relation_id"] = rel
            if not evidence["review_key"] and review:
                evidence["review_key"] = review
            if not evidence["result_id"] and rid:
                evidence["result_id"] = rid
            if not evidence["chunk_id"] and cid:
                evidence["chunk_id"] = cid
            if not evidence["retrieval_path"] and path:
                evidence["retrieval_path"] = path
            if not evidence["source_type"] and st:
                evidence["source_type"] = st.value if hasattr(st, "value") else st
            if not evidence["evidence_json_present"] and ev:
                evidence["evidence_json_present"] = True

        rid_s = str(rid or "")
        st_s = str(getattr(st, "value", st) or "").lower()
        if rel or path == "graph" or rid_s.startswith("graph:") or "graph" in st_s:
            graph_votes += 2 if (rel or rid_s.startswith("graph:")) else 1
        if cid or rid_s.startswith("vector:") or rid_s.startswith("bm25:") or st_s in {
            "vector",
            "bm25",
            "hybrid",
            "text",
        }:
            text_votes += 2 if cid else 1

    if evidence.get("chunk_id") and (str(evidence["result_id"]).startswith(("def:", "definition:"))
                                     or evidence["source_type"] == "definition"):
        kind = "TEXT"
        evidence["retrieval_path"] = "definition"
    elif graph_votes > 0 and graph_votes >= text_votes:
        kind = "GRAPH"
    elif text_votes > 0 and evidence.get("chunk_id"):
        kind = "TEXT"
    elif graph_votes > 0:
        kind = "GRAPH"
    elif evidence.get("chunk_id"):
        kind = "TEXT"
    else:
        # empty chunk without graph markers => UNKNOWN (do not assume GRAPH)
        kind = "UNKNOWN"

    return {"kind": kind, **evidence}


def classify_ranking(results: Sequence[Any]) -> list[dict[str, Any]]:
    out = []
    for i, r in enumerate(results, start=1):
        info = classify_result(r)
        info["rank"] = i
        out.append(info)
    return out


def graph_ranks_from_classified(classified: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "rank": c["rank"],
            "relation_id": c.get("relation_id"),
            "result_id": c.get("result_id"),
            "review_key": c.get("review_key"),
            "kind": c.get("kind"),
        }
        for c in classified
        if c.get("kind") == "GRAPH"
    ]


def recover_identity_from_historical_row(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Best-effort identity from historical JSONL without live objects."""

    chunk_ids = row.get("final_chunk_ids")
    result_ids = row.get("final_result_ids")
    graph_ranks = row.get("final_graph_ranks") or []
    final_results = row.get("final_results")

    if isinstance(final_results, list) and final_results:
        return classify_ranking(final_results)

    n = 0
    if isinstance(chunk_ids, list):
        n = max(n, len(chunk_ids))
    if isinstance(result_ids, list):
        n = max(n, len(result_ids))
    graph_by_rank = {
        int(g.get("rank")): g for g in graph_ranks if isinstance(g, dict) and g.get("rank")
    }

    out: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        cid = chunk_ids[i - 1] if isinstance(chunk_ids, list) and i - 1 < len(chunk_ids) else None
        rid = result_ids[i - 1] if isinstance(result_ids, list) and i - 1 < len(result_ids) else None
        g = graph_by_rank.get(i)
        definition = bool(cid and str(rid).startswith(("def:", "definition:")))
        if definition:
            kind, rel, review = "TEXT", None, None
        elif g:
            kind = "GRAPH"
            rel = g.get("relation_id")
            rid = rid or g.get("result_id")
            review = g.get("review_key")
        elif rid and str(rid).startswith("graph:"):
            kind = "GRAPH"
            rel = str(rid).split(":", 1)[1]
            review = None
        elif cid:
            kind = "TEXT"
            rel = None
            review = None
        elif rid and (str(rid).startswith("vector:") or str(rid).startswith("bm25:")):
            kind = "TEXT"
            rel = None
            review = None
        elif cid is None and rid is None:
            kind = "UNKNOWN"
            rel = None
            review = None
        elif not cid and not rid:
            kind = "UNKNOWN"
            rel = None
            review = None
        else:
            # empty chunk_id, no graph markers => UNKNOWN
            kind = "UNKNOWN"
            rel = None
            review = None
        out.append(
            {
                "rank": i,
                "kind": kind,
                "chunk_id": cid,
                "result_id": rid,
                "relation_id": rel,
                "review_key": review,
                **({"retrieval_path": "definition"} if definition else {}),
            }
        )
    return out
