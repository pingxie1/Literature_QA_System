"""读取文献元数据。

当前只保证 Mock JSON 和抽取结果适配器可用。
指向正式目录时默认拒绝，且不会把复核状态改成通过。
"""

from __future__ import annotations

import json
from pathlib import Path

from src.exceptions import CorpusNotReadyError, DataValidationError
from src.guards import assert_mock_or_confirmed
from src.schemas.paper import Paper, ReviewStatus


def paper_from_extraction(
    payload: dict,
    *,
    review_status: str = ReviewStatus.UNREVIEWED.value,
    source_file: str,
) -> Paper:
    """把抽取规范 v1.1 的记录收成 ``Paper``。

    ``quality_report`` 不能代替人工复核结论。未传入 ``review_status`` 时保持
    ``unreviewed``，即使字段看起来完整也不会变成 ``PASS``。
    """

    if not isinstance(payload, dict):
        raise DataValidationError("抽取记录必须是对象")
    paper_block = payload.get("paper", payload)
    if not isinstance(paper_block, dict):
        raise DataValidationError("缺少 paper 对象")

    def _value(field: str):
        raw = paper_block.get(field)
        if isinstance(raw, dict) and "value" in raw:
            return raw.get("value")
        return raw

    authors_raw = paper_block.get("authors") or []
    authors: list[str] = []
    if isinstance(authors_raw, list):
        for item in authors_raw:
            if isinstance(item, str):
                authors.append(item)
            elif isinstance(item, dict) and item.get("name"):
                authors.append(str(item["name"]))

    year = _value("year")
    if year in {"unknown", "", None}:
        year = None
    elif isinstance(year, str) and year.isdigit():
        year = int(year)

    abstract = _value("abstract")
    if abstract in {"unknown", ""}:
        abstract = None

    title = _value("title") or ""
    return Paper(
        paper_id=str(paper_block.get("paper_id") or ""),
        title=str(title),
        authors=authors,
        year=year if isinstance(year, int) else None,
        abstract=None if abstract is None else str(abstract),
        source_file=source_file,
        review_status=review_status,
        dataset="formal",
    )


def load_paper(file_path: str | Path) -> Paper:
    """读取单篇 Mock 或正式元数据 JSON。不读取、不改写复核工作台。"""

    path = Path(file_path)
    assert_mock_or_confirmed(path, action="加载文献")
    if path.suffix.lower() != ".json":
        raise DataValidationError(f"文献元数据必须是 JSON: {path.name}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"JSON 无法解析: {path.name}") from exc
    if not isinstance(payload, dict):
        raise DataValidationError("文献 JSON 顶层必须是对象")

    if "schema_version" in payload and "paper" in payload:
        status = payload.get("review_status", ReviewStatus.UNREVIEWED.value)
        return paper_from_extraction(payload, review_status=str(status), source_file=str(path))

    if "review_status" not in payload:
        raise CorpusNotReadyError(f"{path.name} 缺少 review_status，拒绝当作可处理文献")
    paper = Paper.model_validate({**payload, "source_file": payload.get("source_file") or str(path)})
    return paper


def load_corpus(directory: str | Path) -> list[Paper]:
    """读取目录下的文献 JSON。当前读取正式复核语料的元数据视图目录。"""

    folder = Path(directory)
    assert_mock_or_confirmed(folder, action="加载语料目录")
    if not folder.is_dir():
        raise DataValidationError(f"语料目录不存在: {folder}")
    papers: list[Paper] = []
    for path in sorted(folder.glob("*.json")):
        papers.append(load_paper(path))
    return papers
