"""No network. Fixtures intercept the last step before an HTTP send."""
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_j_answer_batch as batch
from src.generation.llm_client import request


@pytest.fixture
def setup(tmp_path, monkeypatch):
    source = tmp_path / "tasks.json"
    source.write_text(json.dumps([dict(task_id=str(i), question="Q", strategy="A",
                                       paper_id="P001") for i in range(3)]))
    tasks = batch.load_j_tasks(source)
    row = dict(retrieval_s=.12, matched=[dict(child=dict(
        result_id="vector:P001:c1", paper_id="P001", content="Fact",
        source_type="vector", score=1))])
    inputs = dict(schema="retrieval_only_v1", rows={batch.key(tasks[0]): row})
    cfg = SimpleNamespace(model_name="fixture", temperature=0, max_tokens=8000,
                          api_key="private-test-secret", base_url="https://invalid.test", timeout_seconds=1)
    path = tmp_path / "out.json"
    sent, responses = [], []

    def send(req, timeout):
        state = json.loads(path.read_text(encoding="utf8"))
        assert state["requests"][-1]["state"] == "reserved"
        sent.append(json.loads(req.data))
        code = responses.pop(0) if responses else 200
        if isinstance(code, Exception):
            raise code
        if isinstance(code, int) and code != 200:
            raise HTTPError("", code, "private-test-secret", {}, io.BytesIO(b"{}"))
        choice = dict(message=dict(content="" if code == "length" else json.dumps(
            dict(answer="Fact", evidence_ids=["vector:P001:c1"]))), finish_reason=code)
        return io.BytesIO(json.dumps(dict(choices=[choice], usage={"prompt_tokens": 2})).encode())

    monkeypatch.setattr(request, "build_opener", lambda *_: SimpleNamespace(open=send))
    return SimpleNamespace(tasks=tasks, cfg=cfg, path=path, row=row, sent=sent, responses=responses,
                           run=lambda dry=False, limit=3: batch.run(tasks, inputs, path, cfg,
                                                                    dry=dry, limit=limit))


def test_dry_never_replayed(setup):
    assert not setup.run(dry=True)["requests"]
    with pytest.raises(ValueError):
        setup.run()
    assert not setup.sent


@pytest.mark.parametrize("change", ["model", "tokens", "evidence", "question", "template", "temperature"])
def test_input_drift(setup, change):
    assert setup.run()["results"]["0"]["usage"]["prompt_tokens"] == 2
    if change == "model":
        setup.cfg.model_name = "other"
    elif change == "tokens":
        setup.cfg.max_tokens = 200
    elif change == "temperature":
        setup.cfg.temperature = .1
    elif change == "question":
        setup.tasks.pop()
    elif change == "template":
        setup.tasks[0]["prompt_version"] = "vNext"
    else:
        setup.row["matched"][0]["child"]["content"] = "changed"
    with pytest.raises(ValueError):
        setup.run()
    assert len(setup.sent) == 3


def test_truncated_budget_and_resume(setup):
    setup.responses.extend(["length", TimeoutError()])
    setup.run(limit=2)
    data = setup.run(limit=2)
    assert [x["max_tokens"] for x in setup.sent] == [8000, 8000]
    assert [r["state"] for r in data["requests"]] == ["truncated", "timeout"]
    with pytest.raises(ValueError):
        setup.run(limit=3)


def test_failures_go_last_on_resume(setup):
    setup.responses.extend([500, 200, 200])
    setup.run(limit=4)
    setup.run(limit=4)
    data = setup.run(limit=4)
    assert [r["task_id"] for r in data["requests"]] == ["0", "1", "2", "0"]
    assert all(x["status"] == "answered" for x in data["results"].values())


@pytest.mark.parametrize("codes", [[401], [402], [404], [429, 429]])
def test_halt_and_redaction(setup, codes):
    setup.responses.extend(codes)
    assert setup.run()["halt"]
    setup.run()
    assert len(setup.sent) == len(codes)
    assert setup.cfg.api_key not in setup.path.read_text(encoding="utf8")


def test_no_replay_after_disk_failure(setup, monkeypatch):
    original = batch._atomic_write

    def fail(path, data):
        if data["results"]:
            raise OSError("disk")
        original(path, data)

    monkeypatch.setattr(batch, "_atomic_write", fail)
    with pytest.raises(OSError):
        setup.run()
    monkeypatch.setattr(batch, "_atomic_write", original)
    data = setup.run()
    assert data["results"]["0"]["failure_reason"] == "uncertain_delivery"
    assert [r["task_id"] for r in data["requests"]] == ["0", "1", "2"]
    assert len(setup.sent) == 3


def test_no_send_if_reservation_fails(setup, monkeypatch):
    original = batch._atomic_write

    def fail(path, data):
        if data["requests"]:
            raise OSError("disk")
        original(path, data)

    monkeypatch.setattr(batch, "_atomic_write", fail)
    with pytest.raises(RuntimeError):
        setup.run()
    assert not setup.sent


def test_over_ceiling(setup):
    with pytest.raises(ValueError):
        setup.run(limit=31)
    setup.cfg.max_tokens = 12000
    with pytest.raises(ValueError):
        setup.run()
    assert not setup.sent
