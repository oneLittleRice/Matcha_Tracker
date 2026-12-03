import logging
import threading
import time

logger = logging.getLogger(__name__)
_stop_event = threading.Event()
_thread = None

def _loop(callback, interval):
    logger.info("排程監控啟動，間隔 %s 秒", interval)
    while not _stop_event.is_set():
        try:
            callback()
        except Exception:
            logger.exception("排程檢查發生錯誤")
        _stop_event.wait(interval)

def start_scheduler(callback, interval):
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop_event.clear()
    _thread = threading.Thread(target=_loop, args=(callback, interval), daemon=True, name="matcha-killer-scheduler")
    _thread.start()

def stop_scheduler():
    _stop_event.set()
