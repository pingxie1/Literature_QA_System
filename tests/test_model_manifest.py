"""A1：模型权重清单生成与校验（只读，不修改权重）。"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_module():
    path = ROOT / "scripts" / "freeze_model_manifest.py"
    spec = importlib.util.spec_from_file_location("freeze_model_manifest_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_write_and_verify_manifest_quick_and_full(tmp_path):
    freeze = _load_module()
    models = tmp_path / "models"
    (models / "embedding" / "bge-m3").mkdir(parents=True)
    weight = models / "embedding" / "bge-m3" / "model.bin"
    weight.write_bytes(b"a" * 2048)
    (models / "embedding" / ".gitkeep").write_bytes(b"")

    manifest = freeze.write_manifest(
        models, revision_embedding="deadbeef", revision_reranker="cafebabe"
    )
    assert manifest["file_count"] == 2
    assert manifest["revisions"] == {"embedding": "deadbeef", "reranker": "cafebabe"}
    assert (models / "MANIFEST.sha256").is_file()

    quick = freeze.verify_manifest(models)
    assert quick["ok"] is True
    assert quick["status"] == "OK"
    assert quick["mode"] == "quick"
    assert quick["revisions"] == {"embedding": "deadbeef", "reranker": "cafebabe"}

    full = freeze.verify_manifest(models, full=True)
    assert full["ok"] is True

    # 内容等长篡改并把 mtime 恢复：快速校验放行，全量哈希必须发现。
    stat = weight.stat()
    weight.write_bytes(b"b" * 2048)
    os.utime(weight, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert freeze.verify_manifest(models, full=False)["ok"] is True
    tampered = freeze.verify_manifest(models, full=True)
    assert tampered["ok"] is False
    assert tampered["mismatches"][0]["reason"] == "sha256_mismatch"

    # 写入新清单后重新校验通过；再删文件应报告 missing。
    freeze.write_manifest(models)
    assert freeze.verify_manifest(models, full=True)["ok"] is True
    weight.unlink()
    missing = freeze.verify_manifest(models)
    assert missing["ok"] is False
    reasons = {item["reason"] for item in missing["mismatches"]}
    assert "missing" in reasons


def test_verify_missing_manifest_is_not_ok(tmp_path):
    freeze = _load_module()
    models = tmp_path / "models"
    models.mkdir()
    (models / "w.bin").write_bytes(b"x")
    result = freeze.verify_manifest(models)
    assert result["ok"] is False
    assert result["status"] == "MISSING"
