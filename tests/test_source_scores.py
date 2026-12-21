import uuid
from datetime import datetime, timezone

from sqlalchemy import delete

from app.database.models import MarketObservation, Signal
from app.database.session import SessionLocal
from app.research.source_scores import score_sources


async def test_scores_each_channel_from_its_first_call_per_token():
    now = datetime.now(timezone.utc)
    channel = f"chan-{uuid.uuid4().hex}"
    signals = [
        Signal(
            chat_id=1,
            message_id=uuid.uuid4().int % 10**12,
            message_text="call",
            message_created_at=now,
            source_name=channel,
            token_address=token,
        )
        for token in ("TokenUp", "TokenDown", "TokenUp")  # the repost must not count
    ]
    async with SessionLocal() as s:
        s.add_all(signals)
        await s.flush()
        for signal, later in zip(signals, (1.5, 0.5, 9.0), strict=True):
            for seconds, price in ((10, 1.0), (300, later)):
                s.add(
                    MarketObservation(
                        signal_id=signal.id,
                        token_address=signal.token_address,
                        target_seconds=seconds,
                        seconds_since_signal=seconds,
                        price_usd=price,
                        observed_at=now,
                    )
                )
        await s.commit()
    ids = [signal.id for signal in signals]

    try:
        async with SessionLocal() as s:
            score = next(x for x in await score_sources(s) if x.source == channel)
        assert (score.calls, score.measured_5m) == (2, 2)
        assert score.median_return_5m_pct == 0.0
        assert score.win_rate_5m_pct == 50.0
        assert score.median_return_15m_pct is None
        assert not score.enough_data
    finally:
        async with SessionLocal() as s:
            await s.execute(delete(MarketObservation).where(MarketObservation.signal_id.in_(ids)))
            await s.execute(delete(Signal).where(Signal.id.in_(ids)))
            await s.commit()
