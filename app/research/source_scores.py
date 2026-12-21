"""
How each call channel's signals actually performed, from recorded price observations.

Returns are measured from the first observation (10s after the call, about the earliest Meco could
act) and ignore fees and slippage, so real results would be worse.
"""
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import MarketObservation, Signal

ENTRY_SECONDS = 10
HORIZONS = (300, 900)
MIN_MEANINGFUL_CALLS = 30


@dataclass(frozen=True)
class SourceScore:
    source: str
    calls: int
    measured_5m: int
    median_return_5m_pct: float | None
    win_rate_5m_pct: float | None
    median_return_15m_pct: float | None
    enough_data: bool

    def to_dict(self) -> dict:
        return asdict(self)


async def score_sources(session: AsyncSession, lookback_days: int = 30) -> list[SourceScore]:
    """Scores per source, best median 5-minute return first; unmeasured sources last."""
    since = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    name = Signal.source_name

    # A token reposted by the same channel counts once: its first call.
    calls: dict[tuple[str, str], int] = {}
    rows = await session.execute(
        select(Signal.id, name, Signal.chat_id, Signal.token_address)
        .where(Signal.message_created_at >= since)
        .order_by(Signal.message_created_at, Signal.id)
    )
    for signal_id, source_name, chat_id, token in rows:
        calls.setdefault((source_name or str(chat_id), token), signal_id)

    prices: dict[int, dict[int, float]] = defaultdict(dict)
    observations = await session.execute(
        select(
            MarketObservation.signal_id,
            MarketObservation.target_seconds,
            MarketObservation.price_usd,
        ).where(
            MarketObservation.signal_id.in_(calls.values()),
            MarketObservation.target_seconds.in_((ENTRY_SECONDS, *HORIZONS)),
            MarketObservation.price_usd > 0,
        )
    )
    for signal_id, seconds, price in observations:
        prices[signal_id][seconds] = price

    totals: dict[str, int] = defaultdict(int)
    returns: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for (source, _token), signal_id in calls.items():
        totals[source] += 1
        seen = prices.get(signal_id, {})
        entry = seen.get(ENTRY_SECONDS)
        for horizon in HORIZONS:
            if entry and horizon in seen:
                returns[source][horizon].append((seen[horizon] / entry - 1) * 100)

    scores = []
    for source, total in totals.items():
        short, long = returns[source][300], returns[source][900]
        scores.append(
            SourceScore(
                source=source,
                calls=total,
                measured_5m=len(short),
                median_return_5m_pct=round(median(short), 2) if short else None,
                win_rate_5m_pct=(
                    round(100 * sum(r > 0 for r in short) / len(short), 1) if short else None
                ),
                median_return_15m_pct=round(median(long), 2) if long else None,
                enough_data=len(short) >= MIN_MEANINGFUL_CALLS,
            )
        )
    scores.sort(
        key=lambda s: (s.median_return_5m_pct is None, -(s.median_return_5m_pct or 0), s.source)
    )
    return scores
