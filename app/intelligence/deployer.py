"""
What this system has itself observed about a token's deployer.

A "rug" here means an earlier token by the same wallet whose liquidity later fell by 90% or more
from its observed peak. It cannot tell a deliberate pull from a collapse, and it only knows about
launches Meco saw.
"""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Token, TokenMarketSnapshot

MIN_PEAK_LIQUIDITY_USD = 1000.0
COLLAPSE_RATIO = 0.10


async def build_deployer_intelligence(
    session: AsyncSession, token: Token, as_of: datetime
) -> dict | None:
    """Deployer record using only data observed up to `as_of`. None if the deployer is unknown."""
    if not token.deployer_address:
        return None

    others = (
        select(Token.id)
        .where(
            Token.deployer_address == token.deployer_address,
            Token.id != token.id,
            Token.first_discovered_at <= as_of,
        )
    )
    total_others = (
        await session.execute(select(func.count()).select_from(others.subquery()))
    ).scalar_one()

    observed = (
        TokenMarketSnapshot.token_id.in_(others),
        TokenMarketSnapshot.observed_at <= as_of,
        TokenMarketSnapshot.liquidity_usd.is_not(None),
    )
    peaks = (
        select(
            TokenMarketSnapshot.token_id,
            func.max(TokenMarketSnapshot.liquidity_usd).label("peak"),
            func.max(TokenMarketSnapshot.observed_at).label("last_seen"),
        )
        .where(*observed)
        .group_by(TokenMarketSnapshot.token_id)
        .subquery()
    )
    collapsed = (
        select(func.count(func.distinct(TokenMarketSnapshot.token_id)))
        .join(
            peaks,
            (peaks.c.token_id == TokenMarketSnapshot.token_id)
            & (peaks.c.last_seen == TokenMarketSnapshot.observed_at),
        )
        .where(
            peaks.c.peak >= MIN_PEAK_LIQUIDITY_USD,
            TokenMarketSnapshot.liquidity_usd <= peaks.c.peak * COLLAPSE_RATIO,
        )
    )
    return {
        "address": token.deployer_address,
        "total_deployed_tokens": total_others + 1,
        "known_rug_count": (await session.execute(collapsed)).scalar_one(),
    }
