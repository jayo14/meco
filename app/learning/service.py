"""
Records every coin judged, follows its price, retrains nightly and scores new calls.

The model can only block a buy, and only while its own forward record earns that. It never
touches money limits, safety rules or live mode.
"""
import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import LearningSample, ModelArtifactRecordDB
from app.decision.models import DecisionOutcome, TokenDecisionInput, TokenDecisionResult
from app.learning import model as modelling
from app.learning.features import extract
from app.learning.outcomes import HORIZON_SECONDS, judge
from app.market.dexscreener import get_price, get_prices

logger = logging.getLogger("meco.learning")

FAMILY = "lightgbm"
RETRAIN_EVERY = timedelta(hours=24)
RECENT_CALLS = 500  # the gate judges the newest calls, so a model that decays is switched off
TRAINING_SAMPLES = 20_000
MAX_GAP = timedelta(minutes=5)  # a longer blind spot and the outcome cannot be trusted

Prices = Callable[[list[str]], Awaitable[dict[str, float]]]
Price = Callable[[str], Awaitable[float | None]]


class Learner:
    def __init__(
        self,
        session_factory: Callable[[], AsyncSession],
        prices: Prices = get_prices,
        price: Price = get_price,
    ) -> None:
        self.session_factory = session_factory
        self.prices = prices
        self.price = price
        self.model: modelling.Model | None = None
        self.model_id: str | None = None
        self.blocking = False

    async def observe(
        self, token_input: TokenDecisionInput, decision: TokenDecisionResult
    ) -> bool:
        """Record the call. True means the model blocks this buy."""
        price = (token_input.liquidity_pool or {}).get("price_usd")
        if not price or price <= 0:
            return False
        candidate = decision.outcome == DecisionOutcome.PAPER_TRADE_CANDIDATE
        features = extract(token_input, decision)
        approved = None
        if self.model is not None:
            approved = self.model.score(features) >= self.model.threshold
        async with self.session_factory() as session, session.begin():
            already = await session.scalar(
                select(LearningSample.id).where(
                    LearningSample.mint_address == decision.mint_address,
                    LearningSample.candidate == candidate,
                    LearningSample.net_return_pct.is_(None),
                )
            )
            if already is None:
                now = datetime.now(timezone.utc)
                session.add(
                    LearningSample(
                        mint_address=decision.mint_address,
                        decided_at=now,
                        checked_at=now,
                        entry_price=float(price),
                        features=features,
                        candidate=candidate,
                        model_id=self.model_id,
                        model_approved=approved,
                    )
                )
        return candidate and self.blocking and approved is False

    async def track(self, now: datetime | None = None) -> int:
        """Look up prices for unsettled calls and settle those that are done."""
        settled = 0
        async with self.session_factory() as session, session.begin():
            waiting = (
                await session.scalars(
                    select(LearningSample).where(LearningSample.net_return_pct.is_(None))
                )
            ).all()
            if not waiting:
                return 0
            prices = await self.prices(sorted({s.mint_address for s in waiting}))
            now = now or datetime.now(timezone.utc)
            for sample in waiting:
                if now - sample.checked_at > MAX_GAP:
                    await session.delete(sample)  # we were not watching
                    continue
                age = (now - sample.decided_at).total_seconds()
                price = prices.get(sample.mint_address)
                if price is None and age >= HORIZON_SECONDS:
                    # "No market" means a total loss, so ask about this coin by itself first.
                    try:
                        price = await self.price(sample.mint_address)
                    except Exception as exc:
                        logger.warning("No price for %s: %s", sample.mint_address, exc)
                        continue
                sample.checked_at = now
                result = judge(sample.entry_price, price, age)
                if result is not None:
                    sample.net_return_pct = result
                    settled += 1
        return settled

    async def refresh(self, now: datetime | None = None) -> None:
        """Retrain if the model is a day old, then decide whether it may block."""
        now = now or datetime.now(timezone.utc)
        async with self.session_factory() as session:
            latest = await _latest_model(session)
            if latest is None or now - latest.created_at >= RETRAIN_EVERY:
                latest = await self._train(session, now) or latest
            if latest is not None:
                stored = latest.hyperparameters
                self.model = modelling.Model(
                    latest.feature_columns["names"], stored["threshold"], stored["model"]
                )
                self.model_id = latest.id
            verdict = await judge_recent(session)
        if verdict.may_block != self.blocking:
            logger.warning(
                "The learned filter is now %s (approved calls %s%%, all calls %s%%).",
                "blocking weak buys" if verdict.may_block else "only watching",
                verdict.kept_return_pct,
                verdict.all_return_pct,
            )
        self.blocking = verdict.may_block and self.model is not None

    async def _train(
        self, session: AsyncSession, now: datetime
    ) -> ModelArtifactRecordDB | None:
        rows = (
            await session.execute(
                select(LearningSample.features, LearningSample.net_return_pct)
                .where(LearningSample.net_return_pct.is_not(None))
                .order_by(LearningSample.decided_at.desc())
                .limit(TRAINING_SAMPLES)
            )
        ).all()
        features = [r[0] for r in rows]
        returns = [r[1] for r in rows]
        trained = await asyncio.to_thread(modelling.train, features, returns)
        if trained is None:
            return None
        record = ModelArtifactRecordDB(
            id=str(uuid.uuid4()),
            version=now.strftime("%Y-%m-%d"),
            model_family=FAMILY,
            hyperparameters={"threshold": trained.threshold, "model": trained.text},
            feature_columns={"names": trained.names},
            trained_dataset_hash=modelling.dataset_hash(features, returns),
            in_sample_metrics={"samples": len(rows), "positive_rate": trained.threshold},
            out_of_sample_metrics={},  # judged forward, call by call: see assess()
            created_at=now,
        )
        session.add(record)
        await session.commit()
        logger.info("Trained a new model on %d settled calls.", len(rows))
        return record


async def _latest_model(session: AsyncSession) -> ModelArtifactRecordDB | None:
    return await session.scalar(
        select(ModelArtifactRecordDB)
        .where(ModelArtifactRecordDB.model_family == FAMILY)
        .order_by(ModelArtifactRecordDB.created_at.desc())
        .limit(1)
    )


async def judge_recent(session: AsyncSession) -> modelling.Verdict:
    rows = (
        await session.execute(
            select(LearningSample.model_approved, LearningSample.net_return_pct)
            .where(
                LearningSample.candidate,
                LearningSample.model_approved.is_not(None),
                LearningSample.net_return_pct.is_not(None),
            )
            .order_by(LearningSample.decided_at.desc())
            .limit(RECENT_CALLS)
        )
    ).all()
    return modelling.assess([(approved, result) for approved, result in rows])


async def summary(session: AsyncSession) -> dict:
    count = select(func.count()).select_from(LearningSample)
    latest = await _latest_model(session)
    verdict = await judge_recent(session)
    return {
        "recorded": await session.scalar(count),
        "settled": await session.scalar(count.where(LearningSample.net_return_pct.is_not(None))),
        "needed": modelling.MIN_TRAINING_SAMPLES,
        "horizon_minutes": HORIZON_SECONDS // 60,
        "trained_at": latest.created_at.isoformat() if latest else None,
        "blocking": verdict.may_block and latest is not None,
        "judged": verdict.calls,
        "judged_needed": modelling.MIN_JUDGED_CALLS,
        "approved_return_pct": verdict.kept_return_pct,
        "all_return_pct": verdict.all_return_pct,
    }
