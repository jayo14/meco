"""Paper Trading Centre API. Every position here is SIMULATED; there is no live trading."""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import PaperPositionItem
from app.api.state import system_state
from app.database.models import PaperPositionRecord, PaperProposalRecord, Token
from app.database.session import get_db

router = APIRouter(prefix="/trading", tags=["Paper Trading Centre"])


def _levels(entry: float, conditions: dict | None) -> tuple[float | None, float | None]:
    """Stop-loss / first take-profit price from the position's real exit conditions."""
    c = conditions or {}
    try:
        sl = float(((c.get("stop_loss") or {}).get("stop_loss_pct")))
        stop = entry * (1 - sl / 100.0)
    except (TypeError, ValueError):
        stop = None
    try:
        stages = (c.get("take_profit") or {}).get("stages") or []
        tp = entry * (1 + float(stages[0]["target_gain_pct"]) / 100.0) if stages else None
    except (TypeError, ValueError, KeyError, IndexError):
        tp = None
    return stop, tp


@router.get("/positions", response_model=list[PaperPositionItem])
async def list_paper_positions(
    db: AsyncSession = Depends(get_db),
    status: Optional[str] = Query(None, description="open, partially_exited, closed"),
    limit: int = Query(200, ge=1, le=1000),
):
    now = datetime.now(timezone.utc)
    stmt = (
        select(PaperPositionRecord, Token.symbol)
        .outerjoin(Token, Token.id == PaperPositionRecord.token_id)
        .where(PaperPositionRecord.live == system_state.paper_engine.live)
        .order_by(desc(PaperPositionRecord.entry_time))
        .limit(limit)
    )
    if status:
        stmt = stmt.where(PaperPositionRecord.status == status)

    live = {p.position_id: p for p in system_state.paper_engine.position_manager.all_active_positions()}
    items: list[PaperPositionItem] = []
    for rec, symbol in (await db.execute(stmt)).all():
        live_pos = live.get(rec.id)
        entry = float(rec.entry_price)
        stop, tp = _levels(entry, rec.exit_conditions)
        end = rec.closed_at or now
        items.append(
            PaperPositionItem(
                position_id=rec.id,
                proposal_id=rec.proposal_id,
                token_mint=rec.mint_address,
                token_symbol=symbol,
                strategy_id=rec.strategy_id,
                status=live_pos.status.value if live_pos else rec.status,
                entry_time=rec.entry_time,
                entry_price=entry,
                current_mark_price=float(live_pos.current_mark_price if live_pos else rec.current_mark_price),
                quantity=float(live_pos.quantity if live_pos else rec.quantity),
                capital_committed=float(live_pos.capital_committed if live_pos else rec.capital_committed),
                unrealised_pnl_usd=float(live_pos.unrealised_pnl_usd if live_pos else rec.unrealised_pnl_usd),
                realised_pnl_usd=float(live_pos.realised_pnl_usd if live_pos else rec.realised_pnl_usd),
                total_fees_paid_usd=float(live_pos.total_fees_paid_usd if live_pos else rec.total_fees_paid_usd),
                stop_loss_price=stop,
                take_profit_price=tp,
                peak_price=float(live_pos.peak_price if live_pos else rec.peak_price),
                max_favourable_excursion_usd=float(
                    live_pos.max_favourable_excursion_usd if live_pos else rec.max_favourable_excursion_usd
                ),
                max_adverse_excursion_usd=float(
                    live_pos.max_adverse_excursion_usd if live_pos else rec.max_adverse_excursion_usd
                ),
                holding_duration_seconds=max(0.0, (end - rec.entry_time).total_seconds()),
                exit_reason=rec.exit_reason,
                closed_at=rec.closed_at,
                is_simulated=True,
            )
        )
    return items


@router.get("/proposals")
async def list_proposals(
    db: AsyncSession = Depends(get_db),
    status: str = Query("pending", description="pending (default), executed, rejected, expired, failed or all"),
    limit: int = Query(50, ge=1, le=200),
):
    """Trade proposals by status (pending by default), with any risk-gateway rejection reason."""
    stmt = (
        select(PaperProposalRecord)
        .where(PaperProposalRecord.live == system_state.paper_engine.live)
        .order_by(desc(PaperProposalRecord.proposal_timestamp))
        .limit(limit)
    )
    if status != "all":
        stmt = stmt.where(PaperProposalRecord.status == status)
    rows = (await db.execute(stmt)).scalars()
    return [
        {
            "proposal_id": p.id,
            "mint_address": p.mint_address,
            "strategy_id": p.strategy_id,
            "proposed_position_size_usd": p.proposed_position_size_usd,
            "expected_execution_price": p.proposed_entry_price,
            "expected_slippage_pct": p.expected_slippage_pct,
            "status": p.status,
            "rejection_reason": p.rejection_reason,
            "timestamp": p.proposal_timestamp.isoformat(),
            "expires_at": p.proposal_expiration.isoformat(),
        }
        for p in rows
    ]
