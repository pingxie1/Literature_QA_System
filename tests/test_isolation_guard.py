"""T0 隔离路径与正式目录覆盖保护测试。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from src.corpus.isolation import assert_isolated_target
from src.paths import CHUNKS_DIR, DATA_DIR, GRAPH_DIR, PROJECT_ROOT


def test_assert_isolated_target_blocks_formal_paths(tmp_path):
    for forbidden in (
        DATA_DIR / "raw",
        DATA_DIR / "extraction",
        CHUNKS_DIR / "ACTIVE",
        CHUNKS_DIR / "v3_s30_pages",
        CHUNKS_DIR / "v3_s30_pages_p020",
        GRAPH_DIR / "v2" / "full",
        GRAPH_DIR / "v2" / "_shadow",
        GRAPH_DIR / "curated",
    ):
        with pytest.raises(PermissionError):
            assert_isolated_target(forbidden)
        with pytest.raises(PermissionError):
            assert_isolated_target(forbidden / "nested.json")

    allowed = assert_isolated_target(tmp_path / "isolated_out")
    assert allowed == (tmp_path / "isolated_out").resolve()


def test_scripts_reject_formal_dirs_before_writing(monkeypatch):
    # -X utf8 只对父进程生效，在 Windows 上让子进程按相同编码输出中文错误。
    monkeypatch.setenv("PYTHONUTF8", str(sys.flags.utf8_mode))
    # extract_graph 默认指向 data/graph/v2/full，不传 --output-dir 或故意传正式目录必须在写前拒绝
    proc = subprocess.run(
        [sys.executable, "scripts/extract_graph.py", "--paper", "P001"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "禁止写入正式受保护目录" in (proc.stderr + proc.stdout)

    # build_chunks 故意指向受保护正式版本 v3_s30_pages
    proc2 = subprocess.run(
        [sys.executable, "scripts/build_chunks.py", "--version", "v3_s30_pages", "--no-activate"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )
    assert proc2.returncode != 0
    assert "禁止写入正式受保护目录" in (proc2.stderr + proc2.stdout)

    # ingest_reviewed_corpus 故意指向正式 data 目录
    proc3 = subprocess.run(
        [sys.executable, "scripts/ingest_reviewed_corpus.py", "--data", str(DATA_DIR)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )
    assert proc3.returncode != 0
    assert "禁止写入正式受保护目录" in (proc3.stderr + proc3.stdout)
