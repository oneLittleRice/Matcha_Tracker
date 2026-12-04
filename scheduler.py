import logging
import threading
import time

logger = logging.getLogger("matcha_killer.scheduler")


def start_scheduler(task_fn, interval_seconds: int):
    def _loop():
        logger.info("背景排程器已啟動，間隔 %s 秒", interval_seconds)
        time.sleep(10)
        while True:
            try:
                task_fn()
            except Exception as exc:
                logger.error("排程檢查發生未預期錯誤: %s", exc)
            time.sleep(max(60, interval_seconds))

    t = threading.Thread(target=_loop, daemon=True, name="stock-scheduler")
    t.start()
