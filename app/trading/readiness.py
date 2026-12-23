"""The bar practice trading has to clear before real money is switched on (docs/plan/03)."""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import PaperPositionRecord, PortfolioSnapshotRecord
from app.trading.models import PositionStatus
from app.trading.risk_gateway import RiskGatewayConfig

MIN_TRADES = 200
MIN_DAYS = 7


async def practice_shortfall(session: AsyncSession) -> str | None:
    """What the practice record still lacks, or None. Once real money has traded it stays None."""
    positions = PaperPositionRecord
    if await session.scalar(select(positions.id).where(positions.live).limit(1)):
        return None
    trades, first, last, average = (
        await session.execute(
            select(
                func.count(),
                func.min(positions.entry_time),
                func.max(positions.closed_at),
                func.avg(positions.realised_pnl_usd - positions.total_fees_paid_usd),
            ).where(~positions.live, positions.status == PositionStatus.CLOSED.value)
        )
    ).one()
    drawdown = await session.scalar(
        select(func.max(PortfolioSnapshotRecord.current_drawdown_pct)).where(
            ~PortfolioSnapshotRecord.live
        )
    )
    days = (last - first).total_seconds() / 86400 if trades else 0.0
    limit = RiskGatewayConfig().max_drawdown_pct

    lacking = []
    if trades < MIN_TRADES:
        lacking.append(f"{trades} of {MIN_TRADES} finished trades")
    if days < MIN_DAYS:
        lacking.append(f"{days:.1f} of {MIN_DAYS} days")
    if trades and average <= 0:
        lacking.append(f"the average trade made ${average:.2f} after fees")
    if Decimal(str(drawdown or 0)) > limit:
        lacking.append(f"it once fell {drawdown:.1f}% from its peak (limit {limit}%)")
    return "; ".join(lacking) or None
