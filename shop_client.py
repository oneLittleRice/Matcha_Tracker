"""Shared errors and credential configuration for the official-shop client."""
from config import Config


class ShopError(RuntimeError):
    """A recoverable shop access, login, or parsing error."""


def credentials_configured() -> bool:
    return bool(Config.MARUKYU_EMAIL and Config.MARUKYU_PASSWORD)
