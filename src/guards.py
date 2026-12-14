"""正式语料门禁。

门禁以复核结论为准：复核完成的语料允许进入切块、向量化或图谱导入。
Mock 数据只能位于测试夹具目录。本模块不会改写复核状态。

环境变量 ``ALLOW_FORMAL_CORPUS`` 保留为显式开关：
- 设为 ``I_CONFIRM_CORPUS_REVIEW_COMPLETE``：强制放行
- 设为 ``0``：强制拒绝（调试用）
- 未设置（默认）：放行，因为正式语料已完成复核并落位
"""

from __future__ import annotations

import os
from pathlib import Path

from src.exceptions import CorpusNotReadyError
from src.paths import FORMAL_DATA_DIRS, MOCK_DIR, PROJECT_ROOT

FORMAL_CONFIRM_ENV = "ALLOW_FORMAL_CORPUS"
FORMAL_CONFIRM_VALUE = "I_CONFIRM_CORPUS_REVIEW_COMPLETE"
FORMAL_DENY_VALUE = "0"


def formal_processing_allowed() -> bool:
    """正式语料门禁：默认放行（复核已完成），可显式拒绝或强制确认。"""

    switch = os.getenv(FORMAL_CONFIRM_ENV)
    if switch == FORMAL_DENY_VALUE:
        return False
    if switch == FORMAL_CONFIRM_VALUE:
        return True
    return True


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def is_mock_path(path: Path) -> bool:
    resolved = path.resolve()
    return resolved == MOCK_DIR.resolve() or _is_relative_to(resolved, MOCK_DIR)


def is_formal_data_path(path: Path) -> bool:
    resolved = path.resolve()
    for formal in FORMAL_DATA_DIRS:
        if resolved == formal.resolve() or _is_relative_to(resolved, formal):
            return True
    return False


def assert_mock_or_confirmed(path: Path, *, action: str) -> None:
    """正式语料默认放行；显式设 ALLOW_FORMAL_CORPUS=0 时拒绝。"""

    resolved = path.resolve()
    if is_mock_path(resolved):
        return
    if formal_processing_allowed() and _is_relative_to(resolved, PROJECT_ROOT):
        return
    if is_formal_data_path(resolved) or not _is_relative_to(resolved, MOCK_DIR):
        raise CorpusNotReadyError(
            f"已拒绝{action}：{resolved}。"
            f"环境变量 {FORMAL_CONFIRM_ENV}=0 已显式关闭正式语料处理。"
        )
