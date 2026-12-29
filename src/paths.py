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

def embedding_index_slug(embedding: object | None) -> str | None:
    """返回云端向量索引的独立子目录名；本地/哈希返回 ``None``（沿用默认路径）。"""

    if embedding is None:
        return None
    if hasattr(embedding, "model_dump"):
        raw = embedding.model_dump()  # type: ignore[union-attr]
    elif isinstance(embedding, dict):
        raw = embedding
    else:
        raw = {
            "provider": getattr(embedding, "provider", None),
            "model_name": getattr(embedding, "model_name", None),
            "base_url": getattr(embedding, "base_url", None),
        }
    provider = str(raw.get("provider") or "local").strip().lower()
    if provider != "api":
        return None
    import re
    from src.embedding.api_model import embedding_endpoint_digest

    model_name = str(raw.get("model_name") or "unknown").strip().lower()
    safe_model = re.sub(r"[^a-z0-9._-]+", "_", model_name).strip("._-") or "unknown"
    digest = embedding_endpoint_digest(raw.get("base_url"))[:8]
    return f"api_{safe_model}_{digest}"


def vector_index_path(
    version: str | None = None,
    embedding: object | None = None,
    *,
    base_dir: Path | None = None,
) -> Path | None:
    """切块版本对应的向量索引路径。

    - ``local`` / ``hash`` / 未传 ``embedding``：沿用 ``storage/vector_db/indexes/<version>/vector_index.json``；
    - ``api``：按模型与端点摘要隔离到 ``storage/vector_db/indexes/<version>/api_<model>_<digest8>/vector_index.json``，
      绝不覆盖本地 BGE-M3 快照。
    """

    if version is None:
        from src.chunking.store import active_version

        version = active_version()
    if not version:
        return None
    root = base_dir if base_dir is not None else VECTOR_DB_DIR
    slug = embedding_index_slug(embedding)
    if slug:
        return root / "indexes" / version / slug / "vector_index.json"
    return root / "indexes" / version / "vector_index.json"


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
