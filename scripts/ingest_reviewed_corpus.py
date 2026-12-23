"""把已复核的 19 篇文献整合进系统的数据目录。

来源：D:/毕设/Literature Question Answering System Integrating RAG and Knowledge Graph/data/literature
去向（均按 src/paths.py 的正式目录约定）：
    data/raw/         <- papers/P00X/P00X_clean.md            正文
    data/extraction/  <- papers/P00X/P00X_*.json              v1.1 结构化抽取
    data/metadata/    <- evidence/P00X/P00X_review.json       复核结论
    data/metadata/    <- 自动生成的 P00X_meta.json            Paper 元数据视图

幂等：重复执行只覆盖目标文件，不修改任何来源文件。
复核状态取自 review.json 的 decision 字段，脚本不会自行提升状态。
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from _bootstrap import ROOT

# 来源目录：复核完成后的语料库（只读）
SOURCE = Path(
    "D:/毕设/Literature Question Answering System Integrating RAG and Knowledge Graph/data/literature"
)

RAW_DIR = ROOT / "data" / "raw"
EXTRACTION_DIR = ROOT / "data" / "extraction"
METADATA_DIR = ROOT / "data" / "metadata"
PAPERS_META_DIR = METADATA_DIR / "papers"       # Paper 元数据视图，load_corpus 读这里
REVIEWS_DIR = METADATA_DIR / "reviews"          # 原始复核结论，仅归档不参与加载

ALLOWED_DECISIONS = {"PASS", "PASS_WITH_REVIEW"}


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def ingest() -> int:
    if not SOURCE.is_dir():
        print(f"来源目录不存在: {SOURCE}")
        return 1

    for folder in (RAW_DIR, EXTRACTION_DIR, METADATA_DIR, PAPERS_META_DIR, REVIEWS_DIR):
        folder.mkdir(parents=True, exist_ok=True)

    review_files = sorted((SOURCE / "evidence").glob("P0*/P0*_review.json"))
    if not review_files:
        print("未找到任何复核文件")
        return 1

    ok_count = 0
    skipped: list[str] = []
    for review_file in review_files:
        paper_id = review_file.stem.split("_")[0]
        review = _read_json(review_file)
        decision = review.get("decision")
        if decision not in ALLOWED_DECISIONS:
            skipped.append(f"{paper_id}: decision={decision}")
            continue

        paper_dir = SOURCE / "papers" / paper_id
        if not paper_dir.is_dir():
            skipped.append(f"{paper_id}: 缺少 papers 目录")
            continue

        clean_md = paper_dir / f"{paper_id}_clean.md"
        extraction_candidates = [p for p in paper_dir.glob("*.json") if not p.name.endswith(".pages.json")]
        if not clean_md.is_file() or not extraction_candidates:
            skipped.append(f"{paper_id}: 缺少 clean.md 或结构化 JSON")
            continue

        # 正文 -> data/raw
        shutil.copy2(clean_md, RAW_DIR / clean_md.name)
        pages = clean_md.with_suffix(".pages.json")
        if pages.is_file():
            shutil.copy2(pages, RAW_DIR / pages.name)
        # 结构化抽取 + 复核结论 -> data/extraction / data/metadata
        for src in extraction_candidates:
            shutil.copy2(src, EXTRACTION_DIR / src.name)
        shutil.copy2(review_file, REVIEWS_DIR / review_file.name)

        # 生成 Paper 元数据视图（供 load_corpus 使用，状态来自复核结论）
        extraction = _read_json(extraction_candidates[0])
        paper_block = extraction.get("paper", extraction)

        def field(name: str):
            raw = paper_block.get(name)
            if isinstance(raw, dict) and "value" in raw:
                return raw["value"]
            return raw

        authors_raw = paper_block.get("authors") or []
        authors = []
        for item in authors_raw:
            if isinstance(item, str):
                authors.append(item)
            elif isinstance(item, dict) and item.get("name"):
                authors.append(str(item["name"]))

        year = field("year")
        if year in {"unknown", "", None}:
            year = None
        elif isinstance(year, str) and year.isdigit():
            year = int(year)
        if not isinstance(year, int):
            year = None

        abstract = field("abstract")
        if abstract in {"unknown", ""}:
            abstract = None

        meta = {
            "paper_id": paper_id,
            "title": str(field("title") or ""),
            "authors": authors,
            "year": year,
            "abstract": None if abstract is None else str(abstract),
            "source_file": str((RAW_DIR / clean_md.name).relative_to(ROOT)),
            "review_status": decision,
            "dataset": "formal",
        }
        (PAPERS_META_DIR / f"{paper_id}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        ok_count += 1

    # 写整合清单
    manifest = {
        "source": str(SOURCE),
        "paper_count": ok_count,
        "review_status_basis": "review.json -> decision",
        "targets": {
            "raw": str(RAW_DIR.relative_to(ROOT)),
            "extraction": str(EXTRACTION_DIR.relative_to(ROOT)),
            "paper_metadata": str(PAPERS_META_DIR.relative_to(ROOT)),
            "reviews": str(REVIEWS_DIR.relative_to(ROOT)),
        },
        "skipped": skipped,
    }
    (METADATA_DIR / "ingest_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"已整合 {ok_count} 篇复核文献")
    print(f"  raw:        {RAW_DIR}")
    print(f"  extraction: {EXTRACTION_DIR}")
    print(f"  metadata:   {METADATA_DIR}")
    if skipped:
        print("跳过:")
        for line in skipped:
            print("  -", line)
    return 0


if __name__ == "__main__":
    sys.exit(ingest())
