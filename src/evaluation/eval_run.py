"""H5/H5.1 reliable offline evaluation run store: lock, fingerprint, resume, progress.

H5.1 guarantees:
- status()/read paths never rewrite JSONL or quarantine tails
- tail recovery only after exclusive lock and writer-dead confirmation
- periodic heartbeat independent of per-question inference
- global fingerprint mutex across run_id directories
- DONE pre-publish gate vs post-publish consistency check
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

METRIC_VERSION_KEY = "metric_version"

STAGES = ("starting", "running", "summarizing", "done", "failed", "interrupted")

PROCESS_ALIVE = "alive"
PROCESS_DEAD = "dead"
PROCESS_UNKNOWN = "unknown"



def readonly_retry_call(fn, *, attempts: int = 8, base_delay: float = 0.02, label: str = ""):
    """Retry transient OSError (e.g. WinError 32 sharing violation) for read-only paths.

    Never writes. Returns (value, None) on success or (None, last_OSError) after retries.
    """

    last: OSError | None = None
    for i in range(max(1, attempts)):
        try:
            return fn(), None
        except OSError as e:
            last = e
            time.sleep(base_delay * (2 ** i))
    return None, last

def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def stable_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def task_key(parts: dict[str, Any]) -> str:
    """Task equivalence key. run_id/timestamp/output path must NOT be included."""

    payload = {
        "question_id": parts.get("question_id"),
        "question_sha256": parts.get("question_sha256")
        or (sha256_text(parts["question"]) if parts.get("question") is not None else None),
        "scope": parts.get("scope"),
        "paper_id": parts.get("paper_id"),
        "mode": parts.get("mode"),
        "entity_strategy": parts.get("entity_strategy"),
        "citation_intent_strategy": parts.get("citation_intent_strategy"),
        "require_citation_intent": bool(parts.get("require_citation_intent")),
        "top_k": parts.get("top_k"),
        "vector_candidate_k": parts.get("vector_candidate_k"),
        "bm25_candidate_k": parts.get("bm25_candidate_k"),
        "graph_candidate_k": parts.get("graph_candidate_k"),
        "graph_hops": parts.get("graph_hops"),
        "rerank": parts.get("rerank"),
        "repeat_index": int(parts.get("repeat_index") or 0),
        "task_type": parts.get("task_type") or "natural",
    }
    # I1: graph_min_slots 仅在 >0 时进入 key，保持历史 A/B/C/D 兼容。
    gms = int(parts.get("graph_min_slots") or 0)
    if gms > 0:
        payload["graph_min_slots"] = gms
    return sha256_text(stable_json(payload))


def experiment_fingerprint(parts: dict[str, Any]) -> str:
    return sha256_text(stable_json(parts))


def atomic_write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}")
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    for attempt in range(8):
        try:
            with tmp.open("wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            return
        except OSError:
            time.sleep(0.05 * (2**attempt))
    raise OSError(f"atomic_write_json failed for {path}")


def append_jsonl(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    for attempt in range(8):
        try:
            with path.open("ab") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
            return
        except OSError:
            time.sleep(0.05 * (2**attempt))
    raise OSError(f"append_jsonl failed for {path}")


@dataclass
class JsonlSegment:
    path: Path
    records: list[dict[str, Any]] = field(default_factory=list)
    partial_tail: str | None = None
    parse_errors: list[dict[str, Any]] = field(default_factory=list)


def read_jsonl_tolerant(path: Path) -> JsonlSegment:
    """Read-only tolerant JSONL parse. Never modifies the file."""

    seg = JsonlSegment(path=path)
    if not path.exists():
        return seg
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    if not text:
        return seg
    lines = text.splitlines(keepends=True)
    incomplete = bool(text) and not text.endswith(("\n", "\r"))
    upto = len(lines) - 1 if incomplete and lines else len(lines)
    for i in range(upto):
        line = lines[i]
        s = line.strip()
        if not s:
            continue
        try:
            seg.records.append(json.loads(s))
        except Exception as e:  # noqa: BLE001
            seg.parse_errors.append({"line": i + 1, "error": str(e), "text": s[:200]})
    if incomplete and lines:
        seg.partial_tail = lines[-1]
    return seg


def quarantine_partial_tail(path: Path, partial: str) -> Path | None:
    """Rewrite file without partial tail AFTER backup. Caller must hold exclusive lock."""

    if not partial:
        return None
    stamp = int(time.time())
    backup = path.with_name(path.name + f".pre_recovery_backup_{stamp}")
    backup.write_bytes(path.read_bytes())
    q = path.with_name(path.name + f".partial_quarantine_{stamp}")
    q.write_text(partial, encoding="utf-8")
    data = path.read_bytes()
    last_nl = max(data.rfind(b"\n"), data.rfind(b"\r"))
    if last_nl >= 0:
        path.write_bytes(data[: last_nl + 1])
    else:
        # only a partial first line: keep empty committed content
        path.write_bytes(b"")
    return q


@dataclass
class ProcessIdentity:
    pid: int
    create_time: float | None
    run_id: str
    fingerprint: str


def _windows_process_create_time(pid: int) -> float | None:
    try:
        import ctypes
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            creation = wintypes.FILETIME()
            exit_t = wintypes.FILETIME()
            kernel = wintypes.FILETIME()
            user = wintypes.FILETIME()
            if not kernel32.GetProcessTimes(
                handle, ctypes.byref(creation), ctypes.byref(exit_t), ctypes.byref(kernel), ctypes.byref(user)
            ):
                return None
            high = creation.dwHighDateTime
            low = creation.dwLowDateTime
            ticks = (high << 32) + low
            return ticks / 10_000_000 - 11644473600
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return None


def process_state(pid: int, create_time: float | None = None, tol: float = 2.0) -> str:
    """Return alive|dead|unknown. Unknown must NOT be treated as stealable."""

    if pid <= 0:
        return PROCESS_DEAD
    if os.name == "nt":
        ct = _windows_process_create_time(pid)
        if ct is None:
            return PROCESS_UNKNOWN
        if create_time is not None and abs(ct - create_time) > tol:
            return PROCESS_DEAD
        return PROCESS_ALIVE
    try:
        os.kill(pid, 0)
        return PROCESS_ALIVE
    except ProcessLookupError:
        return PROCESS_DEAD
    except PermissionError:
        return PROCESS_UNKNOWN
    except OSError:
        return PROCESS_UNKNOWN


def process_alive(pid: int, create_time: float | None = None, tol: float = 2.0) -> bool:
    return process_state(pid, create_time, tol) == PROCESS_ALIVE


class HeartbeatService:
    """Background periodic heartbeat. Does not advance completed counts."""

    def __init__(self, store: "EvalRunStore", *, interval_seconds: float = 30.0):
        self.store = store
        self.interval_seconds = float(interval_seconds)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fields_lock = threading.Lock()
        self._fields: dict[str, Any] = {}
        self._terminal = False

    def update_fields(self, **fields: Any) -> None:
        with self._fields_lock:
            self._fields.update(fields)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._terminal = False
        self._thread = threading.Thread(target=self._loop, name="eval-heartbeat", daemon=True)
        self._thread.start()

    def stop(self, *, final_stage: str | None = None) -> None:
        self._terminal = True
        if final_stage is not None:
            self.update_fields(stage=final_stage)
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=max(2.0, self.interval_seconds + 1.0))
        # one final heartbeat only if not done/failed already handled by caller
        if final_stage and final_stage not in {"done"}:
            try:
                with self._fields_lock:
                    fields = dict(self._fields)
                self.store.heartbeat(**fields)
            except Exception:
                pass

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            if self._terminal:
                break
            # never overwrite a done progress stage
            try:
                progress = None
                if self.store.paths["progress"].exists():
                    progress = json.loads(self.store.paths["progress"].read_text(encoding="utf-8"))
                if progress and progress.get("stage") == "done":
                    break
                with self._fields_lock:
                    fields = dict(self._fields)
                fields.setdefault("heartbeat_kind", "periodic")
                self.store.heartbeat(**fields)
                # refresh progress heartbeat timestamp without rolling counts backward
                if progress is not None and progress.get("stage") not in {"done", "failed"}:
                    completed = int(progress.get("completed") or 0)
                    total = int(progress.get("total") or 0)
                    failed = int(progress.get("failed") or 0)
                    hb_progress = dict(progress)
                    hb_progress["last_heartbeat_at"] = _now_iso()
                    hb_progress["pid"] = os.getpid()
                    # preserve completed/total/failed/remaining; only annotate heartbeat
                    if "remaining" not in hb_progress:
                        hb_progress["remaining"] = max(0, total - completed - failed)
                    atomic_write_json(self.store.paths["progress"], hb_progress)
            except Exception:
                # heartbeat must not crash the worker
                continue


class EvalRunStore:
    """One run_id directory with single-writer lock and resume support."""

    def __init__(self, root: Path, run_id: str):
        self.root = Path(root)
        self.run_id = run_id
        self.dir = self.root / run_id
        self.paths = {
            "run_meta": self.dir / "run_meta.json",
            "tasks": self.dir / "tasks.jsonl",
            "results": self.dir / "results.jsonl",
            "errors": self.dir / "errors.jsonl",
            "progress": self.dir / "progress.json",
            "lock": self.dir / "run.lock",
            "stdout": self.dir / "stdout.log",
            "stderr": self.dir / "stderr.log",
            "summary": self.dir / "summary.json",
            "summary_csv": self.dir / "summary.csv",
            "done": self.dir / "DONE.json",
        }
        self._heartbeat: HeartbeatService | None = None
        self._global_lock_path: Path | None = None

    def global_lock_dir(self) -> Path:
        d = self.root / "_global_fingerprint_locks"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def ensure_dir(self, exist_ok: bool = False) -> None:
        if self.dir.exists() and not exist_ok:
            raise FileExistsError(f"run dir exists: {self.dir}")
        self.dir.mkdir(parents=True, exist_ok=True)

    def write_run_meta(self, meta: dict[str, Any]) -> None:
        atomic_write_json(self.paths["run_meta"], meta)

    def read_run_meta(self) -> dict[str, Any] | None:
        p = self.paths["run_meta"]
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def write_tasks(self, tasks: Iterable[dict[str, Any]]) -> None:
        p = self.paths["tasks"]
        if p.exists():
            raise FileExistsError(f"tasks already written: {p}")
        with p.open("wb") as f:
            for t in tasks:
                f.write((json.dumps(t, ensure_ascii=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())

    def load_tasks(self) -> list[dict[str, Any]]:
        seg = read_jsonl_tolerant(self.paths["tasks"])
        if seg.parse_errors:
            raise ValueError(f"tasks.jsonl corrupted: {seg.parse_errors[:3]}")
        return seg.records

    def _write_lock_file(self, path: Path, payload: dict[str, Any]) -> None:
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        fd = os.open(str(path), flags)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())


    def _exclusive_takeover_lock(
        self,
        lock_path: Path,
        payload: dict[str, Any],
        existing: dict[str, Any],
        *,
        require_same_run_id: bool,
    ) -> dict[str, Any]:
        """Take over a DEAD lock with single-winner claim file.

        Uses O_EXCL on a sibling .taking file so two competitors cannot both
        os.replace into the lock. Re-verifies death immediately before replace.
        UNKNOWN owners are never stolen.
        """

        taking = lock_path.with_name(lock_path.name + ".taking")
        if taking.exists():
            try:
                tdata = json.loads(taking.read_text(encoding="utf-8"))
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"corrupt lock taking claim; refuse steal: {e}") from e
            tstate = process_state(int(tdata.get("pid") or -1), tdata.get("create_time"))
            if tstate == PROCESS_ALIVE:
                raise RuntimeError(
                    f"another process pid={tdata.get('pid')} is taking over lock; refuse"
                )
            if tstate == PROCESS_UNKNOWN:
                raise RuntimeError("lock taking claim owner unknown; refuse steal")
            # previous taker is dead: clear stale claim
            taking.unlink(missing_ok=True)

        try:
            self._write_lock_file(taking, payload)
        except FileExistsError as e:
            raise RuntimeError("concurrent lock takeover in progress; refuse") from e

        try:
            current = json.loads(lock_path.read_text(encoding="utf-8"))
            state = process_state(int(current.get("pid") or -1), current.get("create_time"))
            if state == PROCESS_ALIVE:
                raise RuntimeError(
                    f"lock owner pid={current.get('pid')} still alive during takeover; refuse"
                )
            if state == PROCESS_UNKNOWN:
                raise RuntimeError(
                    f"lock owner pid={current.get('pid')} identity unknown; refuse steal"
                )
            if state != PROCESS_DEAD:
                raise RuntimeError(f"lock owner state={state}; refuse steal")
            if require_same_run_id and current.get("run_id") != self.run_id:
                raise RuntimeError("lock run_id mismatch; refuse bypass via new run_id on same dir")
            # Ensure we are still taking over the same dead owner we observed
            if int(current.get("pid") or -1) != int(existing.get("pid") or -1):
                raise RuntimeError("lock pid changed during takeover; refuse")
            if current.get("create_time") != existing.get("create_time"):
                raise RuntimeError("lock create_time changed during takeover; refuse")
            os.replace(str(taking), str(lock_path))
        except Exception:
            taking.unlink(missing_ok=True)
            raise

        # Confirm we own the lock after replace
        owned = json.loads(lock_path.read_text(encoding="utf-8"))
        if int(owned.get("pid") or -1) != int(payload.get("pid") or -1):
            raise RuntimeError("lock takeover lost race; refuse assuming ownership")
        payload = dict(payload)
        payload["took_over_from"] = existing
        return payload

    def acquire_global_fingerprint_lock(self, fingerprint: str) -> Path:
        """Cross run_id mutex keyed by experiment fingerprint. Before model load."""

        lock_path = self.global_lock_dir() / f"{fingerprint}.lock"
        pid = os.getpid()
        create_time = _windows_process_create_time(pid) if os.name == "nt" else time.time()
        payload = {
            "pid": pid,
            "create_time": create_time,
            "run_id": self.run_id,
            "fingerprint": fingerprint,
            "acquired_at": _now_iso(),
            "heartbeat_at": _now_iso(),
            "kind": "global_fingerprint",
        }
        try:
            self._write_lock_file(lock_path, payload)
            self._global_lock_path = lock_path
            return lock_path
        except FileExistsError:
            existing = json.loads(lock_path.read_text(encoding="utf-8"))
            state = process_state(int(existing.get("pid") or -1), existing.get("create_time"))
            if state == PROCESS_ALIVE:
                raise RuntimeError(
                    "global fingerprint lock held by alive pid="
                    f"{existing.get('pid')} run_id={existing.get('run_id')}; refuse duplicate start"
                )
            if state == PROCESS_UNKNOWN:
                raise RuntimeError(
                    "global fingerprint lock owner identity unknown; refuse steal"
                )
            # dead: exclusive single-winner takeover
            payload = self._exclusive_takeover_lock(
                lock_path, payload, existing, require_same_run_id=False
            )
            self._global_lock_path = lock_path
            return payload

    def release_global_fingerprint_lock(self) -> None:
        path = self._global_lock_path
        if path is None or not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        if int(data.get("pid") or -1) != os.getpid():
            return
        if data.get("run_id") != self.run_id:
            return
        path.unlink(missing_ok=True)
        self._global_lock_path = None

    def acquire_lock(self, fingerprint: str, *, steal_stale_heartbeat_only: bool = False) -> dict[str, Any]:
        """Atomic single-writer lock. Does NOT steal solely because heartbeat expired."""

        del steal_stale_heartbeat_only  # explicitly ignored: heartbeat expiry alone is not enough
        self.dir.mkdir(parents=True, exist_ok=True)
        lock_path = self.paths["lock"]
        pid = os.getpid()
        create_time = _windows_process_create_time(pid) if os.name == "nt" else time.time()
        payload = {
            "pid": pid,
            "create_time": create_time,
            "run_id": self.run_id,
            "fingerprint": fingerprint,
            "acquired_at": _now_iso(),
            "heartbeat_at": _now_iso(),
            "stage": "starting",
        }
        try:
            self._write_lock_file(lock_path, payload)
            return payload
        except FileExistsError:
            existing = json.loads(lock_path.read_text(encoding="utf-8"))
            state = process_state(int(existing.get("pid") or -1), existing.get("create_time"))
            if state == PROCESS_ALIVE:
                if existing.get("fingerprint") != fingerprint:
                    raise RuntimeError(
                        f"active writer pid={existing.get('pid')} with different fingerprint; refuse"
                    )
                raise RuntimeError(
                    f"active writer holds lock pid={existing.get('pid')} run_id={existing.get('run_id')}"
                )
            if state == PROCESS_UNKNOWN:
                raise RuntimeError(
                    f"lock owner pid={existing.get('pid')} identity unknown; refuse steal"
                )
            if existing.get("run_id") != self.run_id:
                raise RuntimeError("lock run_id mismatch; refuse bypass via new run_id on same dir")
            return self._exclusive_takeover_lock(
                lock_path, payload, existing, require_same_run_id=True
            )

    def heartbeat(self, **fields: Any) -> None:
        lock_path = self.paths["lock"]
        if not lock_path.exists():
            return
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        if int(data.get("pid") or -1) != os.getpid():
            raise RuntimeError("heartbeat refused: lock owned by another pid")
        # do not let heartbeat roll stage backward from done
        incoming_stage = fields.get("stage")
        current_stage = data.get("stage")
        if current_stage == "done":
            fields = {k: v for k, v in fields.items() if k != "stage"}
        elif incoming_stage == "done":
            pass
        data["heartbeat_at"] = _now_iso()
        data["heartbeat_unix"] = time.time()
        data.update(fields)
        atomic_write_json(lock_path, data)

    def start_heartbeat(self, *, interval_seconds: float = 30.0, **fields: Any) -> HeartbeatService:
        svc = HeartbeatService(self, interval_seconds=interval_seconds)
        svc.update_fields(**fields)
        svc.start()
        self._heartbeat = svc
        return svc

    def stop_heartbeat(self, *, final_stage: str | None = None) -> None:
        if self._heartbeat is not None:
            self._heartbeat.stop(final_stage=final_stage)
            self._heartbeat = None

    def release_lock(self) -> None:
        self.stop_heartbeat()
        lock_path = self.paths["lock"]
        if not lock_path.exists():
            self.release_global_fingerprint_lock()
            return
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        if int(data.get("pid") or -1) != os.getpid():
            return
        lock_path.unlink(missing_ok=True)
        self.release_global_fingerprint_lock()

    def read_lock(self) -> dict[str, Any] | None:
        if not self.paths["lock"].exists():
            return None
        return json.loads(self.paths["lock"].read_text(encoding="utf-8"))

    @staticmethod
    def _success_fingerprint(rec: dict[str, Any]) -> str:
        payload = {
            "final_result_ids": rec.get("final_result_ids"),
            "final_chunk_ids": rec.get("final_chunk_ids"),
            "final_graph_ranks": rec.get("final_graph_ranks"),
            "result_identity": rec.get("result_identity"),
            "metrics": rec.get("metrics"),
            "matched_entity_ids": rec.get("matched_entity_ids"),
        }
        return stable_json(payload)

    def _aggregate_successes(
        self, seg: JsonlSegment, *, note_partial: bool
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        conflicts: list[dict[str, Any]] = []
        if note_partial and seg.partial_tail:
            conflicts.append(
                {
                    "type": "pending_partial_tail",
                    "blocking": False,
                    "preview": seg.partial_tail[:200],
                }
            )
        if seg.parse_errors:
            conflicts.append({"type": "middle_corruption", "errors": seg.parse_errors})
        by_key: dict[str, dict[str, Any]] = {}
        identical_dupes = 0
        for rec in seg.records:
            k = rec.get("task_key")
            if not k:
                conflicts.append(
                    {
                        "type": "missing_task_key",
                        "record": {kk: rec.get(kk) for kk in ("question_id", "plan")},
                    }
                )
                continue
            if k in by_key:
                if self._success_fingerprint(by_key[k]) != self._success_fingerprint(rec):
                    conflicts.append({"type": "same_key_conflict", "task_key": k})
                else:
                    identical_dupes += 1
                    conflicts.append({"type": "identical_duplicate", "task_key": k, "blocking": False})
                continue
            by_key[k] = rec
        if identical_dupes:
            conflicts.append(
                {"type": "identical_duplicate_summary", "count": identical_dupes, "blocking": False}
            )
        return by_key, conflicts

    def load_successful_results_readonly(
        self,
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], str | None]:
        """Pure read. Incomplete tail => pending_partial_tail, file untouched."""

        seg = read_jsonl_tolerant(self.paths["results"])
        by_key, conflicts = self._aggregate_successes(seg, note_partial=True)
        return by_key, conflicts, seg.partial_tail

    def load_successful_results(
        self, *, allow_recovery: bool = False
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        """Default read-only. Recovery (quarantine) only when allow_recovery=True and lock held."""

        seg = read_jsonl_tolerant(self.paths["results"])
        if seg.partial_tail and allow_recovery:
            # require we own the lock
            lock = self.read_lock()
            if not lock or int(lock.get("pid") or -1) != os.getpid():
                raise RuntimeError("tail recovery refused: exclusive lock not held by this process")
            state = process_state(int(lock.get("pid") or -1), lock.get("create_time"))
            if state != PROCESS_ALIVE:
                raise RuntimeError("tail recovery refused: lock owner not confirmed alive self")
            quarantine_partial_tail(self.paths["results"], seg.partial_tail)
            seg = read_jsonl_tolerant(self.paths["results"])
            by_key, conflicts = self._aggregate_successes(seg, note_partial=False)
            conflicts.append({"type": "partial_tail_recovered", "blocking": False})
            return by_key, conflicts
        by_key, conflicts = self._aggregate_successes(seg, note_partial=True)
        return by_key, conflicts

    def recover_partial_tail_if_needed(self) -> dict[str, Any]:
        """Explicit recovery entry: lock must already be held by this process."""

        seg = read_jsonl_tolerant(self.paths["results"])
        if not seg.partial_tail:
            return {"recovered": False}
        lock = self.read_lock()
        if not lock or int(lock.get("pid") or -1) != os.getpid():
            raise RuntimeError("recover_partial_tail_if_needed requires exclusive lock")
        q = quarantine_partial_tail(self.paths["results"], seg.partial_tail)
        return {"recovered": True, "quarantine": str(q) if q else None}

    def blocking_conflicts(self, conflicts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        non_blocking = {
            "identical_duplicate",
            "identical_duplicate_summary",
            "partial_tail_quarantined",
            "partial_tail_recovered",
            "pending_partial_tail",
        }
        return [c for c in conflicts if c.get("type") not in non_blocking and c.get("blocking", True)]

    def load_error_records(self) -> list[dict[str, Any]]:
        if not self.paths["errors"].exists():
            return []
        seg = read_jsonl_tolerant(self.paths["errors"])
        return [r for r in seg.records if isinstance(r, dict)]

    def unresolved_errors(self, success: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for err in self.load_error_records():
            k = err.get("task_key")
            if not k or k not in success:
                out.append(err)
        return out

    def pending_tasks(
        self, planned: list[dict[str, Any]], success: dict[str, dict[str, Any]]
    ) -> list[dict[str, Any]]:
        return [t for t in planned if t["task_key"] not in success]

    def build_progress(
        self,
        *,
        planned_n: int,
        success_n: int,
        failed_n: int,
        skipped_n: int = 0,
        stage: str = "running",
        **extra: Any,
    ) -> dict[str, Any]:
        if stage not in STAGES:
            raise ValueError(f"invalid stage: {stage}")
        return {
            "stage": stage,
            "pid": os.getpid(),
            "completed": success_n,
            "total": planned_n,
            "failed": failed_n,
            "skipped": skipped_n,
            "remaining": max(0, planned_n - success_n),
            "unique_success": success_n,
            "last_heartbeat_at": _now_iso(),
            **extra,
        }

    def write_success(self, record: dict[str, Any], progress: dict[str, Any]) -> str:
        """Append success only if task_key is new. Returns written|skipped_identical|conflict."""

        k = record.get("task_key")
        if not k:
            raise ValueError("success record missing task_key")
        # recovery allowed here because writer holds lock
        existing, _conflicts = self.load_successful_results(allow_recovery=True)
        if k in existing:
            if self._success_fingerprint(existing[k]) == self._success_fingerprint(record):
                atomic_write_json(self.paths["progress"], progress)
                return "skipped_identical"
            atomic_write_json(self.paths["progress"], progress)
            return "conflict"
        append_jsonl(self.paths["results"], record)
        atomic_write_json(self.paths["progress"], progress)
        return "written"

    def write_error(self, record: dict[str, Any], progress: dict[str, Any]) -> None:
        append_jsonl(self.paths["errors"], record)
        atomic_write_json(self.paths["progress"], progress)

    def write_summary(self, summary: dict[str, Any]) -> None:
        atomic_write_json(self.paths["summary"], summary)

    def acceptance_gate(
        self,
        planned: list[dict[str, Any]],
        *,
        require_no_unresolved_errors: bool = True,
        allow_recovery: bool = False,
    ) -> dict[str, Any]:
        success, conflicts = self.load_successful_results(allow_recovery=allow_recovery)
        blocking = self.blocking_conflicts(conflicts)
        identical = [
            c
            for c in conflicts
            if c.get("type") in {"identical_duplicate", "identical_duplicate_summary"}
        ]
        unresolved = self.unresolved_errors(success) if require_no_unresolved_errors else []
        planned_keys = [t["task_key"] for t in planned]
        if len(planned_keys) != len(set(planned_keys)):
            return {
                "ok": False,
                "n_planned": len(planned),
                "n_unique_success": len(success),
                "missing_task_keys": [],
                "extra_task_keys": [],
                "blocking_conflicts": [{"type": "duplicate_planned_task_keys"}],
                "identical_duplicates": identical,
                "unresolved_errors": unresolved,
                "progress_ok": False,
                "progress_issues": ["duplicate planned task keys"],
                "progress": None,
            }
        missing = [k for k in planned_keys if k not in success]
        extra = [k for k in success if k not in set(planned_keys)]
        progress = None
        if self.paths["progress"].exists():
            progress = json.loads(self.paths["progress"].read_text(encoding="utf-8"))
        progress_ok = True
        progress_issues: list[str] = []
        if progress is not None:
            if int(progress["completed"] if progress.get("completed") is not None else -1) != len(success):
                progress_ok = False
                progress_issues.append(
                    f"progress.completed={progress.get('completed')} != unique_success={len(success)}"
                )
            if int(progress["total"] if progress.get("total") is not None else -1) != len(planned):
                progress_ok = False
                progress_issues.append(
                    f"progress.total={progress.get('total')} != planned={len(planned)}"
                )
            if int(progress.get("remaining") or -1) != 0 and not missing:
                # remaining may be stale before publish; only hard-fail if we claim complete
                pass
        else:
            progress_ok = False
            progress_issues.append("progress.json missing")
        ok = (
            (not missing)
            and (not extra)
            and (not blocking)
            and (not unresolved)
            and progress_ok
            and (len(success) == len(planned))
        )
        return {
            "ok": ok,
            "n_planned": len(planned),
            "n_unique_success": len(success),
            "missing_task_keys": missing,
            "extra_task_keys": extra,
            "blocking_conflicts": blocking,
            "identical_duplicates": identical,
            "unresolved_errors": unresolved,
            "progress_ok": progress_ok,
            "progress_issues": progress_issues,
            "progress": progress,
        }

    def publish_done(
        self, done: dict[str, Any], *, planned: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Publish DONE only after acceptance gate passes."""

        if planned is None:
            planned = self.load_tasks()
        # recover partial tail under lock before gate
        self.recover_partial_tail_if_needed()
        gate = self.acceptance_gate(planned, allow_recovery=False)
        if not gate["ok"]:
            raise RuntimeError(
                f"DONE refused by acceptance gate: {stable_json({k: gate[k] for k in gate if k != 'progress'})}"
            )
        payload = dict(done)
        # sync progress to finished unique counts before DONE
        atomic_write_json(
            self.paths["progress"],
            self.build_progress(
                planned_n=gate["n_planned"],
                success_n=gate["n_unique_success"],
                failed_n=0,
                stage="done",
                last_success_at=_now_iso(),
            ),
        )
        # hash after progress sync / summaries
        payload["acceptance"] = {
            "n_planned": gate["n_planned"],
            "n_unique_success": gate["n_unique_success"],
            "identical_duplicate_rows": sum(
                1 for c in gate["identical_duplicates"] if c.get("type") == "identical_duplicate"
            ),
            "progress_ok": True,
        }
        if self.paths["tasks"].exists():
            payload["tasks_sha256"] = sha256_file(self.paths["tasks"])
        if self.paths["results"].exists():
            payload["results_sha256"] = sha256_file(self.paths["results"])
        if self.paths["summary"].exists():
            payload["summary_sha256"] = sha256_file(self.paths["summary"])
        atomic_write_json(self.paths["done"], payload)
        # stop heartbeat without overwriting done
        self.stop_heartbeat(final_stage="done")
        try:
            self.heartbeat(stage="done")
        except Exception:
            pass
        return gate

    def validate_done_consistency(
        self, planned: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Post-publish read-only consistency check."""

        if planned is None:
            if not self.paths["tasks"].exists():
                return {"ok": False, "issues": ["tasks.jsonl missing"]}
            planned = self.load_tasks()
        issues: list[str] = []
        if not self.paths["done"].exists():
            return {"ok": False, "issues": ["DONE.json missing"], "stage": None}
        done = json.loads(self.paths["done"].read_text(encoding="utf-8"))
        success, conflicts, partial = self.load_successful_results_readonly()
        blocking = self.blocking_conflicts(conflicts)
        progress = None
        if self.paths["progress"].exists():
            progress = json.loads(self.paths["progress"].read_text(encoding="utf-8"))
        planned_keys = [t["task_key"] for t in planned]
        if len(planned_keys) != len(set(planned_keys)):
            issues.append("duplicate planned task keys")
        if set(planned_keys) != set(success.keys()):
            issues.append("planned key set != valid success key set")
        if blocking:
            issues.append(f"blocking conflicts: {blocking}")
        unresolved = self.unresolved_errors(success)
        if unresolved:
            issues.append(f"unresolved errors: {len(unresolved)}")
        if partial:
            issues.append("pending_partial_tail present")
        if progress is None:
            issues.append("progress missing")
        else:
            if progress.get("stage") != "done":
                issues.append(f"progress.stage={progress.get('stage')} != done")
            if int(progress["completed"] if progress.get("completed") is not None else -1) != len(success):
                issues.append("progress.completed != unique success")
            if int(progress["total"] if progress.get("total") is not None else -1) != len(planned):
                issues.append("progress.total != planned")
            if int(progress["remaining"] if progress.get("remaining") is not None else -1) != 0:
                issues.append("progress.remaining != 0")
        if self.paths["results"].exists() and done.get("results_sha256"):
            if sha256_file(self.paths["results"]) != done.get("results_sha256"):
                issues.append("DONE.results_sha256 mismatch")
        if self.paths["summary"].exists() and done.get("summary_sha256"):
            if sha256_file(self.paths["summary"]) != done.get("summary_sha256"):
                issues.append("DONE.summary_sha256 mismatch")
        if self.paths["tasks"].exists() and done.get("tasks_sha256"):
            if sha256_file(self.paths["tasks"]) != done.get("tasks_sha256"):
                issues.append("DONE.tasks_sha256 mismatch")
        return {
            "ok": not issues,
            "issues": issues,
            "n_planned": len(planned),
            "n_unique_success": len(success),
            "progress": progress,
            "has_partial_tail": bool(partial),
            "done_keys": sorted(done.keys()),
        }

    def status(self) -> dict[str, Any]:
        """Strictly read-only. Never quarantines, never creates dirs, never loads models."""

        read_errors: list[str] = []
        meta = None
        if self.paths["run_meta"].exists():
            meta, err = readonly_retry_call(self.read_run_meta, label="run_meta")
            if err is not None:
                read_errors.append(f"run_meta:{err}")
        lock = None
        if self.paths["lock"].exists():
            lock, err = readonly_retry_call(self.read_lock, label="lock")
            if err is not None:
                read_errors.append(f"lock:{err}")
        progress = None
        if self.paths["progress"].exists():
            def _read_progress():
                return json.loads(self.paths["progress"].read_text(encoding="utf-8"))

            progress, err = readonly_retry_call(_read_progress, label="progress")
            if err is not None:
                read_errors.append(f"progress:{err}")
        success: dict[str, dict[str, Any]] = {}
        conflicts: list[dict[str, Any]] = []
        partial = None
        if self.paths["results"].exists():
            packed, err = readonly_retry_call(
                self.load_successful_results_readonly, label="results"
            )
            if err is not None:
                read_errors.append(f"results:{err}")
            elif packed is not None:
                success, conflicts, partial = packed
        committed_rows = 0
        if self.paths["results"].exists():
            seg_packed, seg_err = readonly_retry_call(
                lambda: read_jsonl_tolerant(self.paths["results"]), label="results_count"
            )
            if seg_err is not None:
                read_errors.append(f"results_count:{seg_err}")
            elif seg_packed is not None:
                committed_rows = len(seg_packed.records)
        alive = False
        owner_state = None
        if lock:
            owner_state = process_state(int(lock.get("pid") or -1), lock.get("create_time"))
            alive = owner_state == PROCESS_ALIVE
        consistency = None
        if self.paths["done"].exists() and self.paths["tasks"].exists():
            try:
                consistency = self.validate_done_consistency()
            except Exception as e:  # noqa: BLE001
                consistency = {"ok": False, "issues": [str(e)]}
        return {
            "run_id": self.run_id,
            "dir": str(self.dir),
            "has_meta": meta is not None,
            "has_done": self.paths["done"].exists(),
            "lock": lock,
            "lock_alive": alive,
            "lock_owner_state": owner_state,
            "progress": progress,
            "n_success": len(success),
            "n_committed_result_rows": committed_rows,
            "pending_partial_tail": bool(partial),
            "pending_partial_tail_preview": (partial[:120] if partial else None),
            "conflicts": conflicts,
            "fingerprint": (meta or {}).get("experiment_fingerprint"),
            "done_consistency": consistency,
            "readonly": True,
            "read_errors": read_errors,
        }

    def acceptance_readonly(self, planned: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Read-only acceptance / historical review. Never rewrites."""

        if planned is None and self.paths["tasks"].exists():
            planned = self.load_tasks()
        if planned is None:
            return {"ok": False, "issues": ["no planned tasks available"]}
        success, conflicts, partial = (
            self.load_successful_results_readonly()
            if self.paths["results"].exists()
            else ({}, [], None)
        )
        gate = {
            "n_planned": len(planned),
            "n_unique_success": len(success),
            "n_result_rows": None,
            "pending_partial_tail": bool(partial),
            "blocking_conflicts": self.blocking_conflicts(conflicts),
            "all_conflicts": conflicts,
        }
        if self.paths["results"].exists():
            gate["n_result_rows"] = len(read_jsonl_tolerant(self.paths["results"]).records)
        if self.paths["done"].exists():
            gate["done_consistency"] = self.validate_done_consistency(planned)
            gate["ok"] = bool(gate["done_consistency"].get("ok"))
        else:
            # pre-publish style checks without recovery
            missing = [t["task_key"] for t in planned if t["task_key"] not in success]
            progress = None
            if self.paths["progress"].exists():
                progress = json.loads(self.paths["progress"].read_text(encoding="utf-8"))
            gate["missing_task_keys"] = missing
            gate["progress"] = progress
            gate["ok"] = (
                not missing
                and not gate["blocking_conflicts"]
                and progress is not None
                and int(progress.get("completed") or -1) == len(success)
                and progress.get("stage") == "done"
            )
        return gate


def rolling_percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    idx = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return xs[idx]


def estimate_eta_seconds(
    recent_by_class: dict[str, list[float]], remaining_by_class: dict[str, int]
) -> float | None:
    total = 0.0
    known = False
    for cls, n in remaining_by_class.items():
        samples = recent_by_class.get(cls) or []
        if len(samples) < 2:
            return None
        total += (sum(samples) / len(samples)) * n
        known = True
    return total if known else None
