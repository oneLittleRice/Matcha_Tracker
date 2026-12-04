import threading

_lock = threading.Lock()
_current_step = "idle"


def set_step(step: str):
    global _current_step
    with _lock:
        _current_step = str(step)


def get_step() -> str:
    with _lock:
        return _current_step
