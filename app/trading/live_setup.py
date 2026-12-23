"""Decide at start-up whether real money is traded. Anything missing means practice."""
import asyncio
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings
from app.control.store import OWNER, load_state
from app.database.models import PaperPositionRecord
from app.market.jupiter import JupiterClient
from app.trading.live import LiveVenue
from app.trading.models import PositionStatus
from app.trading.readiness import practice_shortfall
from app.wallet.signer import SignerClient, SignerError

logger = logging.getLogger("meco.trading.live")

CONNECT_ATTEMPTS = 30
CONNECT_WAIT_SECONDS = 2.0


async def build_venue(
    session: AsyncSession, settings: Settings, jupiter: JupiterClient
) -> LiveVenue | None:
    """
    Raises when real positions are open but cannot be managed: stopping (and being restarted)
    is safer than running on in practice mode with their stop-losses unwatched.
    """
    owner = (await load_state(session, OWNER) or {}).get("wallet")
    holding = await _open_real_positions(session)
    if not settings.live_trading:
        if holding:
            logger.critical(
                "LIVE_TRADING is off but %d real positions are open. Nothing is watching them.",
                holding,
            )
        return None
    if not holding and not settings.live_without_practice_record:
        shortfall = await practice_shortfall(session)
        if shortfall:
            logger.critical(
                "LIVE_TRADING is on but practice has not earned it yet: %s. Staying in practice "
                "mode. LIVE_WITHOUT_PRACTICE_RECORD=true overrides this.",
                shortfall,
            )
            return None
    if not settings.signer_socket or not owner:
        problem = "no signer is configured" if not settings.signer_socket else "nobody has signed in"
    else:
        venue = LiveVenue(
            jupiter,
            SignerClient(settings.signer_socket),
            buy_slippage_bps=settings.live_buy_slippage_bps,
            sell_slippage_bps=settings.live_sell_slippage_bps,
        )
        problem = await _connect(venue, owner)
        if problem is None:
            logger.warning("LIVE TRADING with real money from wallet %s", venue.wallet)
            return venue
    if holding:
        raise RuntimeError(f"{holding} real positions are open but {problem}")
    logger.critical("LIVE_TRADING is on but %s. Staying in practice mode.", problem)
    return None


async def _connect(venue: LiveVenue, owner: str) -> str | None:
    """The signer may still be starting. Returns what went wrong, or None."""
    for attempt in range(CONNECT_ATTEMPTS):
        try:
            await venue.connect(owner)
            return None
        except SignerError as exc:
            problem = f"the signer refused: {exc}"
            if attempt + 1 < CONNECT_ATTEMPTS:
                await asyncio.sleep(CONNECT_WAIT_SECONDS)
    return problem


async def _open_real_positions(session: AsyncSession) -> int:
    open_states = [PositionStatus.OPEN.value, PositionStatus.PARTIALLY_EXITED.value]
    return await session.scalar(
        select(func.count())
        .select_from(PaperPositionRecord)
        .where(PaperPositionRecord.live, PaperPositionRecord.status.in_(open_states))
    )
