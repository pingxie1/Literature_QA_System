"""日志。密钥、密码和 API token 不得进入日志。"""

from __future__ import annotations

import logging
from pathlib import Path

from src.paths import LOG_DIR

_SECRET_MARKERS = ("key", "password", "token", "secret", "authorization")


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage().lower()
        if any(marker in message and "=" in message for marker in _SECRET_MARKERS):
            record.msg = "[redacted log line containing credential material]"
            record.args = ()
        return True


def setup_logging(level: str = "INFO", log_file: Path | None = None) -> logging.Logger:
    """初始化根日志器。重复调用不会叠加 handler。"""

    logger = logging.getLogger("literature_qa")
    logger.setLevel(level.upper())
    logger.propagate = False
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    stream.addFilter(_RedactFilter())
    logger.addHandler(stream)

    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
        except OSError as exc:
            # 日志文件不可写不应阻断问答；保留 stderr handler 供诊断。
            logger.warning("无法写入日志文件 %s，仅使用标准错误输出: %s", log_file, exc)
        else:
            file_handler.setFormatter(formatter)
            file_handler.addFilter(_RedactFilter())
            logger.addHandler(file_handler)
    return logger


def get_logger(name: str) -> logging.Logger:
    """取子日志器。调用前应已 ``setup_logging``。"""

    setup_logging(log_file=LOG_DIR / "literature_qa.log")
    return logging.getLogger(f"literature_qa.{name}")
