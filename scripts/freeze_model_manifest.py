"""生成/校验本地模型权重清单（只读，不修改任何权重文件）。

清单写到 ``models/MANIFEST.sha256``（JSON，含相对路径、字节数、mtime_ns/UTC、SHA-256）。
校验默认只比较文件集合、大小与 mtime（快速）；``--full`` 才以 1 MB 分块重算 SHA-256。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from _bootstrap import ROOT  # noqa: F401
except ImportError:  # 作为 scripts.freeze_model_manifest 包导入时没有 scripts/ 在 sys.path
    ROOT = Path(__file__).resolve().parents[1]

MODELS_DIR = ROOT / "models"
MANIFEST_NAME = "MANIFEST.sha256"
CHUNK_SIZE = 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def iter_weight_files(models_dir: Path) -> list[Path]:
    if not models_dir.is_dir():
        return []
    files = [
        path
        for path in models_dir.rglob("*")
        if path.is_file() and path.name != MANIFEST_NAME
    ]
    return sorted(files, key=lambda path: path.relative_to(models_dir).as_posix())


def compute_manifest(models_dir: Path = MODELS_DIR) -> dict:
    files: list[dict] = []
    total = 0
    for path in iter_weight_files(models_dir):
        stat = path.stat()
        total += stat.st_size
        files.append(
            {
                "path": path.relative_to(models_dir).as_posix(),
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "mtime_utc": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(),
                "sha256": sha256_file(path),
            }
        )
    return {
        "schema": 1,
        "models_dir": "models",
        "file_count": len(files),
        "total_bytes": total,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "revisions": {"embedding": None, "reranker": None},
        "files": files,
    }


def manifest_path(models_dir: Path = MODELS_DIR) -> Path:
    return models_dir / MANIFEST_NAME


def write_manifest(
    models_dir: Path = MODELS_DIR,
    *,
    revision_embedding: str | None = None,
    revision_reranker: str | None = None,
) -> dict:
    if not models_dir.is_dir():
        raise FileNotFoundError(f"模型目录不存在: {models_dir}")
    manifest = compute_manifest(models_dir)
    target = manifest_path(models_dir)
    previous: dict = {}
    if target.is_file():
        try:
            previous = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
    revisions = dict(manifest.get("revisions") or {})
    prior_revisions = previous.get("revisions") or {}
    revisions["embedding"] = (
        revision_embedding
        if revision_embedding is not None
        else prior_revisions.get("embedding")
    )
    revisions["reranker"] = (
        revision_reranker
        if revision_reranker is not None
        else prior_revisions.get("reranker")
    )
    manifest["revisions"] = revisions
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def verify_manifest(models_dir: Path = MODELS_DIR, *, full: bool = False) -> dict:
    """校验当前模型目录与清单是否一致。返回结构化结果，不抛出。"""

    target = manifest_path(models_dir)
    result: dict = {
        "models_dir": str(models_dir),
        "manifest_path": str(target),
        "manifest_present": target.is_file(),
        "manifest_sha256": None,
        "mode": "full" if full else "quick",
        "status": "MISSING",
        "ok": False,
        "expected_files": 0,
        "actual_files": 0,
        "revisions": None,
        "mismatches": [],
    }
    if not models_dir.is_dir():
        result["mismatches"].append({"path": ".", "reason": "models_dir_missing"})
        return result
    actual_files = iter_weight_files(models_dir)
    result["actual_files"] = len(actual_files)
    if not target.is_file():
        return result
    result["manifest_sha256"] = sha256_file(target)
    try:
        expected = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        result["status"] = "INVALID"
        result["mismatches"].append({"path": MANIFEST_NAME, "reason": f"invalid_json: {exc}"})
        return result

    result["revisions"] = expected.get("revisions")
    expected_files = {item["path"]: item for item in expected.get("files") or []}
    result["expected_files"] = len(expected_files)
    mismatches: list[dict] = []
    actual_paths = {path.relative_to(models_dir).as_posix(): path for path in actual_files}

    for rel, item in expected_files.items():
        path = actual_paths.get(rel)
        if path is None:
            mismatches.append({"path": rel, "reason": "missing"})
            continue
        stat = path.stat()
        if stat.st_size != item.get("size"):
            mismatches.append(
                {
                    "path": rel,
                    "reason": "size_mismatch",
                    "expected_size": item.get("size"),
                    "actual_size": stat.st_size,
                }
            )
            continue
        if not full and stat.st_mtime_ns != item.get("mtime_ns"):
            mismatches.append(
                {
                    "path": rel,
                    "reason": "mtime_mismatch",
                    "expected_mtime_ns": item.get("mtime_ns"),
                    "actual_mtime_ns": stat.st_mtime_ns,
                }
            )
            continue
        if full:
            digest = sha256_file(path)
            if digest != item.get("sha256"):
                mismatches.append(
                    {
                        "path": rel,
                        "reason": "sha256_mismatch",
                        "expected_sha256": item.get("sha256"),
                        "actual_sha256": digest,
                    }
                )
    for rel in sorted(set(actual_paths) - set(expected_files)):
        mismatches.append({"path": rel, "reason": "unexpected_file"})

    result["mismatches"] = mismatches
    result["ok"] = not mismatches
    result["status"] = "OK" if result["ok"] else "MISMATCH"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="校验当前目录与清单")
    parser.add_argument("--full", action="store_true", help="校验时重算全部 SHA-256")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--models-dir", default=str(MODELS_DIR))
    parser.add_argument("--revision-embedding", default=None, help="记录 embedding 权重下载 commit SHA")
    parser.add_argument("--revision-reranker", default=None, help="记录 reranker 权重下载 commit SHA")
    args = parser.parse_args()
    models_dir = Path(args.models_dir)
    if args.verify:
        report = verify_manifest(models_dir, full=args.full)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"manifest: {report['status']} mode={report['mode']} "
                f"files={report['expected_files']}/{report['actual_files']}"
            )
            if report.get("manifest_sha256"):
                print(f"manifest_sha256: {report['manifest_sha256']}")
            for item in report["mismatches"]:
                print(f"  - {item['path']}: {item['reason']}")
        return 0 if report["ok"] else 1

    manifest = write_manifest(
        models_dir,
        revision_embedding=args.revision_embedding,
        revision_reranker=args.revision_reranker,
    )
    target = manifest_path(models_dir)
    summary = {
        "manifest_path": str(target),
        "manifest_sha256": sha256_file(target),
        "file_count": manifest["file_count"],
        "total_bytes": manifest["total_bytes"],
        "revisions": manifest["revisions"],
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"wrote {target}")
        print(
            f"files={summary['file_count']} total_bytes={summary['total_bytes']} "
            f"sha256={summary['manifest_sha256']}"
        )
        print(f"revisions={summary['revisions']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
