"""Encrypt stored keys (AI provider, Telegram bot) with a key derived from API_AUTH_TOKEN."""
import base64

from cryptography.fernet import Fernet, InvalidToken

from app.security.session import derive_key


def _box(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(derive_key(secret, "stored-keys")))


def encrypt(value: str, secret: str) -> str:
    return _box(secret).encrypt(value.encode()).decode()


def decrypt(token: str, secret: str) -> str | None:
    """None if API_AUTH_TOKEN changed since the value was saved: it must be entered again."""
    try:
        return _box(secret).decrypt(token.encode()).decode()
    except InvalidToken:
        return None
