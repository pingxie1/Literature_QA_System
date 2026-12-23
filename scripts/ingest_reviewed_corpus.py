"""只读核对上游交付及历史语料，为 V2 增量导入 P020。"""
import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from _bootstrap import ROOT
from src.corpus.loader import paper_from_extraction

UPSTREAM = ROOT.parent / "语料清理与复核系统"


def verify(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"SHA-256 不一致，停止入库 {path}")


def ingest(upstream=UPSTREAM, data=ROOT / "data"):
    formal = upstream / "02_语料库" / "正式语料"
    database = upstream / "06_运行数据" / "流程.db"
    pending = {}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for number in range(1, 21):
            pid = f"P{number:03d}"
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
                if number < 20 or target.exists():
                    verify(target, digest)
                else:
                    pending[target] = src.read_bytes()
    paper = paper_from_extraction(json.loads(info.read_text(encoding="utf8")),
                                  review_status="PASS_WITH_REVIEW", source_file=f"data/raw/{md.name}")
    if paper.paper_id != pid:
        raise ValueError("交付文件与编号不符")
    meta = data / "metadata" / "papers" / f"{pid}.json"
    pending[meta] = paper.model_dump_json(indent=2).encode()
    pages = data / "raw" / md.with_suffix(".pages.json").name
    with TemporaryDirectory() as temp:
        (Path(temp) / md.name).write_bytes(md.read_bytes())
        subprocess.run([sys.executable, str(upstream / "04_清理程序" / "export_page_maps.py"),
                        temp], check=True, cwd=upstream)
        pending[pages] = (Path(temp) / pages.name).read_bytes()
    for path, content in pending.items():
        if path.exists():
            verify(path, hashlib.sha256(content).hexdigest())
    for path, content in pending.items():
        if not path.exists():
            with path.open("xb") as output:
                output.write(content)
            print("新增", path)
    print(f"{pid} {row[1]} 已交付，前 19 篇正文及结构化数据一致")


if __name__ == "__main__":
    ingest()
