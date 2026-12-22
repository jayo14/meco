"""Decide at start-up whether real money is traded. Anything missing means practice."""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings
from app.control.store import OWNER, load_state
from app.market.jupiter import JupiterClient
from app.trading.live import LiveVenue
from app.wallet.signer import SignerClient, SignerError

logger = logging.getLogger("meco.trading.live")


async def build_venue(
    session: AsyncSession, settings: Settings, jupiter: JupiterClient
) -> LiveVenue | None:
    if not settings.live_trading:
        return None
    owner = (await load_state(session, OWNER) or {}).get("wallet")
    if not settings.signer_socket or not owner:
        logger.critical(
            "LIVE_TRADING is on but %s. Staying in practice mode.",
            "no signer is configured" if not settings.signer_socket else "nobody has signed in yet",
        )
        return None
    venue = LiveVenue(
        jupiter,
        SignerClient(settings.signer_socket),
        buy_slippage_bps=settings.live_buy_slippage_bps,
        sell_slippage_bps=settings.live_sell_slippage_bps,
    )
    try:
        await venue.connect(owner)
    except SignerError as exc:
        logger.critical("LIVE_TRADING is on but the signer refused: %s. Staying in practice.", exc)
        return None
    logger.warning("LIVE TRADING with real money from wallet %s", venue.wallet)
    return venue
