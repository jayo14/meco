"""Persistence for operator controls (stop and pause flags)."""
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import OperatorStateRecord

_KEY = "controls"


async def load_controls(session: AsyncSession) -> dict[str, Any] | None:
    record = await session.get(OperatorStateRecord, _KEY)
    return record.value if record else None


async def save_controls(session: AsyncSession, controls: dict[str, Any]) -> None:
    await session.merge(OperatorStateRecord(key=_KEY, value=controls))
    await session.commit()
