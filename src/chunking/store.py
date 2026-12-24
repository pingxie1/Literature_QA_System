"""切块产物的唯一读取口：版本化目录 + ``ACTIVE`` 指针。

脚本与运行时都从这里取块，避免「磁盘一套、内存重算一套」静默分叉。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.chunking.parser import resolve_source
from src.exceptions import CorpusNotReadyError
from src.paths import CHUNKS_DIR
from src.schemas.chunk import Chunk
from src.schemas.paper import Paper

ACTIVE_FILE = CHUNKS_DIR / "ACTIVE"


def page_sources(papers: list[Paper]) -> dict[str, str]:
    """正文或独立映射更新，都应使旧页码失效。"""
    sources = {}
    for paper in papers:
        md = resolve_source(paper.source_file)
        path = md.with_suffix(".pages.json")
        if path.is_file():
            digest = hashlib.sha256(md.read_bytes())
            digest.update(b"\0")
            digest.update(path.read_bytes())
            sources[paper.paper_id] = digest.hexdigest()
    return sources


def active_version() -> str | None:
    if not ACTIVE_FILE.is_file():
        return None
    value = ACTIVE_FILE.read_text(encoding="utf-8").strip()
    return value or None


def version_dir(version: str | None = None) -> Path:
    name = version or active_version()
    if not name:
        raise CorpusNotReadyError("找不到 data/chunks/ACTIVE，请先运行 build_chunks.py")
    path = CHUNKS_DIR / name
    if not path.is_dir():
        raise CorpusNotReadyError(f"切块产物目录不存在: {path}")
    return path


def _read_jsonl(path: Path) -> list[Chunk]:
    if not path.is_file():
        raise CorpusNotReadyError(f"缺少切块产物: {path}")
    chunks: list[Chunk] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                chunks.append(Chunk.model_validate(json.loads(line)))
    return chunks


def load_artifacts_from_dir(directory: Path) -> tuple[list[Chunk], list[Chunk], dict]:
    """从指定隔离目录读取 ``(子块+引用, 父块, build_report)``。"""

    if not directory.is_dir():
        raise CorpusNotReadyError(f"切块产物目录不存在: {directory}")
    children = _read_jsonl(directory / "chunks.jsonl")
    parents = _read_jsonl(directory / "parents.jsonl")
    report_path = directory / "build_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
    return children, parents, report


def load_artifacts(version: str | None = None) -> tuple[list[Chunk], list[Chunk], dict]:
    """返回 ``(子块+引用, 父块, build_report)``。"""

    return load_artifacts_from_dir(version_dir(version))


def check_artifacts(
    report: dict,
    chunking_config: dict,
    corpus_fingerprint: str | None,
) -> str | None:
    """产物是否由「当前参数 + 当前语料」生成。返回错误说明，``None`` 表示可用。"""

    recorded = report.get("chunking_config")
    if recorded is not None and recorded != chunking_config:
        diff = {
            key: (recorded.get(key), chunking_config.get(key))
            for key in sorted(set(recorded) | set(chunking_config))
            if recorded.get(key) != chunking_config.get(key)
        }
        return f"切块参数与产物不一致: {diff}"
    recorded_fp = (report.get("corpus_fingerprint") or {}).get("sha1")
    if recorded_fp and corpus_fingerprint and recorded_fp != corpus_fingerprint:
        return "语料正文与产物指纹不一致"
    return None
