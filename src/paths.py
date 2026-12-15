"""工程根路径。正式数据目录与 Mock 目录由此隔离。"""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def resolve_project_path(value: str | Path) -> Path:
    """把配置里的相对路径固定解析到工程根目录，不随启动 cwd 漂移。"""

    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return (PROJECT_ROOT / path).resolve()


DATA_DIR = PROJECT_ROOT / "data"
# 兼容旧引用；Mock 数据已删除，此目录不再参与任何流程。
MOCK_DIR = DATA_DIR / "mock"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
CHUNKS_DIR = DATA_DIR / "chunks"
GRAPH_DIR = DATA_DIR / "graph"
EXTRACTION_DIR = DATA_DIR / "extraction"
METADATA_DIR = DATA_DIR / "metadata"
PAPERS_META_DIR = METADATA_DIR / "papers"       # 正式文献元数据视图（load_corpus 读取）
REVIEWS_DIR = METADATA_DIR / "reviews"          # 原始复核结论归档
STORAGE_DIR = PROJECT_ROOT / "storage"
VECTOR_DB_DIR = STORAGE_DIR / "vector_db"
CACHE_DIR = STORAGE_DIR / "cache"
LOG_DIR = STORAGE_DIR / "logs"

def vector_index_path(version: str | None = None) -> Path | None:
    """切块版本对应的向量索引路径（``storage/vector_db/indexes/<version>/``）。

    S30 起新版本索引写到版本化目录，不覆盖旧版 ``storage/vector_db/vector_index.json``；
    无切块版本（例如测试临时目录）时返回 ``None``，调用方回退旧路径。
    """

    if version is None:
        from src.chunking.store import active_version

        version = active_version()
    if not version:
        return None
    return VECTOR_DB_DIR / "indexes" / version / "vector_index.json"


FORMAL_DATA_DIRS = (
    RAW_DIR,
    PROCESSED_DIR,
    CHUNKS_DIR,
    GRAPH_DIR,
    EXTRACTION_DIR,
    DATA_DIR / "metadata",
    DATA_DIR / "evaluation",
    VECTOR_DB_DIR,
)
