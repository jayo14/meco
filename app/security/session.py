"""
Sign in with a Solana wallet: one-time challenges, signature checks and signed session cookies.

Sessions are keyed from API_AUTH_TOKEN, so changing that token signs everyone out.
"""
import base64
import hashlib
import hmac
import secrets
import time

from solders.pubkey import Pubkey
from solders.signature import Signature

SESSION_SECONDS = 12 * 3600
CHALLENGE_SECONDS = 300
_MAX_CHALLENGES = 1000


def derive_key(secret: str, purpose: str) -> bytes:
    return hmac.new(secret.encode(), purpose.encode(), hashlib.sha256).digest()


def is_wallet_address(value: str) -> bool:
    try:
        Pubkey.from_string(value)
    except ValueError:
        return False
    return True


def verify_signature(wallet: str, message: str, signature_b64: str) -> bool:
    try:
        signature = Signature.from_bytes(base64.b64decode(signature_b64, validate=True))
        return signature.verify(Pubkey.from_string(wallet), message.encode())
    except ValueError:
        return False


class Challenges:
    """Messages waiting to be signed. Each can be used once and expires quickly."""

    def __init__(self) -> None:
        self._pending: dict[str, tuple[str, float]] = {}  # key -> (message, expiry)

    def issue(self, key: str, text: str) -> str:
        if len(self._pending) >= _MAX_CHALLENGES:
            self._pending.pop(next(iter(self._pending)))
        message = f"{text}\nNonce: {secrets.token_hex(16)}"
        self._pending[key] = (message, time.monotonic() + CHALLENGE_SECONDS)
        return message

    def redeem(self, key: str) -> str | None:
        message, expiry = self._pending.pop(key, ("", 0.0))
        return message if message and time.monotonic() < expiry else None


class Failures:
    """Slows down guessing: after too many failures in a minute, everyone waits."""

    def __init__(self, limit: int = 10, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._times: list[float] = []

    def blocked(self) -> bool:
        since = time.monotonic() - self.window
        self._times = [t for t in self._times if t > since]
        return len(self._times) >= self.limit

    def record(self) -> None:
        self._times.append(time.monotonic())


def _sign(payload: str, secret: str) -> str:
    return hmac.new(derive_key(secret, "session"), payload.encode(), hashlib.sha256).hexdigest()


def create_session(wallet: str, secret: str, now: float | None = None) -> str:
    payload = f"{wallet}.{int(now or time.time()) + SESSION_SECONDS}"
    return f"{payload}.{_sign(payload, secret)}"


def session_wallet(cookie: str, secret: str, now: float | None = None) -> str | None:
    payload, _, mac = cookie.rpartition(".")
    wallet, _, expiry = payload.partition(".")
    if not hmac.compare_digest(mac.encode(), _sign(payload, secret).encode()):
        return None
    if not expiry.isdigit() or int(expiry) < (now or time.time()):
        return None
    return wallet
