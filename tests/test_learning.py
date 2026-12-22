import random
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import delete, select

from app.database.models import LearningSample, ModelArtifactRecordDB
from app.database.session import SessionLocal
from app.decision.engine import DecisionEngine
from app.decision.models import DecisionOutcome, TokenDecisionInput
from app.learning import model as modelling
from app.learning.outcomes import judge
from app.learning.service import Learner, summary
from app.market import dexscreener


def test_a_call_settles_at_the_target_the_stop_or_the_time_limit():
    assert judge(1.0, 1.1, 60) is None
    assert judge(1.0, 1.4, 60) == pytest.approx(37.0)  # 40% less costs
    assert judge(1.0, 0.5, 60) == pytest.approx(-53.0)  # a gap through the stop counts in full
    assert judge(1.0, 1.1, 1800) == pytest.approx(7.0)
    assert judge(1.0, None, 60) is None
    assert judge(1.0, None, 1800) == -100.0  # the market vanished


def test_the_model_needs_data_then_learns_what_wins():
    rng = random.Random(7)
    features = [{"good": rng.random(), "noise": rng.random()} for _ in range(400)]
    returns = [20.0 if f["good"] > 0.6 else -15.0 for f in features]
    assert modelling.train(features[:50], returns[:50]) is None

    trained = modelling.train(features, returns)
    assert trained.score({"good": 0.9, "noise": 0.5}) > trained.threshold
    assert trained.score({"good": 0.1, "noise": None}) < trained.threshold


def test_blocking_must_be_earned():
    better = [(True, 10.0)] * 60 + [(False, -20.0)] * 60
    assert modelling.assess(better).may_block
    assert not modelling.assess(better[:50]).may_block  # too few calls
    assert not modelling.assess([(i % 2 == 0, (-1) ** i * 0.1) for i in range(200)]).may_block
    assert not modelling.assess([(not ok, r) for ok, r in better]).may_block  # backwards


@pytest.fixture
async def clean():
    async def wipe():
        async with SessionLocal() as session, session.begin():
            await session.execute(delete(LearningSample))
            await session.execute(delete(ModelArtifactRecordDB))

    await wipe()
    yield
    await wipe()


def call(price: float, liquidity: float = 50_000.0):
    token = TokenDecisionInput(
        mint_address=f"Learn{uuid.uuid4().hex}"[:44],
        liquidity_pool={"price_usd": price, "liquidity_usd": liquidity},
    )
    decision = DecisionEngine().evaluate(token)
    return token, decision.model_copy(update={"outcome": DecisionOutcome.PAPER_TRADE_CANDIDATE})


async def test_calls_are_recorded_followed_and_learned_from(clean):
    prices: dict[str, float] = {}

    async def lookup(mints):
        return {m: prices[m] for m in mints if m in prices}

    learner = Learner(SessionLocal, prices=lookup)
    for i in range(240):
        rich = i % 2 == 0
        token, decision = call(1.0, liquidity=90_000.0 if rich else 1_000.0)
        assert not await learner.observe(token, decision)  # nothing learned yet
        await learner.observe(token, decision)  # seen again: recorded once
        prices[token.mint_address] = 1.5 if rich else 0.5
    assert await learner.track() == 240
    await learner.refresh()
    assert learner.model is not None and not learner.blocking

    for i in range(200):
        rich = i % 2 == 0
        token, decision = call(1.0, liquidity=90_000.0 if rich else 1_000.0)
        await learner.observe(token, decision)
        prices[token.mint_address] = 1.5 if rich else 0.5
    await learner.track()
    await learner.refresh()

    assert learner.blocking
    assert await learner.observe(*call(1.0, liquidity=1_000.0))
    assert not await learner.observe(*call(1.0, liquidity=90_000.0))
    async with SessionLocal() as session:
        report = await summary(session)
    assert report["recorded"] == 442 and report["blocking"]
    assert report["approved_return_pct"] > report["all_return_pct"]


async def test_a_call_that_went_unwatched_is_thrown_away(clean):
    async def lookup(mints):
        return {}

    learner = Learner(SessionLocal, prices=lookup)
    await learner.observe(*call(1.0))
    await learner.track(now=datetime.now(timezone.utc) + timedelta(hours=2))
    async with SessionLocal() as session:
        assert (await session.scalars(select(LearningSample))).all() == []


async def test_a_coin_is_only_written_off_after_its_own_lookup(clean):
    async def batch(mints):
        return {}

    async def alone(mint):
        return 1.1

    learner = Learner(SessionLocal, prices=batch, price=alone)
    await learner.observe(*call(1.0))
    start = datetime.now(timezone.utc)
    for minutes in range(4, 33, 4):  # watched the whole time, never more than 5 minutes apart
        await learner.track(now=start + timedelta(minutes=minutes))
    async with SessionLocal() as session:
        [sample] = (await session.scalars(select(LearningSample))).all()
    assert sample.net_return_pct == pytest.approx(7.0)


async def test_a_cut_off_batch_reply_is_asked_for_again(monkeypatch):
    mints = [f"mint{i}" for i in range(20)]
    asked = []

    def reply(request):
        wanted = request.url.path.rsplit("/", 1)[1].split(",")
        asked.append(len(wanted))
        pair = {"priceUsd": "2", "liquidity": {"usd": 1}}
        # Ten pools for each token, and no reply holds more than 30.
        pairs = [pair | {"baseToken": {"address": m}} for m in wanted for _ in range(10)]
        return httpx.Response(200, json=pairs[:30])

    real = httpx.AsyncClient
    monkeypatch.setattr(
        dexscreener.httpx, "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(reply), **kw),
    )
    assert set(await dexscreener.get_prices(mints)) == set(mints)
    assert asked == [20, 17, 14, 11, 8, 5, 2]
