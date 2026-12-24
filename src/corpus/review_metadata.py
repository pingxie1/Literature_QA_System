"""下游读取与校验上游交付的 `复核元数据/<pid>/`（T1 / T3 / T6）。

兼容规则：
- 未提供元数据目录、或该篇不存在 `manifest.json` 时，返回 ``None``（旧版兼容模式）。
- 存在 `manifest.json` 时即声明为新版交付：若缺文件、SHA-256 不符、协议版本未知、
  或存在失效/阻断裁决，立即抛出 :class:`ReviewMetadataError`（含文件名与原因）阻断该候选版本。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

SUPPORTED_PROTOCOL_VERSIONS = frozenset({"1.0"})


class ReviewMetadataError(ValueError):
    """新版复核元数据校验失败，必须阻断候选版本，不得静默降级。"""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_md_text(md_text: str) -> str:
    normalized = md_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    return hashlib.sha256(normalized).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ReviewMetadataError(f"缺少元数据文件：{path.name}（路径：{path}）")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise ReviewMetadataError(f"元数据 JSON 解析失败：{path.name}（{exc}）") from exc
    if not isinstance(data, dict):
        raise ReviewMetadataError(f"元数据顶层必须为对象：{path.name}")
    return data


def load_paper_review_metadata(
    paper_id: str,
    md_path: Path,
    metadata_dir: Path | None = None,
    *,
    md_text: str | None = None,
    require_valid_decisions: bool = True,
) -> dict[str, Any] | None:
    """加载并校验单篇复核元数据。无 `manifest.json` 返回 ``None``（兼容旧版）。"""
    if metadata_dir is None:
        return None
    paper_dir = Path(metadata_dir) / paper_id
    manifest_path = paper_dir / "manifest.json"
    if not manifest_path.is_file():
        # 若目录存在但缺 manifest.json（却放了 references.json / review.json），视为不完整的新版交付
        if paper_dir.is_dir() and any(paper_dir.glob("*.json")):
            raise ReviewMetadataError(
                f"{paper_id} 存在复核元数据目录但缺少 manifest.json（目录：{paper_dir}）"
            )
        return None

    manifest = _read_json(manifest_path)
    version = str(manifest.get("protocol_version") or "")
    if version not in SUPPORTED_PROTOCOL_VERSIONS:
        raise ReviewMetadataError(
            f"manifest.json 协议版本未知：{version!r}（支持：{sorted(SUPPORTED_PROTOCOL_VERSIONS)}）"
        )
    if manifest.get("paper_id") != paper_id:
        raise ReviewMetadataError(
            f"manifest.json 论文编号不匹配：期望 {paper_id}，实际 {manifest.get('paper_id')!r}"
        )

    checksums = manifest.get("sha256")
    if not isinstance(checksums, dict):
        raise ReviewMetadataError("manifest.json 缺少 sha256 校验表")

    # 校验正文 Markdown 哈希
    expected_md_sha = checksums.get("markdown")
    if not expected_md_sha:
        raise ReviewMetadataError("manifest.json 缺少 sha256.markdown")
    actual_md_text = md_text if md_text is not None else md_path.read_text(encoding="utf-8-sig")
    if sha256_md_text(actual_md_text) != expected_md_sha:
        raise ReviewMetadataError(
            f"{md_path.name} 哈希与 manifest.json 不符（正文已变更或版本错配）"
        )

    # 校验必需的 references.json 与 review.json
    loaded: dict[str, Any] = {"manifest": manifest, "mode": "v2_metadata"}
    for key, filename in (("references", "references.json"), ("review", "review.json")):
        fpath = paper_dir / filename
        expected_sha = checksums.get(key)
        if not expected_sha:
            raise ReviewMetadataError(f"manifest.json 缺少 sha256.{key}（文件：{filename}）")
        if not fpath.is_file():
            raise ReviewMetadataError(f"缺少声明的元数据文件：{filename}（目录：{paper_dir}）")
        actual_sha = sha256_file(fpath)
        if actual_sha != expected_sha:
            raise ReviewMetadataError(
                f"{filename} 哈希不符：期望 {expected_sha[:12]}，实际 {actual_sha[:12]}"
            )
        obj = _read_json(fpath)
        if obj.get("paper_id") != paper_id:
            raise ReviewMetadataError(f"{filename} paper_id 不匹配：{obj.get('paper_id')!r}")
        if obj.get("md_sha256") and obj["md_sha256"] != expected_md_sha:
            raise ReviewMetadataError(f"{filename} md_sha256 与 manifest.json 不一致")
        loaded[key] = obj

    # 可选校验 pages.json（若 manifest 声明了 pages 哈希且本地存在对应文件）
    expected_pages_sha = checksums.get("pages")
    pages_path = md_path.with_suffix(".pages.json")
    if expected_pages_sha and not pages_path.is_file():
        raise ReviewMetadataError(f"缺少声明的页码文件 {pages_path.name}")
    if expected_pages_sha and pages_path.is_file():
        actual_pages_sha = sha256_file(pages_path)
        if actual_pages_sha != expected_pages_sha:
            raise ReviewMetadataError(
                f"{pages_path.name} 哈希与 manifest.json 不符"
            )

    # 校验裁决有效性（T2/T6：裁决失效或无来源确认时阻断该候选版本）
    if require_valid_decisions:
        review = loaded["review"]
        for sec in review.get("sections") or []:
            if sec.get("status") == "invalidated":
                raise ReviewMetadataError(
                    f"review.json 存在失效裁决：section={sec.get('section_id')}（需重新定位锚点并复核）"
                )
            if sec.get("status") == "confirmed" and (
                sec.get("actor") not in ("人工", "Agent") or not str(sec.get("reason") or "").strip()
            ):
                raise ReviewMetadataError(
                    f"review.json 存在无来源自动确认：section={sec.get('section_id')}"
                )
        for dec in review.get("decisions") or []:
            if dec.get("status") == "invalidated":
                raise ReviewMetadataError(
                    f"review.json 存在失效裁决：decision_id={dec.get('decision_id')}"
                )

    return loaded


def inspect_metadata_mode(paper_id: str, metadata_dir: Path | None) -> str:
    """区分旧版兼容模式（legacy_compat）与新版复核元数据模式（v2_metadata）。"""
    if metadata_dir is None:
        return "legacy_compat"
    manifest = Path(metadata_dir) / paper_id / "manifest.json"
    return "v2_metadata" if manifest.is_file() else "legacy_compat"
