"""The contracts that arrived from Telegram and what Miko did about each."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Signal, TokenDecisionRecord, TradeReviewRecord
from app.database.session import get_db

router = APIRouter(prefix="/calls", tags=["Calls"])


async def _latest_by_mint(db: AsyncSession, record, mints: list[str], order_by) -> dict:
    stmt = select(record).where(record.mint_address.in_(mints)).order_by(order_by)
    # Oldest first, so the newest row for a mint wins.
    return {row.mint_address: row for row in (await db.execute(stmt)).scalars()}


@router.get("")
async def list_calls(
    limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    stmt = select(Signal).order_by(desc(Signal.message_created_at)).limit(limit)
    signals = list((await db.execute(stmt)).scalars())
    mints = [s.token_address for s in signals]
    decisions = await _latest_by_mint(
        db, TokenDecisionRecord, mints, TokenDecisionRecord.decision_timestamp
    )
    reviews = await _latest_by_mint(db, TradeReviewRecord, mints, TradeReviewRecord.created_at)
    calls = []
    for signal in signals:
        decision = decisions.get(signal.token_address)
        review = reviews.get(signal.token_address)
        calls.append(
            {
                "mint_address": signal.token_address,
                "source": signal.source_name or str(signal.chat_id),
                "received_at": signal.message_created_at.isoformat(),
                "decision": decision.outcome if decision else None,
                "why": decision.reasoning_summary if decision else None,
                "review": f"{review.action}: {review.reason}" if review else None,
            }
        )
    return calls
