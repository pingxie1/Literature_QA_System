"""仅将明确的人工作答写回核验表。任何冲突均在落盘前报告。"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

if __package__:
    from .build_review_sheet import FULL, ROOT, SHEET, final_verdict, read_sheet, validate
else:
    from build_review_sheet import FULL, ROOT, SHEET, final_verdict, read_sheet, validate

from src.extraction.alias import ALIAS_DIR, check_review_table


def unique(values):
    (value,) = values
    return value


def apply_one(table, row, doc):
    fix = validate(row)
    if row["human_verdict"] != "agree":
        fix = {}
    op = fix.get("op")
    kind, src, dst = row["relation_type"], row["source"], row["target"]
    result = final_verdict(row)
    note = row["human_note"].strip() or row["agent_reason"]
    if result == "incorrect" and not op:
        # 未提供机器可执行修正时，不能把被否决的旧边升级为高置信度。
        table.setdefault("review_decisions", {})[row["row_id"]] = dict(
            verdict=result, note=note, verified_by="human")
        return
    if op in {"reject_citation", "cite_surface", "not_cited"} or kind == "CITES":
        position = fix.get("position")
        if position is None:
            candidates = [e for e in doc["entities"]
                          if e.get("external") and e["canonical_name"] == dst]
            if len(candidates) > 1:
                row_quotes = row.get("quotes", "")
                matched = [
                    e for e in candidates
                    if any(
                        r.get("relation_type") == "CITES"
                        and r.get("target_entity_id") == e.get("entity_id")
                        and "\n".join(ev["evidence_text"] for ev in r.get("evidence", [])) == row_quotes
                        for r in doc.get("relations", [])
                    )
                ]
                if matched:
                    candidates = matched
            position = unique(e["reference_position"] for e in candidates)
        if not any(e.get("reference_position") == position and (kind != "CITES" or
                   e["canonical_name"] == dst) for e in doc["entities"]):
            raise ValueError("引用位置或题名已漂移")
        item = table["citations"].setdefault(str(position), dict(decision="CONFIRMED", decided_by="human"))
        if op:
            decision = {"reject_citation": "REJECTED", "cite_surface": "CONFIRMED",
                        "not_cited": "NOT_CITED"}[op]
            if item.get("k1_id") and decision != item["decision"]:
                raise ValueError("与 K1 裁决冲突")
            item.update(decision=decision, basis=fix.get("basis") or note)
            item.pop("surface", None)
            if op == "cite_surface":
                item["surface"] = fix["surface"]
    elif op == "reject_applied_to" or kind == "APPLIED_TO":
        item = unique(a for a in table["applied_to"] if a["method"] == src and a["task"] == dst)
        if op:
            item.update(decision="REJECTED", basis=note)
    elif op in {"exclude_entry", "set_relation"} or kind in {
            "PROPOSES", "USES", "USES_DATASET", "EVALUATES_WITH"}:
        field = fix.get("source_field")
        if op == "exclude_entry" and not field:
            raise ValueError("排除条目必须指定 source_field")
        item = unique(e for e in table["entries"] if (not field or e["source_field"] == field)
                      and (e.get("canonical_name") == dst or (field and field != "body"
                           and row["kind"] == "review_item")))
        if op == "exclude_entry":
            item.update(origin="excluded", relation_type=None, basis=note)
            item.pop("entity_type", None)
            table["applied_to"] = [a for a in table.get("applied_to", [])
                                   if dst not in (a["method"], a["task"])]
        elif op == "set_relation":
            rel = fix["relation_type"]
            proposes = rel == "PROPOSES"
            item.update(relation_type=rel, origin="proposed_by_this_paper" if proposes else "used",
                        basis=note)
            item.pop("confirmed_contribution", None)
            if proposes:
                item["confirmed_contribution"] = True
            if item.get("entity_type") == "Method":
                item["role"] = "proposed_contribution" if proposes else fix.get("role", "other")
    elif kind == "AUTHORED_BY":
        item = table.setdefault("authors", {}).setdefault(dst, {})
    else:
        # 没有可定位独立书目时只记复核意见，绝不把错误的书目当作端点。
        item = table.setdefault("review_decisions", {}).setdefault(row["row_id"], {})
        item.update(issue=row["target"], verdict=result, human_verdict=row["human_verdict"], note=note)
    item["verified_by"] = "human"


def apply(rows, directory=ALIAS_DIR / "v2", full=FULL, sources=ROOT / "data/extraction"):
    grouped = defaultdict(list)
    for row in rows:
        if row["human_verdict"]:
            if not re.fullmatch(r"P[0-9]{3}", row["paper"]):
                raise ValueError("论文编号错误")
            grouped[row["paper"]].append(row)
    changes = {}
    count = 0
    for pid, decisions in grouped.items():
        path = directory / (pid + ".json")
        table = json.loads(path.read_text(encoding="utf8"))
        doc = json.loads((full / (pid + "_graph.json")).read_text(encoding="utf8"))
        paper = json.loads(unique(sources.glob(pid + "_*.json")).read_text(encoding="utf8"))["paper"]
        for row in decisions:
            before = json.dumps(table, ensure_ascii=False)
            apply_one(table, row, doc)
            count += before != json.dumps(table, ensure_ascii=False)
        check_review_table(table, pid, paper)
        out = json.dumps(table, ensure_ascii=False, indent=2) + "\n"
        if path.read_text(encoding="utf8") != out:
            changes[path] = out
    for path, content in changes.items():
        temp = path.with_suffix(".tmp")
        temp.write_text(content, encoding="utf8", newline="\n")
        temp.replace(path)
    return count, len(rows)-count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sheet", type=Path, default=SHEET)
    args = parser.parse_args()
    try:
        rows = read_sheet(args.sheet)
        count, skipped = apply(rows)
    except (ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"已应用 0 / 跳过 0 / 冲突 1（首个错误） {exc}") from exc
    print(f"已应用 {count} / 跳过 {skipped} / 冲突 0")


if __name__ == "__main__":
    main()
