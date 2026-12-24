"""离线实验与回归的隔离输出保护。

防止脚本或测试在未显式授权时覆写历史正式语料、旧切块、ACTIVE、V2 full/shadow、
Curated v1 及 P001 人工基线。
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from src.paths import CHUNKS_DIR, DATA_DIR, GRAPH_DIR, PROJECT_ROOT


def protected_formal_paths() -> list[Path]:
    """受保护的正式数据目录与关键文件列表。"""
    return [
        DATA_DIR / "raw",
        DATA_DIR / "extraction",
        DATA_DIR / "metadata" / "papers",
        CHUNKS_DIR / "ACTIVE",
        CHUNKS_DIR / "v3_s30_pages",
        CHUNKS_DIR / "v3_s30_pages_p020",
        GRAPH_DIR / "v2" / "full",
        GRAPH_DIR / "v2" / "_shadow",
        GRAPH_DIR / "curated",
        PROJECT_ROOT / "storage" / "logs" / "kg_v2_spot_check.csv",
    ]


def assert_isolated_target(
    target: Path | str,
    *,
    allow_formal: bool = False,
    extra_protected: Iterable[Path | str] = (),
) -> Path:
    """在写文件前校验目标路径，若落入正式受保护目录则直接拒绝。"""
    resolved = Path(target).resolve()
    if allow_formal:
        return resolved
    protected = protected_formal_paths() + [Path(p) for p in extra_protected]
    for item in protected:
        rp = item.resolve()
        if resolved == rp or rp in resolved.parents or resolved in rp.parents:
            raise PermissionError(
                f"禁止写入正式受保护目录或文件：{resolved}（命中 {rp}）。"
                "请指定隔离输出目录，或仅在正式发布时显式传入 --allow-formal。"
            )
    return resolved
