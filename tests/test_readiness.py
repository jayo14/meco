"""The practice record that real money requires. Runs inside a transaction that is rolled back."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest_asyncio
from sqlalchemy import delete

from app.database.models import PaperPositionRecord, PortfolioSnapshotRecord
from app.database.session import SessionLocal
from app.trading.readiness import practice_shortfall


@pytest_asyncio.fixture
async def session():
    async with SessionLocal() as s:
        await s.execute(delete(PaperPositionRecord))
        await s.execute(delete(PortfolioSnapshotRecord))
        yield s
        await s.rollback()


def trades(count, *, days, pnl, fees=0.1, live=False):
    start = datetime.now(timezone.utc) - timedelta(days=days)
    return [
        PaperPositionRecord(
            id=str(uuid.uuid4()), live=live, proposal_id=str(uuid.uuid4()), mint_address="M",
            strategy_id="s", status="closed", entry_time=start,
            closed_at=start + timedelta(days=days), entry_price=1.0, quantity=0.0,
            capital_committed=0.0, current_mark_price=1.0, realised_pnl_usd=pnl,
            total_fees_paid_usd=fees, exit_conditions={}, peak_price=1.0,
        )
        for _ in range(count)
    ]


async def test_an_empty_record_is_not_enough(session):
    assert await practice_shortfall(session) == "0 of 200 finished trades; 0.0 of 7 days"


async def test_enough_profitable_trades_over_a_week_pass(session):
    session.add_all(trades(200, days=8, pnl=1.0))
    assert await practice_shortfall(session) is None


async def test_fees_count_against_the_average(session):
    session.add_all(trades(200, days=8, pnl=0.05))
    assert await practice_shortfall(session) == "the average trade made $-0.05 after fees"


async def test_a_deep_fall_fails_even_when_profitable(session):
    session.add_all(trades(200, days=8, pnl=1.0))
    now = datetime.now(timezone.utc)
    session.add(
        PortfolioSnapshotRecord(
            id=str(uuid.uuid4()), timestamp=now, starting_capital=1, available_capital=1,
            reserved_capital=0, open_positions_value=0, net_equity=1, peak_equity=1,
            current_drawdown_pct=25.0,
        )
    )
    assert "25.0%" in await practice_shortfall(session)


async def test_once_real_money_has_traded_it_stays_unlocked(session):
    session.add_all(trades(1, days=1, pnl=-5.0, live=True))
    assert await practice_shortfall(session) is None
