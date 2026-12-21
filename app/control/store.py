"""Persistence for owner settings that must survive a restart (one JSON value per key)."""
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import OperatorStateRecord

CONTROLS = "controls"
OWNER = "owner"
LIMITS = "limits"
LLM = "llm"
TELEGRAM = "telegram"


async def load_state(session: AsyncSession, key: str) -> dict[str, Any] | None:
    record = await session.get(OperatorStateRecord, key)
    return record.value if record else None


async def save_state(session: AsyncSession, key: str, value: dict[str, Any]) -> None:
    await session.merge(OperatorStateRecord(key=key, value=value))
    await session.commit()


async def load_controls(session: AsyncSession) -> dict[str, Any] | None:
    return await load_state(session, CONTROLS)


async def save_controls(session: AsyncSession, controls: dict[str, Any]) -> None:
    await save_state(session, CONTROLS, controls)
