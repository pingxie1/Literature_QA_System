"""历史交付只读，所有输出在 pytest 临时目录。"""
import json
import subprocess
import sys

import pytest

from src.paths import PROJECT_ROOT
from src.corpus.review_metadata import load_paper_review_metadata, ReviewMetadataError


def test_selected_papers_order_independent(tmp_path):
    upstream = PROJECT_ROOT.parent / "语料清理与复核系统"
    if not (upstream / "02_语料库/正式语料/Markdown/P021_clean.md").exists():
        pytest.skip("本机没有 P021 上游交付样本")
    snapshots = []
    for i, order in enumerate((["P020", "P021"], ["P021", "P020"])):
        root = tmp_path / str(i)
        subprocess.run([sys.executable, "-B", "scripts/ingest_reviewed_corpus.py",
                        "--data", str(root), "--papers", *order], check=True, cwd=PROJECT_ROOT)
        for pid in order:
            md = root / "raw" / f"{pid}_clean.md"
            for file in (md.with_suffix(".pages.json"), root / "metadata/papers" / f"{pid}.json"):
                assert json.loads(file.read_text("utf8"))["paper_id"] == pid
            bundle = load_paper_review_metadata(pid, md, root / "review_metadata")
            if pid == "P021":
                assert bundle["review"]["counts"]["sections_resolved"] == 6
        snapshots.append({str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()})
    assert snapshots[0] == snapshots[1]


def test_missing_declared_page_map(tmp_path):
    import hashlib
    md = tmp_path / "P099_clean.md"
    md.write_text("text", encoding="utf8")
    directory = tmp_path / "P099"
    directory.mkdir()
    sums = {"markdown": hashlib.sha256(md.read_bytes()).hexdigest(), "pages": "abc"}
    for name in ("references", "review"):
        content = b'{"paper_id":"P099"}'
        (directory / f"{name}.json").write_bytes(content)
        sums[name] = hashlib.sha256(content).hexdigest()
    (directory / "manifest.json").write_text(json.dumps(dict(
        protocol_version="1.0", paper_id="P099", sha256=sums)), encoding="utf8")
    with pytest.raises(ReviewMetadataError, match="pages.json"):
        load_paper_review_metadata("P099", md, tmp_path)


def test_fences_keep_offsets_without_erasing_content_page(tmp_path):
    from hashlib import sha256
    from src.chunking.pages import attach_pages, _set_pages
    from types import SimpleNamespace

    md = "```yaml\ntext\n```\nunknown"
    source = tmp_path / "P999_clean.md"
    pagefile = source.with_suffix(".pages.json")
    data = dict(schema=1, paper_id="P999", pdf_page_count=1,
                md_sha256=sha256(md.encode()).hexdigest(), printed={"1": 6440},
                lines=[dict(line=2, spans=[[4, 1]], method="pdf_text")],
                unresolved_lines=[1, 3, 4], format_only_lines=[1, 3])
    pagefile.write_text(json.dumps(data), encoding="utf8")
    blocks = [dict(block_id=str(i), content=s) for i,s in enumerate(["```yaml\ntext\n```", "unknown"])]
    attach_pages(blocks, source, md, "P999")
    assert [b["page"] for b in blocks] == [1, None]
    child = SimpleNamespace(metadata={})
    marks = [mark for _, _, mark in blocks[0]["_page_spans"]]
    _set_pages(child, marks)
    assert child.page == 1 and child.metadata["printed_pages"] == [6440]
    _set_pages(child, [marks[0]])
    assert child.page is None
    data["format_only_lines"].append(4)
    pagefile.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match="纯围栏"):
        attach_pages(blocks, source, md, "P999")
