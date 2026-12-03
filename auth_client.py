"""登入狀態檔案管理；不讀取、不保存帳號密碼。"""
from pathlib import Path
from config import Config


def storage_state_path() -> Path:
    return Path(Config.AUTH_STATE_PATH)


def has_saved_session() -> bool:
    path = storage_state_path()
    return path.is_file() and path.stat().st_size > 0


def session_status() -> dict:
    return {
        "saved_session_available": has_saved_session(),
        "storage_state_path": str(storage_state_path()),
        "note": "登入狀態含 Cookie/Token，請視同密碼保護。",
    }
