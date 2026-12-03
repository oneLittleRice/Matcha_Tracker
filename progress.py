"""讓爬蟲回報目前進度，/health 與儀表板可直接看到卡在哪一步。"""
import threading
import time

_lock = threading.Lock()
_state = {"step": "idle", "since": None}


def set_step(step):
    with _lock:
        _state["step"] = step
        _state["since"] = time.time()


def get_step():
    with _lock:
        since = _state["since"]
        return {
            "step": _state["step"],
            "seconds_in_step": round(time.time() - since, 1) if since else None,
        }
