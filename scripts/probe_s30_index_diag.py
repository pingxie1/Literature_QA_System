"""S30：切块/索引只读诊断（不调用 LLM、不改任何产物）。

输出统计到 ``data/evaluation/s30_index_diag.json``：
1. 被 min_indexable_chars / 短段落规则挡在索引外的全部子块及噪声分类；
2. P002:c0028 / P002:c0055 的切块、父块、索引与 S29 重排分数证据；
3. 19 篇 38 题中未进 top5 / 未进 top30 的全部样本与 gold 块元数据。
"""

from __future__ import annotations

import collections
import json
import re
import sys
import time
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401

from src.chunking.store import load_artifacts
from src.retrieval.index_text import render_index_text, render_context_text

OUT = ROOT / "data/evaluation/s30_index_diag.json"


def _noise_category(chunk) -> str:
    t = chunk.content.strip()
    meta = chunk.metadata
    zone = meta.get("zone")
    if "@" in t and re.search(r"[\w.+-]+@[\w.-]+", t):
        return "email"
    if "http://" in t or "https://" in t:
        return "url"
    if zone == "footnotes" or re.match(r"^\$?\^?\{?\d+\}?\$", t):
        return "footnote_or_affiliation_note"
    if zone == "appendix":
        return "appendix_boilerplate_or_appendix_text"
    if meta.get("overlap_prefix_chars", 0) and len(t) < 90:
        return "short_overlap_fragment"
    # 作者/单位行：大量首字母大写人名、逗号分列、以逗号结尾或无句末标点
    if (
        t.endswith(",")
        or re.search(r"University|Institute|Research|Laborator|Department|School|College|Academy", t)
        and not t.endswith(".")
    ):
        return "author_or_affiliation"
    if t[-1] not in ".!?:":
        return "non_sentence_fragment"
    if len(re.findall(r"[A-Za-z]{2,}", t)) < 4:
        return "too_few_words"
    if len(t) < 90:
        return "short_prose_below_90"
    return "substantive_short_prose"


def _chunk_brief(chunk) -> dict:
    return {
        "chunk_id": chunk.chunk_id,
        "paper_id": chunk.paper_id,
        "block_type": chunk.block_type.value,
        "block_id": chunk.metadata.get("block_id"),
        "part_index": chunk.metadata.get("part_index"),
        "part_count": chunk.metadata.get("part_count"),
        "zone": chunk.metadata.get("zone"),
        "section_path": chunk.metadata.get("section_path"),
        "length": len(chunk.content.strip()),
        "indexable": chunk.metadata.get("indexable") is True,
        "content": chunk.content,
    }


def main() -> int:
    children, parents, report = load_artifacts()
    by_id = {c.chunk_id: c for c in children}
    parent_by_id = {p.chunk_id: p for p in parents}
    kids = [c for c in children if c.metadata.get("level") == "child"]
    dropped = [c for c in kids if c.metadata.get("indexable") is not True]

    # 1) 被挡在索引外的所有子块与分类
    by_type = collections.Counter(c.block_type.value for c in dropped)
    by_zone = collections.Counter(c.metadata.get("zone") for c in dropped)
    categories = collections.Counter()
    dropped_rows = []
    for c in dropped:
        cat = _noise_category(c)
        categories[cat] += 1
        dropped_rows.append(
            {
                "chunk_id": c.chunk_id,
                "block_type": c.block_type.value,
                "zone": c.metadata.get("zone"),
                "length": len(c.content.strip()),
                "category": cat,
                "section_path": c.metadata.get("section_path"),
                "content": c.content,
            }
        )

    # 2) P002:c0028 / c0055
    focus = {}
    for cid in ("P002:c0028", "P002:c0055", "P002:c0045", "P002:c0093"):
        c = by_id.get(cid)
        if not c:
            focus[cid] = {"missing": True}
            continue
        p = parent_by_id.get(c.metadata.get("parent_id"))
        siblings = [
            x.chunk_id
            for x in kids
            if x.paper_id == c.paper_id and x.metadata.get("block_id") == c.metadata.get("block_id")
        ]
        focus[cid] = {
            **_chunk_brief(c),
            "caption_text": c.metadata.get("caption_text"),
            "caption_chunk_id": c.metadata.get("caption_chunk_id"),
            "overlap_prefix_chars": c.metadata.get("overlap_prefix_chars"),
            "parent_id": c.metadata.get("parent_id"),
            "parent_length": len(p.content) if p else None,
            "sibling_chunk_ids": siblings,
            "index_text": render_index_text(c),
            "rerank_text": render_context_text(
                c.metadata,
                c.content,
                block_type=c.block_type.value,
                caption=c.metadata.get("caption_text"),
            ),
        }

    c0055_parent = None
    c55 = by_id.get("P002:c0055")
    if c55 and c55.metadata.get("parent_id") in parent_by_id:
        p = parent_by_id[c55.metadata["parent_id"]]
        c0055_parent = {
            "parent_id": p.chunk_id,
            "length": len(p.content),
            "children": [
                x.chunk_id
                for x in kids
                if x.metadata.get("parent_id") == p.chunk_id
            ],
        }

    # S29 基线重排证据（已有的离线结果，只读）
    rerank_evidence = {}
    s29_path = ROOT / "data/evaluation/s29_rerank_variants.json"
    if s29_path.is_file():
        s29 = json.loads(s29_path.read_text(encoding="utf-8"))
        for row in s29.get("rows", []):
            if row["probe_id"] not in {"Q1", "Q4"}:
                continue
            v0 = row["variants"]["V0_current"]
            rerank_evidence[row["probe_id"]] = {
                "pool_size": row["pool_size"],
                "top5": v0["top5"],
                "scores": {
                    cid: v0["scores"][cid]
                    for cid in ("P002:c0028", "P002:c0055", "P002:c0045", "P002:c0093")
                    if cid in v0["scores"]
                },
                "ranks": {
                    cid: v0["ranks"][cid]
                    for cid in ("P002:c0028", "P002:c0055", "P002:c0045", "P002:c0093")
                    if cid in v0["ranks"]
                },
            }

    # 3) 19 篇 38 题未命中样本
    eval19 = {}
    misses = []
    eval19_path = ROOT / "data/evaluation/s29_eval19_v2.json"
    if eval19_path.is_file():
        data = json.loads(eval19_path.read_text(encoding="utf-8"))
        tasks = {f"{t['paper_id']}:{t['field']}": t for t in data.get("tasks", [])}
        rows = data.get("rows", [])
        eval19 = {
            "total": len(rows),
            "hit_at_5": sum(1 for r in rows if r.get("hit_at_5")),
            "in_top30": sum(1 for r in rows if r.get("in_top30")),
            "mrr": round(sum(r["mrr"] for r in rows) / len(rows), 4) if rows else None,
        }
        for r in rows:
            if r.get("hit_at_5") and r.get("first_gold_rank", 99) <= 5:
                continue
            gid = r["gold_chunk_ids"][0]
            c = by_id.get(gid)
            t = tasks.get(f"{r['paper_id']}:{r['field']}", {})
            misses.append(
                {
                    "paper_id": r["paper_id"],
                    "field": r["field"],
                    "name": r.get("name"),
                    "question": r["question"],
                    "gold_chunk_id": gid,
                    "gold_rank_top30": r.get("gold_ranks_top30"),
                    "hit_at_5": r.get("hit_at_5"),
                    "in_top30": r.get("in_top30"),
                    "top5": r.get("top5"),
                    "name_in_gold_content": str(r.get("name") or "").casefold()
                    in (c.content.casefold() if c else ""),
                    "gold_chunk": _chunk_brief(c) if c else None,
                    "index_text": render_index_text(c) if c else None,
                    "task_name": t.get("name"),
                }
            )

    out = {
        "schema": 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "chunk_version": (ROOT / "data/chunks/ACTIVE").read_text(encoding="utf-8").strip(),
        "counts": {
            "children_total": len(children),
            "kids": len(kids),
            "indexable": len(kids) - len(dropped),
            "dropped_total": len(dropped),
            "dropped_by_block_type": dict(by_type),
            "dropped_by_zone": dict(by_zone),
            "dropped_paragraph_categories": dict(categories),
        },
        "min_indexable_chars": report.get("chunking_config", {}).get("min_indexable_chars"),
        "child_min": report.get("chunking_config", {}).get("child_min"),
        "focus_chunks": focus,
        "c0055_parent": c0055_parent,
        "s29_rerank_evidence": rerank_evidence,
        "eval19_summary": eval19,
        "eval19_misses": misses,
        "dropped_all": dropped_rows,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        "DROPPED",
        len(dropped),
        dict(by_type),
        "categories=",
        dict(categories),
    )
    print("FOCUS c0028:", {k: focus.get("P002:c0028", {}).get(k) for k in ("length", "zone", "part_count", "section_path", "parent_id")})
    print("FOCUS c0055:", {k: focus.get("P002:c0055", {}).get(k) for k in ("length", "part_count", "overlap_prefix_chars", "section_path")})
    print("RERANK EVIDENCE:", json.dumps(rerank_evidence, ensure_ascii=False))
    print("EVAL19:", eval19)
    for m in misses:
        print(
            f"MISS {m['paper_id']}:{m['field']} rank30={m['gold_rank_top30']} "
            f"name_in_gold={m['name_in_gold_content']} gold={m['gold_chunk_id']} "
            f"len={m['gold_chunk']['length'] if m['gold_chunk'] else None} "
            f"section={m['gold_chunk']['section_path'][-1:] if m['gold_chunk'] else None}"
        )
    print("WROTE", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
