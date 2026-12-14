"""从文献对象抽出稳定的元数据视图，不回写源文件。"""

from __future__ import annotations

from src.schemas.paper import Paper


def extract_metadata(paper: Paper) -> dict:
    """返回可序列化的元数据。不包含正文，也不提升复核状态。"""

    return {
        "paper_id": paper.paper_id,
        "title": paper.title,
        "authors": list(paper.authors),
        "year": paper.year,
        "abstract": paper.abstract,
        "source_file": paper.source_file,
        "review_status": paper.review_status.value,
        "dataset": paper.dataset,
        "formally_admissible": paper.formally_admissible(),
    }
