"""Background experiment jobs with progress and cancellation (one process, in-memory registry)."""

from __future__ import annotations

import threading
import time
import traceback
import uuid


class Cancelled(Exception):
    pass


_lock = threading.Lock()
_jobs: dict[str, dict] = {}
MAX_KEEP = 50


def start(kind: str, name: str, fn) -> str:
    """fn(progress, check) -> result; runs in a daemon thread."""
    jid = uuid.uuid4().hex[:12]
    cancel = threading.Event()
    job = {"id": jid, "kind": kind, "name": name, "status": "running", "message": "準備中", "done": 0, "total": 0,
           "started": time.time(), "finished": None, "error": None, "experiment_id": None, "_cancel": cancel}

    def progress(msg: str, done: int | None = None, total: int | None = None):
        job["message"] = msg
        if done is not None:
            job["done"] = done
        if total is not None:
            job["total"] = total

    def check():
        if cancel.is_set():
            raise Cancelled()

    def run():
        try:
            job["experiment_id"] = fn(progress, check)
            job["status"] = "done"
            job["message"] = "完成"
        except Cancelled:
            job["status"] = "cancelled"
            job["message"] = "已取消"
        except ValueError as e:  # user-facing problems (bad parameters, not enough data)
            job["status"] = "error"
            job["error"] = str(e)
        except Exception as e:  # pragma: no cover - surfaced to the UI
            job["status"] = "error"
            job["error"] = f"執行失敗：{e}"
            traceback.print_exc()
        finally:
            job["finished"] = time.time()

    with _lock:
        _jobs[jid] = job
        if len(_jobs) > MAX_KEEP:
            for k in sorted(_jobs, key=lambda k: _jobs[k]["started"])[: len(_jobs) - MAX_KEEP]:
                if _jobs[k]["status"] != "running":
                    _jobs.pop(k)
    threading.Thread(target=run, daemon=True).start()
    return jid


def get(jid: str) -> dict | None:
    j = _jobs.get(jid)
    return None if j is None else {k: v for k, v in j.items() if not k.startswith("_")}


def cancel(jid: str) -> bool:
    j = _jobs.get(jid)
    if j is None or j["status"] != "running":
        return False
    j["_cancel"].set()
    return True


def wait(jid: str, timeout: float = 60) -> dict | None:
    """Test helper: block until a job leaves 'running'."""
    t = time.time()
    while time.time() - t < timeout:
        j = get(jid)
        if j and j["status"] != "running":
            return j
        time.sleep(0.05)
    return get(jid)
