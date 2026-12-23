"""跨论文实体归并。相似名称只用于建议，只有确认后的映射能改变分组。"""
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import re

from src.extraction.alias import normalized_key

CONCEPTS = {"Method", "Dataset", "Metric", "Task"}
# 引文样式中逗号后的出版年可能带同年文献后缀。保留标题中的日期、会议届次和模型版本。
_CITATION_YEAR = re.compile(r"[,，]\s*(?:19|20)\d{2}[a-z]?\.?\s*$", re.IGNORECASE)


def _distance(left, right):
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(previous[j]+1, current[-1]+1, previous[j-1]+(a != b)))
        previous = current
    return previous[-1]


def candidates(docs):
    keys = defaultdict(set)
    for doc in docs:
        for entity in doc["entities"]:
            kind = entity["entity_type"]
            if kind in CONCEPTS:
                keys[kind].add(normalized_key(entity["canonical_name"]))
    for kind, names in sorted(keys.items()):
        for a, b in combinations(sorted(names), 2):
            if a in b or b in a or (abs(len(a)-len(b)) <= 2 and _distance(a, b) <= 2):
                yield dict(entity_type=kind, left=a, right=b)


def canonical(kind, name, registry):
    key = normalized_key(name)
    if not key:
        raise ValueError(f"R15 空规范名 {name!r}")
    if kind == "Paper":
        title = _CITATION_YEAR.sub("", name).rstrip()
        if title != name:
            clean_key = normalized_key(title)
            if clean_key and not any({key, clean_key} == set(pair)
                                     for pair in registry.get("keep_separate", [])):
                key, name = clean_key, title
    if not registry.get("approved"):
        return key, name, ""
    alias = registry.get("aliases", {}).get(kind, {}).get(key)
    if alias:
        return normalized_key(alias), alias, ""
    rule = registry.get("variants", {}).get(kind, {}).get(key)
    if rule:
        return normalized_key(rule["parent"]), rule["parent"], rule["variant"]
    # 只移除明确的脚注，保留版本、指标阈值和名称自身的数字。
    if kind == "Dataset":
        clean = re.sub(r"\s*\$?\^\{\d+\}\$?$", "", name)
        return normalized_key(clean), clean, ""
    return key, name, ""


def build_global_index(docs, registry):
    titles = {d["paper_id"]: d["paper_title"] for d in docs}
    by_title = {normalized_key(name): pid for pid, name in titles.items()}
    index = {}
    for doc in docs:
        pid = doc["paper_id"]
        for e in doc["entities"]:
            kind, name = e["entity_type"], e["canonical_name"]
            key, label, variant = canonical(kind, name, registry)
            if kind == "Dataset" and registry.get("approved"):
                variant = registry.get("paper_variants", {}).get(pid, {}).get(key, variant)
            if kind == "Paper":
                # 精确命中的语料题名优先于清理后的匹配，逐篇名称与书目证据保持原样。
                target = (e.get("cited_corpus_paper_id") or by_title.get(normalized_key(name))
                          or by_title.get(key))
                if not e.get("external"):
                    target = pid
                elif target and target != pid:
                    e["cited_corpus_paper_id"] = target
                if target:
                    key, label = target, titles[target]
                else:
                    key = "EXT_" + sha256(key.encode()).hexdigest()[:24]
            gid = f"G_{kind.upper()}_{key}"
            group = index.setdefault(gid, dict(global_id=gid, entity_type=kind,
                                               canonical_name=label, aliases=[], variants=[], members=[], papers=[]))
            e["global_id"] = gid
            if not variant and name != group["canonical_name"] and name not in group["aliases"]:
                group["aliases"].append(name)
            if variant:
                e["variant"] = variant
                if variant not in group["variants"]:
                    group["variants"].append(variant)
            else:
                e.pop("variant", None)
            group["members"].append(e["entity_id"])
            if pid not in group["papers"]:
                group["papers"].append(pid)
    return [index[k] for k in sorted(index)]


def validate_global_index(index, docs, registry=None):
    entities = {e["entity_id"]: e for d in docs for e in d["entities"]}
    names, ids, seen = set(), set(), set()
    blocked = (registry or {}).get("keep_separate", [])
    for group in index:
        gid, kind = group["global_id"], group["entity_type"]
        name = (kind, normalized_key(group["canonical_name"]))
        if name in names or gid in ids or not name[1]:
            raise ValueError(f"R15 规范名或 ID 重复 {name}")
        names.add(name)
        ids.add(gid)
        keys = {name[1]}
        for member in group["members"]:
            entity = entities.get(member)
            if not entity or entity["entity_type"] != kind:
                raise ValueError(f"R15 成员不存在或类型不同 {member}")
            if member in seen or entity.get("global_id", gid) != gid:
                raise ValueError(f"R15 成员归属冲突 {member}")
            keys.add(normalized_key(entity["canonical_name"]))
            seen.add(member)
        for a, b in blocked:
            if a in keys and b in keys:
                raise ValueError(f"R15 禁止归并 {a} 与 {b}")
    if seen != set(entities):
        raise ValueError("R15 索引有遗漏")


def count_shared(index):
    result = {}
    for kind in sorted(CONCEPTS):
        groups = [g for g in index if g["entity_type"] == kind]
        result[kind] = dict(total=len(groups), shared=sum(len(g["papers"]) >= 2 for g in groups))
    return result
