"""将高置信、同句独立共现的架构定义附加到逐篇图谱，交由 R1–R15 校验。"""
import re
from collections import Counter

from src.extraction.alias import normalized_key
from src.extraction.validators import mentioned_independently


def same_sentence(text, source, target):
    return any(mentioned_independently(s, source, [target]) and mentioned_independently(s, target, [source])
               for s in re.split(r"(?<=[.!?。！？])\s*", text))


def append_definitions(doc, entries):
    pid = doc["paper_id"]
    methods = {e["entity_id"]: e for e in doc["entities"] if e["entity_type"] == "Method"}
    names = {normalized_key(e["canonical_name"]): e for e in methods.values()}
    next_method = 1 + max((int(i[-3:]) for i in methods), default=0)
    next_relation = 1 + max((int(r["relation_id"][-3:]) for r in doc["relations"]), default=0)
    seen = set()
    for e in entries:
        if (e.paper_id != pid or e.role.value not in {"retriever", "generator", "architecture", "component"}
                or e.confidence != "high" or e.entity_id not in methods):
            continue
        source = methods[e.entity_id]
        if source["canonical_name"] != e.canonical_name:
            raise ValueError(f"定义源实体已漂移 {e.entry_id}")
        key = normalized_key(e.definition_target)
        target = names.get(key)
        ev = dict(evidence_text=e.evidence_text, block_id=e.block_id, parent_id=e.parent_id,
                  chunk_ids=[e.chunk_id], chunk_uid=e.chunk_uid, pdf_pages=e.pdf_pages, page=e.page,
                  printed_pages=e.printed_pages, section=e.section, source_channel="B",
                  source_location=e.entry_id)
        if target is None:
            aliases = ["bi-encoder architecture", "双编码器", "双编码器检索器"] if key == "biencoder" else []
            target = dict(entity_id=f"{pid}_M{next_method:03}", entity_type="Method",
                          canonical_name=e.definition_target, aliases=aliases,
                          method_category="System_Architecture", evidence=[dict(ev)])
        pair = e.entity_id, target["entity_id"]
        if pair in seen or pair[0] == pair[1] or not same_sentence(e.evidence_text, source, target):
            continue
        if key not in names:
            names[key] = target
            doc["entities"].append(target)
            next_method += 1
        seen.add(pair)
        doc["relations"].append(dict(
            relation_id=f"{pid}_R{next_relation:03}", source_entity_id=e.entity_id,
            target_entity_id=target["entity_id"], relation_type="DEFINED_AS", role=e.role.value,
            evidence=[ev], definition_summary=e.definition_summary, definition_entry_id=e.entry_id,
            origin="definition_channel", verified_by=e.verified_by.lower(), confidence=e.confidence))
        next_relation += 1
    summary = doc["extraction_summary"]
    for kind in ("entity", "relation"):
        rows = doc["entities" if kind == "entity" else "relations"]
        summary[kind + "_count"] = len(rows)
        summary[kind + "_type_counts"] = dict(Counter(r[kind + "_type"] for r in rows))