"""An append-only record of who did what with the owner's money and settings."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AuditLogRecord


async def audit(db: AsyncSession, actor: str, action: str, details: dict | None = None) -> None:
    """`details` must never contain a key, token or signature."""
    db.add(AuditLogRecord(actor=actor, action=action, details=details or {}))
    await db.commit()
