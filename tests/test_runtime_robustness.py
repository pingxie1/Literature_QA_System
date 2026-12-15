"""运行时健壮性：日志文件不可写时降级，模型相对路径固定到工程根。"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

import src.paths as paths
from src.embedding.bge_m3 import BGEM3Embedding
from src.exceptions import DependencyError
from src.logging_utils import setup_logging
from src.retrieval.reranker import BgeReranker


def _restore_logger(logger: logging.Logger, handlers: list[logging.Handler]) -> None:
    for handler in logger.handlers:
        handler.close()
    logger.handlers.clear()
    logger.handlers.extend(handlers)


def test_unwritable_log_file_falls_back_to_stream(monkeypatch):
    logger = logging.getLogger("literature_qa")
    old_handlers = list(logger.handlers)
    logger.handlers.clear()

    def _deny(*args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(logging, "FileHandler", _deny)
    try:
        result = setup_logging(log_file=Path("unused.log"))
        assert result is logger
        assert len(result.handlers) == 1
        assert isinstance(result.handlers[0], logging.StreamHandler)
    finally:
        _restore_logger(logger, old_handlers)


def test_relative_model_path_is_anchored_to_project_root(monkeypatch):
    monkeypatch.setattr(paths, "PROJECT_ROOT", Path("D:/project-root"))
    absolute = Path("D:/somewhere/model")
    assert paths.resolve_project_path(absolute) == absolute
    assert paths.resolve_project_path("models/embedding/bge-m3") == (
        Path("D:/project-root") / "models" / "embedding" / "bge-m3"
    )


def test_model_adapters_report_project_relative_missing_paths():
    with pytest.raises(DependencyError) as embed_error:
        BGEM3Embedding("missing-embedding-model").load_model()
    assert str(paths.PROJECT_ROOT) in str(embed_error.value)

    with pytest.raises(DependencyError) as rerank_error:
        BgeReranker("missing-rerank-model").load_model()
    assert str(paths.PROJECT_ROOT) in str(rerank_error.value)
