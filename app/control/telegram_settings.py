"""The group bot's saved link: its token (encrypted) and who may command it."""
import re
import secrets
import time
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.control.store import TELEGRAM, load_state, save_state
from app.security.secretbox import decrypt, encrypt

# Strict, because the token becomes part of a request path.
BOT_TOKEN = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
LINK_SECONDS = 600


@dataclass(frozen=True)
class BotLink:
    token: str
    username: str = ""
    chat_id: int | None = None
    user_id: int | None = None  # the only person whose commands count


async def load_bot_link(db: AsyncSession, secret: str) -> BotLink | None:
    saved = await load_state(db, TELEGRAM)
    token = decrypt(saved["token"], secret) if saved and secret else None
    if not token:
        return None
    return BotLink(token, saved.get("username", ""), saved.get("chat_id"), saved.get("user_id"))


async def save_bot_token(db: AsyncSession, token: str, username: str, secret: str) -> None:
    """A new bot starts unlinked."""
    await save_state(db, TELEGRAM, {"token": encrypt(token, secret), "username": username})


async def new_link_code(db: AsyncSession) -> str | None:
    saved = await load_state(db, TELEGRAM)
    if not saved:
        return None
    code = secrets.token_hex(4)
    expires = time.time() + LINK_SECONDS
    await save_state(db, TELEGRAM, {**saved, "code": code, "code_expires": expires})
    return code


async def redeem_link_code(db: AsyncSession, code: str, chat_id: int, user_id: int) -> bool:
    saved = await load_state(db, TELEGRAM)
    expected = (saved or {}).get("code")
    if not expected or time.time() > saved["code_expires"]:
        return False
    if not secrets.compare_digest(code.encode(), expected.encode()):
        return False
    linked = {k: v for k, v in saved.items() if k not in ("code", "code_expires")}
    await save_state(db, TELEGRAM, {**linked, "chat_id": chat_id, "user_id": user_id})
    return True
