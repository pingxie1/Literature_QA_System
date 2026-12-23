"""导出未裁决的 V2 草稿和 K1 对照，永不写入正式核验表。"""
import json

from _bootstrap import ROOT


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def draft(path, decisions):
    paper = read(path)["paper"]
    pid = paper["paper_id"]
    rows = []
    for field in ("method.proposed", "method.used_not_proposed", "datasets", "metrics", "task"):
        values = paper["method"][field.split(".")[1]] if field.startswith("method") else paper[field]
        for i, item in enumerate(values):
            rows.append(dict(source_field=f"paper.{field}[{i}]", raw_name=item.get("name") or item["text"],
                             quote=item["evidence"]["quote"], decided_by=None))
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
