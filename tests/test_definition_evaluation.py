"""断点必须是同一次评测的完整前缀。"""
import pytest

from src.paths import PROJECT_ROOT


def test_resume_requires_matching_prefix_and_configuration(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(PROJECT_ROOT / "scripts"))
    from evaluate_definition_channel import resume_checkpoint, save_report

    path = tmp_path / "report.json"
    items = [{"id": "one"}, {"id": "two"}]
    signature = {"top_k": 5, "manifest": "sample"}
    report = dict(split="heldout", signature=signature, rows=items[:1])
    save_report(path, report)
    assert resume_checkpoint(path, signature, items) == report
    with pytest.raises(ValueError):
        resume_checkpoint(path, {"top_k": 3}, items)
    with pytest.raises(ValueError):
        resume_checkpoint(path, signature, items[::-1])
    for changes in (dict(rows=items), dict(summary={}), dict(split="dev")):
        save_report(path, {**report, **changes})
        with pytest.raises(ValueError):
            resume_checkpoint(path, signature, items)
