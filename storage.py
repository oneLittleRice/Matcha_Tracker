"""把最近一次成功的檢查結果存成 JSON，服務重啟後可立刻顯示舊資料。

Render 免費方案的磁碟是暫時性的：重新部署會清空，但一般重啟 / 休眠喚醒
在同一個執行個體上通常還在。讀寫失敗時一律忽略，不影響主流程。
"""
import json
import logging
import os
import tempfile

from config import Config

logger = logging.getLogger(__name__)
SNAPSHOT = Config.DATA_DIR / "snapshot.json"


def save_snapshot(products, last_checked, source):
    try:
        Config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=Config.DATA_DIR, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(
                {"products": products, "last_checked": last_checked, "source": source},
                fh, ensure_ascii=False,
            )
        os.replace(tmp, SNAPSHOT)
    except Exception:
        logger.warning("無法儲存快照", exc_info=True)


def load_snapshot():
    try:
        with open(SNAPSHOT, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data.get("products"), list):
            return data
    except FileNotFoundError:
        pass
    except Exception:
        logger.warning("無法讀取快照", exc_info=True)
    return None
