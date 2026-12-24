"""导出未裁决的 V2 草稿（支持复合字段多候选拆分）和 K1 对照，永不写入正式核验表。"""
import json
import re

from _bootstrap import ROOT

_SLASH_SPLIT = re.compile(r"\s*/\s*")
_ADAPTED_HINT = re.compile(r"(?:改编|adapted|modified|derived from|variant)", re.I)
_NEW_HINT = re.compile(r"\b(?:we (?:develop|introduce|propose|construct|build|train)|new dataset|constructed by)\b", re.I)
_SURVEY_TITLE_HINT = re.compile(r"\b(?:survey|review|overview|taxonomy)\b", re.I)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _split_compound_names(field: str, raw_name: str) -> list[str]:
    """仅对结构明确的并列分隔（如 A / B，且不含括号内部缩写说明）拆分为独立候选名。"""
    if field == "task" or "/" not in raw_name:
        return [raw_name]
    # 排除像 "Citation accuracy (Cite-p / Cite-r / Cite-F1)" 或 "Cost (USD/query)" 这类括号内斜杠
    # 先检查主干（括号之外）是否含 "/"
    depth = 0
    split_positions = []
    for i, ch in enumerate(raw_name):
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        elif ch == "/" and depth == 0:
            split_positions.append(i)
    if not split_positions:
        return [raw_name]
    parts = []
    prev = 0
    for pos in split_positions:
        part = raw_name[prev:pos].strip()
        if part:
            parts.append(part)
        prev = pos + 1
    tail = raw_name[prev:].strip()
    if tail:
        parts.append(tail)
    return parts if len(parts) > 1 and all(len(p) >= 2 for p in parts) else [raw_name]


def _suggest_contribution_status(field: str, raw_name: str, quote: str, *, is_survey_paper: bool) -> str:
    """仅作未裁决草稿建议，严禁自动生成 PROPOSES。"""
    if is_survey_paper:
        return "surveyed_only"
    if _ADAPTED_HINT.search(raw_name):
        return "adapted"
    if re.search(r"(?:语料来源|沿用|reused|existing)", raw_name, re.I):
        return "reused"
    if field == "method.used_not_proposed":
        return "reused"
    if field in ("method.proposed", "datasets") and _NEW_HINT.search(quote or ""):
        return "proposed_new"
    return "uncertain"


def _default_entity_type(field: str) -> str:
    if field.startswith("method"):
        return "Method"
    if field == "datasets":
        return "Dataset"
    if field == "metrics":
        return "Metric"
    return "Task"


def draft(path, decisions):
    paper = read(path)["paper"]
    pid = paper["paper_id"]
    title = str((paper.get("title") or {}).get("value") or "")
    is_survey = bool(_SURVEY_TITLE_HINT.search(title)) or pid in {"P008", "P017"}
    rows = []
    for field in ("method.proposed", "method.used_not_proposed", "datasets", "metrics", "task"):
        values = paper["method"][field.split(".")[1]] if field.startswith("method") else paper[field]
        for i, item in enumerate(values):
            raw_name = item.get("name") or item["text"]
            quote = (item.get("evidence") or {}).get("quote") or ""
            source_field = f"paper.{field}[{i}]"
            cands = _split_compound_names(field, raw_name)
            suggested_status = _suggest_contribution_status(
                field, raw_name, quote, is_survey_paper=is_survey
            )
            for idx, cand_name in enumerate(cands, start=1):
                row = dict(
                    source_field=source_field,
                    raw_name=raw_name,
                    candidate_name=cand_name,
                    candidate_index=idx,
                    candidate_count=len(cands),
                    entity_type_suggestion=_default_entity_type(field),
                    suggested_contribution_status=suggested_status,
                    quote=quote,
                    relation_type=None,  # 未经证据核对严禁自动生成 PROPOSES 或任何实验关系
                    decided_by=None,
                )
                rows.append(row)
    citations, fixes = {}, []
    if any(d["paper_id"] == pid for d in decisions):
        shadow = read(ROOT / "data/graph/v2/_shadow" / f"{pid}_auto.json")
        targets = {r["relation_id"]: r["target_entity_id"] for r in shadow["relations"]}
        for d in decisions:
            if d["paper_id"] != pid:
                continue
            if d["id_field"] == "relation_id":
                position = str(int(targets[d["id"]].split("_CITED")[1]))
                if position in citations:
                    raise ValueError(f"{pid} K1 编号重复 {position}")
                citations[position] = dict(k1_id=d["id"], decision=d["human_decision"],
                                           resolved_target=d.get("resolved_target"), decided_by="Agent")
            elif d.get("final_action") == "FIX":
                fixes.append(dict(k1_id=d["id"], note=d["human_note"]))
    return dict(paper_id=pid, version=2, entries=rows, citations=citations, k1_fixes=fixes)


def main():
    output = ROOT / "storage/logs/kg_v2_drafts"
    output.mkdir(exist_ok=True, parents=True)
    decisions = read(ROOT / "storage/logs/review_decisions_v1.json")["items"]
    for path in sorted((ROOT / "data/extraction").glob("P???_*.json")):
        table = draft(path, decisions)
        target = output / (table["paper_id"] + ".json")
        target.write_text(json.dumps(table, ensure_ascii=False, indent=2), encoding="utf8")
        print(target.stem, len(table["entries"]), len(table["citations"]), len(table["k1_fixes"]))


if __name__ == "__main__":
    main()
