"""Overview API: real KPIs from the database and the live paper-trading ledger."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import SystemOverviewResponse
from app.api.state import system_state
from app.database.models import (
    EnrichmentTask,
    PaperPositionRecord,
    Token,
    TokenDecisionRecord,
    TokenInvestigation,
)
from app.database.session import get_db

router = APIRouter(prefix="/overview", tags=["Overview"])

_WATCH = ("watchlist", "paper_trade_candidate")
_REJECTED = ("rejected_due_to_hard_risk", "ignore")


async def _count(db: AsyncSession, stmt) -> int:
    return int((await db.execute(stmt)).scalar() or 0)


@router.get("", response_model=SystemOverviewResponse)
async def get_system_overview(db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(hours=24)

    total_tokens = await _count(db, select(func.count(Token.id)))
    new_24h = await _count(db, select(func.count(Token.id)).where(Token.first_discovered_at >= day_ago))
    enriching = await _count(
        db,
        select(func.count(EnrichmentTask.id)).where(EnrichmentTask.status.in_(("pending", "running"))),
    )
    investigating = await _count(
        db,
        select(func.count(TokenInvestigation.id)).where(TokenInvestigation.status.in_(("pending", "running"))),
    )
    # Distinct tokens whose *latest valid* decision falls in each bucket.
    valid = TokenDecisionRecord.expiration_time > now
    watchlisted = await _count(
        db,
        select(func.count(func.distinct(TokenDecisionRecord.mint_address))).where(
            valid, TokenDecisionRecord.outcome.in_(_WATCH)
        ),
    )
    rejected = await _count(
        db,
        select(func.count(func.distinct(TokenDecisionRecord.mint_address))).where(
            TokenDecisionRecord.decision_timestamp >= day_ago,
            TokenDecisionRecord.outcome.in_(_REJECTED),
        ),
    )

    engine = system_state.paper_engine
    acc = engine.account
    positions = engine.position_manager.all_active_positions()
    closed_count = await _count(
        db, select(func.count(PaperPositionRecord.id)).where(
            PaperPositionRecord.status == "closed",
            PaperPositionRecord.live == system_state.paper_engine.live,
        )
    )
    gate = engine.risk_gateway
    active = [s for s, on in system_state.active_strategies.items() if on]

    return SystemOverviewResponse(
        system_status="emergency_halt" if gate.is_emergency_stop_active else "operational",
        total_tokens_discovered=total_tokens,
        new_tokens_last_24h=new_24h,
        tokens_enriching_count=enriching,
        tokens_under_investigation_count=investigating,
        watchlisted_opportunities_count=watchlisted,
        rejected_opportunities_count=rejected,
        open_paper_positions_count=len(positions),
        closed_paper_positions_count=closed_count,
        portfolio_starting_capital=float(acc.starting_capital),
        portfolio_available_capital=float(acc.available_capital),
        portfolio_reserved_capital=float(acc.reserved_capital),
        portfolio_net_equity=float(acc.get_net_equity(positions)),
        realised_pnl_usd=float(acc.realised_pnl),
        unrealised_pnl_usd=float(acc.get_unrealised_pnl(positions)),
        total_fees_paid_usd=float(acc.total_fees_paid),
        current_drawdown_pct=float(acc.get_drawdown_pct(positions)),
        active_strategies_count=len(active),
        active_strategies=active,
        emergency_stop_active=gate.is_emergency_stop_active,
        as_of=now,
    )
