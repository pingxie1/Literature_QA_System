"""只读核对上游交付及历史语料，支持隔离目录输出与正式目录覆盖保护。"""
import argparse
import hashlib
import json
import sqlite3
import re
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from _bootstrap import ROOT
from src.corpus.isolation import assert_isolated_target
from src.corpus.review_metadata import load_paper_review_metadata
from src.corpus.loader import paper_from_extraction

UPSTREAM = ROOT.parent / "语料清理与复核系统"


def verify(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"SHA-256 不一致，停止入库 {path}")


def ingest(upstream=UPSTREAM, data=ROOT / "data", *, allow_formal=False, metadata_dir=None, paper_ids=None):
    upstream = Path(upstream)
    data = Path(data)
    assert_isolated_target(data / "raw", allow_formal=allow_formal)
    assert_isolated_target(data / "extraction", allow_formal=allow_formal)
    assert_isolated_target(data / "metadata" / "papers", allow_formal=allow_formal)

    formal = upstream / "02_语料库" / "正式语料"
    database = upstream / "06_运行数据" / "流程.db"
    pending = {}
    ids = list(paper_ids) if paper_ids is not None else [f"P{i:03d}" for i in range(1, 21)]
    if not ids or len(set(ids)) != len(ids) or not all(re.fullmatch(r"P[0-9]{3,}", x) for x in ids):
        raise ValueError("请提供非空、唯一的论文编号清单")
    meta_root = Path(metadata_dir) if metadata_dir else formal / "复核元数据"
    if metadata_dir and not meta_root.is_dir():
        raise ValueError(f"未找到指定元数据目录 {meta_root}")
    legacy = []
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for pid in ids:
            number = int(pid[1:])
            row = db.execute("""
                SELECT state, batch, original_hash, meta_hash,
                    (SELECT count(*) FROM flags WHERE pid=docs.pid AND state IN ('待预审','待裁决'))
                FROM docs WHERE pid=?
            """, (pid,)).fetchone()
            if not row or row[0] != "已交付" or row[4]:
                raise ValueError(f"{pid} 尚未交付或有未裁决项")
            md = formal / "Markdown" / f"{pid}_clean.md"
            info, = (formal / "json结构化论文信息").glob(f"{pid}_*.json")
            for src, folder, digest in [(md, "raw", row[2]), (info, "extraction", row[3])]:
                verify(src, digest)
                target = data / folder / src.name
                if target.exists():
                    verify(target, digest)
                elif number < 20 and data.resolve() == (ROOT / "data").resolve():
                    verify(target, digest)
                else:
                    pending[target] = src.read_bytes()
            paper = paper_from_extraction(json.loads(info.read_text(encoding="utf-8-sig")),
                review_status="PASS_WITH_REVIEW", source_file=f"data/raw/{md.name}")
            if paper.paper_id != pid:
                raise ValueError(f"{pid} 交付文件与编号不符")
            meta = data / "metadata" / "papers" / f"{pid}.json"
            if number < 20 and meta.exists():
                if json.loads(meta.read_text("utf-8-sig")).get("paper_id") != pid:
                    raise ValueError(f"{pid} 旧版论文信息编号错配")
            else:
                pending[meta] = paper.model_dump_json(indent=2).encode()
            bundle = load_paper_review_metadata(pid, md, meta_root)
            page_src = md.with_suffix(".pages.json")
            if bundle:
                manifest = bundle["manifest"]
                if manifest.get("batch") != row[1] or not manifest["sha256"].get("pages"):
                    raise ValueError(f"{pid} 批次不匹配或缺少页码指纹")
                verify(info, manifest["sha256"].get("json"))
                if bundle["review"].get("unresolved_sections"):
                    raise ValueError(f"{pid} 附录有未决项")
                for name in ("manifest.json", "references.json", "review.json"):
                    pending[data / "review_metadata" / pid / name] = (meta_root / pid / name).read_bytes()
            elif (formal / "复核元数据" / pid).is_dir():
                raise ValueError(f"{pid} 已声明新版交付，不可缺少复核元数据")
            if page_src.exists():
                page = json.loads(page_src.read_text("utf-8-sig"))
                if page["paper_id"] != pid or page["md_sha256"] != hashlib.sha256(
                        md.read_text("utf-8-sig").encode()).hexdigest():
                    raise ValueError(f"{pid} 页码映射与正文不一致")
                pending[data / "raw" / page_src.name] = page_src.read_bytes()
            else:
                legacy.append(md)
    if legacy:
        with TemporaryDirectory() as temp:
            for md in legacy:
                (Path(temp) / md.name).write_bytes(md.read_bytes())
            subprocess.run([sys.executable, "-B", str(upstream / "04_清理程序" / "export_page_maps.py"),
                            temp], check=True, cwd=upstream)
            for md in legacy:
                pages = (Path(temp) / md.name).with_suffix(".pages.json")
                pending[data / "raw" / pages.name] = pages.read_bytes()

    for path, content in pending.items():
        if path.exists():
            verify(path, hashlib.sha256(content).hexdigest())
    for path, content in pending.items():
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(content)
            print("新增", path)
    print("已验证交付", ", ".join(ids))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", default=str(UPSTREAM), help="上游语料清理系统根目录")
    parser.add_argument("--data", default=str(ROOT / "data"), help="目标数据根目录（测试时必须传隔离目录）")
    parser.add_argument("--metadata-dir", default="", help="可选复核元数据来源目录")
    parser.add_argument("--allow-formal", action="store_true", help="显式允许写入正式 data 目录")
    parser.add_argument("--papers", nargs="+", help="指定论文编号，默认仅 P001–P020")
    args = parser.parse_args()
    ingest(
        upstream=Path(args.upstream), paper_ids=args.papers,
        data=Path(args.data),
        allow_formal=args.allow_formal,
        metadata_dir=args.metadata_dir or None,
    )


if __name__ == "__main__":
    main()
