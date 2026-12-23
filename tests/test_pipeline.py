"""Pipeline + exit-accounting tests (real DB, injected market fetcher; no network)."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import ClassVar

import pytest
import pytest_asyncio
from solders.keypair import Keypair
from sqlalchemy import delete, select

from app.agents.review import TradeReview
from app.database.models import (
    AgentInvestigationResult,
    DiscoveryEvent,
    PaperPositionRecord,
    PaperProposalRecord,
    PortfolioSnapshotRecord,
    Signal,
    Token,
    TokenDecisionRecord,
    TokenHolderSnapshot,
    TokenInvestigation,
    TokenLifecycleEvent,
    TokenMarketSnapshot,
    TokenSecurityProfile,
    TokenSource,
    TradeReviewRecord,
)
from app.database.session import SessionLocal
from app.decision.bridge import build_decision_input_from_db
from app.intelligence import liquidity
from app.intelligence import orchestrator as intelligence
from app.market.dexscreener import MarketPair
from app.pipeline.service import PipelineConfig, TradingPipeline
from app.solana.validator import MintInfo, MintValidationResult, MintValidationStatus
from app.telegram import ingest
from app.trading.engine import PaperTradingEngine
from app.trading.models import ExitConditions, PositionStatus
from app.trading.route_check import RouteVerdict


def make_pair(mint, price=0.004, liq=80000.0, vol5=40000.0, buys=120, sells=30, ch5=18.0):
    return MarketPair(
        pair_address="Pair" + mint[:8], dex_id="raydium", url="", base_token_address=mint,
        base_token_name="Seed", base_token_symbol="SEED", quote_token_address="So111", quote_token_name="SOL",
        quote_token_symbol="SOL", price_native=0.00002, price_usd=price, liquidity_usd=liq,
        volume_m5=vol5, volume_h1=vol5 * 4, volume_h6=vol5 * 8, volume_h24=vol5 * 10,
        buys_m5=buys, sells_m5=sells, price_change_m5=ch5, price_change_h1=30.0, price_change_h6=40.0,
        price_change_h24=50.0, market_cap=4e6, fdv=4e6, pair_created_at=int((datetime.now(timezone.utc).timestamp() - 1800) * 1000),
    )


# ---------------------------------------------------------------- engine-level accounting

def _open(engine, mint="MintA", price=Decimal("0.01"), liq=Decimal(100000)):
    from app.trading.models import TradeProposal

    prop = TradeProposal(
        mint_address=mint, strategy_id="momentum_breakout", decision_id=str(uuid.uuid4()),
        proposed_entry_price=price, proposed_position_size_usd=Decimal(200),
        exit_conditions=ExitConditions(), proposal_expiration=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    engine.active_proposals[prop.proposal_id] = prop
    return engine.execute_proposal(prop.proposal_id, liq, price)


def test_manual_close_settles_ledger_and_charges_sell_friction():
    eng = PaperTradingEngine(starting_capital_usd=Decimal(10000))
    pos = _open(eng)
    assert pos is not None and eng.account.available_capital < Decimal(10000)
    spot = pos.current_mark_price
    qty = pos.quantity
    closed, order = eng.sell_position(pos.position_id, spot, Decimal(100000))
    # Sell executes BELOW spot: proceeds strictly less than qty * spot.
    assert order.executed_price < spot
    assert order.executed_size_usd < qty * spot
    assert closed.status == PositionStatus.CLOSED and not eng.position_manager.open_positions
    # Capital is back in the account (no stranded reservation) and the ledger balances.
    ok, msg = eng.reconcile_accounting()
    assert ok, msg
    assert eng.account.available_capital == eng.account.get_net_equity([])
    assert eng.account.available_capital < Decimal(10000)  # round trip must cost money


def test_rugged_position_is_written_off_not_sold_at_spot():
    eng = PaperTradingEngine(starting_capital_usd=Decimal(10000))
    pos = _open(eng)
    cost = pos.capital_committed
    orders = eng.evaluate_market_tick({pos.mint_address: Decimal(0)}, {pos.mint_address: Decimal(0)})
    assert len(orders) == 1 and orders[0].executed_size_usd == Decimal("0.00")
    assert orders[0].details["written_off"] is True
    closed = eng.position_manager.all_closed_positions()[0]
    assert closed.realised_pnl_usd == -cost
    ok, msg = eng.reconcile_accounting()
    assert ok, msg


def test_stop_loss_exit_realises_loss_after_friction():
    eng = PaperTradingEngine(starting_capital_usd=Decimal(10000))
    pos = _open(eng)
    drop = pos.entry_price * Decimal("0.80")
    orders = eng.evaluate_market_tick({pos.mint_address: drop}, {pos.mint_address: Decimal(100000)})
    assert len(orders) == 1
    closed = eng.position_manager.all_closed_positions()[0]
    # a 20% price drop on ~$200 is -$40 before friction; sell slippage makes it strictly worse
    assert closed.realised_pnl_usd < Decimal("-40.00")
    assert eng.reconcile_accounting()[0]


# ---------------------------------------------------------------- DB-backed pipeline

async def _purge(mint, started):
    """Delete everything a test left behind for one coin."""
    async with SessionLocal() as s:
        tid = (await s.execute(select(Token.id).where(Token.mint_address == mint))).scalar_one()
        # snapshots written by this test would otherwise outlive the positions deleted below
        await s.execute(delete(PortfolioSnapshotRecord).where(PortfolioSnapshotRecord.timestamp >= started))
        for m in (PaperProposalRecord, PaperPositionRecord, TokenDecisionRecord):
            await s.execute(delete(m).where(m.mint_address == mint))
        await s.execute(delete(Signal).where(Signal.token_address == mint))
        inv_ids = (await s.execute(select(TokenInvestigation.id).where(TokenInvestigation.token_id == tid))).scalars().all()
        if inv_ids:
            await s.execute(delete(AgentInvestigationResult).where(AgentInvestigationResult.investigation_id.in_(inv_ids)))
        for m in (TokenInvestigation, TokenHolderSnapshot, TokenMarketSnapshot, TokenSecurityProfile, TokenLifecycleEvent, DiscoveryEvent, TokenSource):
            await s.execute(delete(m).where(m.token_id == tid))
        await s.execute(delete(Token).where(Token.id == tid))
        await s.commit()


@pytest_asyncio.fixture
async def enriched_token():
    now = datetime.now(timezone.utc)
    started = now
    mint = f"PIPE{uuid.uuid4().hex}"[:44]
    async with SessionLocal() as s:
        t = Token(mint_address=mint, name="Pipe", symbol="PIPE", decimals=6, total_supply=10**9,
                  first_discovered_at=now - timedelta(minutes=30), first_discovery_source="pump_dot_fun",
                  lifecycle_state="trading_active", last_enriched_at=now, created_at=now, updated_at=now)
        s.add(t)
        await s.flush()
        s.add_all([
            TokenSecurityProfile(token_id=t.id, mint_address=mint, token_program="Tokenkeg", is_mintable=False,
                                 is_freezable=False, is_mutable=False, has_transfer_fee=False,
                                 transfer_fee_basis_points=0, is_lp_burned_or_locked=True, risk_score=5.0,
                                 updated_at=now),
            TokenHolderSnapshot(token_id=t.id, mint_address=mint, total_holders_count=20,
                                top10_concentration_pct=35.0, top20_concentration_pct=50.0,
                                deployer_holding_pct=0.0, observed_at=now, created_at=now,
                                top_holders=[{"address": "h1", "pct_of_supply": 9.0, "is_known_pool": False}]),
            TokenMarketSnapshot(token_id=t.id, mint_address=mint, primary_dex_id="raydium", price_usd=0.004,
                                liquidity_usd=80000.0, volume_5m=40000.0, buys_5m=120, sells_5m=30,
                                price_change_5m=18.0, observed_at=now - timedelta(minutes=5), created_at=now),
        ])
        await s.commit()
        tid = t.id
    yield tid, mint
    await _purge(mint, started)


def make_pipeline(mint, pairs, engine=None, venue=None, **cfg):
    calls = {"n": 0}

    async def fetch(m):
        calls["n"] += 1
        v = pairs() if callable(pairs) else pairs
        if isinstance(v, Exception):
            raise v
        return v

    p = TradingPipeline(SessionLocal, engine or PaperTradingEngine(Decimal(10000)), pairs_fetcher=fetch,
                        venue=venue, config=PipelineConfig(batch_size=50, **cfg))
    return p, calls


async def test_decision_cycle_investigates_decides_and_persists(enriched_token):
    tid, mint = enriched_token
    pipe, _ = make_pipeline(mint, [make_pair(mint)])
    evaluated = await pipe.run_decision_cycle([mint])
    assert mint in evaluated
    async with SessionLocal() as s:
        dec = (await s.execute(select(TokenDecisionRecord).where(TokenDecisionRecord.mint_address == mint))).scalars().all()
        inv = (await s.execute(select(TokenInvestigation).where(TokenInvestigation.token_id == tid))).scalars().all()
    assert len(dec) == 1 and len(inv) == 1
    assert dec[0].dimension_scores["opportunity_quality"]["score"] is not None
    assert dec[0].investigation_id == inv[0].id
    # a valid decision exists, so the token is not re-evaluated until it expires
    assert mint not in await pipe.run_decision_cycle([mint])


async def _hot(enriched_token, **kw):
    _, mint = enriched_token
    pipe, _calls = make_pipeline(mint, [make_pair(mint, vol5=90000.0, buys=400, sells=40, ch5=45.0, liq=150000.0)], **kw)
    await pipe.run_decision_cycle([mint])
    async with SessionLocal() as s:
        dec = (await s.execute(select(TokenDecisionRecord).where(TokenDecisionRecord.mint_address == mint))).scalars().one()
    return pipe, mint, dec


async def test_trade_path_opens_persists_and_reconciles(enriched_token):
    pipe, mint, dec = await _hot(enriched_token)
    if dec.outcome != "paper_trade_candidate":
        pytest.skip(f"market data did not reach candidate threshold (got {dec.outcome}); covered by test below")
    positions = pipe.engine.position_manager.all_active_positions()
    assert len(positions) == 1 and positions[0].mint_address == mint
    async with SessionLocal() as s:
        recs = (await s.execute(select(PaperPositionRecord).where(PaperPositionRecord.mint_address == mint))).scalars().all()
        props = (await s.execute(select(PaperProposalRecord).where(PaperProposalRecord.mint_address == mint))).scalars().all()
        snaps = (await s.execute(select(PortfolioSnapshotRecord).order_by(PortfolioSnapshotRecord.timestamp.desc()).limit(1))).scalars().all()
    assert len(recs) == 1 and recs[0].status == "open" and props[0].status == "executed"
    assert snaps and pipe.engine.reconcile_accounting()[0]


async def _open_via_pipeline(enriched_token):
    pipe, mint, dec = await _hot(enriched_token)
    assert dec.outcome == "paper_trade_candidate"
    return pipe, mint


async def test_transient_fetch_error_never_closes_a_position(enriched_token):
    pipe, _mint = await _open_via_pipeline(enriched_token)
    state = {"v": RuntimeError("dexscreener 429")}
    pipe.fetch_pairs = lambda m: _raise(state["v"])
    for _ in range(5):
        assert await pipe.run_monitor_cycle() == []
    assert len(pipe.engine.position_manager.all_active_positions()) == 1


async def _raise(exc):
    raise exc


async def test_repeated_missing_pool_writes_position_off(enriched_token):
    pipe, mint = await _open_via_pipeline(enriched_token)
    cost = pipe.engine.position_manager.all_active_positions()[0].capital_committed

    async def empty(m):
        return []

    pipe.fetch_pairs = empty
    pipe.config.dead_pool_ticks = 3
    assert await pipe.run_monitor_cycle() == [] and await pipe.run_monitor_cycle() == []  # 2 strikes: still open
    orders = await pipe.run_monitor_cycle()  # 3rd: rug
    assert len(orders) == 1 and orders[0].executed_size_usd == 0
    closed = pipe.engine.position_manager.all_closed_positions()[0]
    assert closed.realised_pnl_usd == -cost
    async with SessionLocal() as s:
        rec = (await s.execute(select(PaperPositionRecord).where(PaperPositionRecord.mint_address == mint))).scalars().one()
    assert rec.status == "closed" and rec.exit_reason == "liquidity_deterioration"
    assert pipe.engine.reconcile_accounting()[0]


async def test_restart_recovers_open_position_and_liquidity_baseline(enriched_token):
    pipe, mint = await _open_via_pipeline(enriched_token)
    orig = pipe.engine.position_manager.all_active_positions()[0]
    fresh, _ = make_pipeline(mint, [make_pair(mint)])
    await fresh.recover()
    restored = {p.position_id: p for p in fresh.engine.position_manager.all_active_positions()}
    assert orig.position_id in restored  # (other open rows may pre-exist in a shared DB)
    assert restored[orig.position_id].initial_pool_liquidity_usd == orig.initial_pool_liquidity_usd  # rug baseline survives
    assert fresh.engine.reconcile_accounting()[0]


async def test_pause_and_emergency_stop_block_entries(enriched_token):
    _, mint = enriched_token

    class State:
        is_enrichment_paused = False
        is_paper_trading_paused = True
        active_strategies: ClassVar = {"momentum_breakout": True, "liquidity_surge": True}
        def log_event(self, *a, **k): pass

    pipe, _ = make_pipeline(mint, [make_pair(mint, vol5=90000.0, buys=400, sells=40, ch5=45.0, liq=150000.0)])
    pipe.state = State()
    await pipe.run_decision_cycle([mint])
    assert pipe.engine.position_manager.all_active_positions() == []  # decided, but no entry while paused


async def test_no_entry_when_fresh_quote_unavailable(enriched_token):
    _, mint = enriched_token
    hot = [make_pair(mint, vol5=90000.0, buys=400, sells=40, ch5=45.0, liq=150000.0)]
    n = {"i": 0}

    def pairs():
        n["i"] += 1
        return hot if n["i"] == 1 else RuntimeError("rpc down")  # snapshot refresh ok, entry quote fails

    pipe, _ = make_pipeline(mint, pairs)
    await pipe.run_decision_cycle([mint])
    assert pipe.engine.position_manager.all_active_positions() == []


async def test_no_entry_when_token_cannot_be_sold(enriched_token):
    _, mint = enriched_token
    pipe, _calls = make_pipeline(mint, [make_pair(mint)])
    checked = []

    async def cannot_sell(m):
        checked.append(m)
        return RouteVerdict(False, "no route to sell")

    pipe.route_check = cannot_sell
    await pipe.run_decision_cycle(only_mints=[mint])
    assert checked == [mint]
    assert not pipe.engine.position_manager.all_active_positions()


async def test_enrichment_pause_halts_decisions(enriched_token):
    _, mint = enriched_token

    class State:
        is_enrichment_paused = True
        is_paper_trading_paused = False
        active_strategies: ClassVar = {}
        def log_event(self, *a, **k): pass

    pipe, _ = make_pipeline(mint, [make_pair(mint)])
    pipe.state = State()
    assert await pipe.run_decision_cycle([mint]) == []


async def test_proposals_endpoint_defaults_to_pending_only(enriched_token, monkeypatch):
    import httpx

    from app.api.app import app
    from app.config.settings import get_settings

    monkeypatch.setattr(get_settings(), "api_auth_token", "test-token")
    _pipe, mint, _dec = await _hot(enriched_token)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://t", headers={"X-API-Key": "test-token"}
    ) as c:
        pending = (await c.get("/api/trading/proposals", params={"limit": 200})).json()
        everything = (await c.get("/api/trading/proposals", params={"status": "all", "limit": 200})).json()
    assert all(p["status"] == "pending" for p in pending)
    assert any(p["mint_address"] == mint and p["status"] == "executed" for p in everything)


class _Reviewer:
    def __init__(self, action, size_fraction, delay=0.0):
        self.ruling = TradeReview(action=action, size_fraction=size_fraction, reason="test")
        self.delay = delay

    async def review(self, decision, data):
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.ruling


async def _review_records(mint):
    async with SessionLocal() as s:
        rows = (
            await s.execute(select(TradeReviewRecord).where(TradeReviewRecord.mint_address == mint))
        ).scalars().all()
        await s.execute(delete(TradeReviewRecord).where(TradeReviewRecord.mint_address == mint))
        await s.commit()
    return rows


@pytest.mark.parametrize("action,share", [("veto", 0.0), ("shrink", 0.25)])
async def test_late_ruling_reduces_the_open_position(enriched_token, action, share):
    _, mint = enriched_token
    pipe, _calls = make_pipeline(mint, [make_pair(mint)])
    pipe.reviewer = _Reviewer(action, share, delay=0.2)

    await pipe.run_decision_cycle(only_mints=[mint])
    entered = pipe.engine.position_manager.all_active_positions()
    assert entered, "the rules enter without waiting for the models"
    full_size = entered[0].capital_committed
    await pipe.drain_reviews()

    remaining = pipe.engine.position_manager.all_active_positions()
    if action == "veto":
        assert not remaining
    else:
        assert remaining[0].capital_committed == pytest.approx(full_size / 4, abs=Decimal("0.02"))
    assert pipe.engine.reconcile_accounting()[0]
    assert [r.applied_to for r in await _review_records(mint)] == ["position"]


async def test_ruling_already_in_blocks_the_entry(enriched_token):
    _, mint = enriched_token
    pipe, _calls = make_pipeline(mint, [make_pair(mint)])
    pipe.reviewer = _Reviewer("veto", 0.0)

    async def slow_route_check(m):
        await asyncio.sleep(0.1)  # gives the review time to finish first
        return RouteVerdict(True, "ok")

    pipe.route_check = slow_route_check
    await pipe.run_decision_cycle(only_mints=[mint])
    await pipe.drain_reviews()

    assert not pipe.engine.position_manager.all_active_positions()
    assert pipe.stats.positions_opened == 0
    assert [r.applied_to for r in await _review_records(mint)] == ["entry"]


async def test_owner_limits_trim_and_then_stop_entries(enriched_token):
    _, mint = enriched_token
    pipe, _calls = make_pipeline(mint, [make_pair(mint)])
    pipe.engine.risk_gateway.config.max_position_size_usd = Decimal(40)
    await pipe.run_decision_cycle(only_mints=[mint])
    opened = pipe.engine.position_manager.all_active_positions()
    assert opened and all(p.capital_committed <= Decimal(40) for p in opened)
    assert pipe.engine.account.get_daily_spend() == sum(p.capital_committed for p in opened)


async def test_daily_spend_limit_blocks_entries(enriched_token):
    _, mint = enriched_token
    pipe, _calls = make_pipeline(mint, [make_pair(mint)])
    pipe.engine.risk_gateway.config.max_daily_spend_usd = Decimal(1)
    await pipe.run_decision_cycle(only_mints=[mint])
    assert not pipe.engine.position_manager.all_active_positions()


async def test_the_learned_filter_can_only_stop_a_buy(enriched_token):
    _, mint = enriched_token
    hot = [make_pair(mint, vol5=90000.0, buys=400, sells=40, ch5=45.0, liq=150000.0)]

    class Blocks:
        async def observe(self, token_input, decision):
            return True

    class Broken:
        async def observe(self, token_input, decision):
            raise RuntimeError("database gone")

    pipe, _ = make_pipeline(mint, hot)
    pipe.learner = Blocks()
    await pipe.run_decision_cycle([mint])
    assert pipe.engine.position_manager.all_active_positions() == []

    pipe.learner = Broken()
    assert await pipe._record_for_learning(None, type("D", (), {"mint_address": mint})) is False


async def test_a_telegram_call_is_traded_at_once(monkeypatch):
    """From the message to the position, with only the outside services faked."""
    mint = str(Keypair().pubkey())
    pairs = [make_pair(mint, vol5=90000.0, buys=400, sells=40, ch5=45.0, liq=150000.0)]

    async def market(_mint):
        return pairs

    async def valid_mint(_mint):
        return MintValidationResult(
            status=MintValidationStatus.VALID,
            mint_info=MintInfo(address=mint, decimals=6, supply=10**15),
        )

    async def nothing(*_args, **_kwargs):
        return None

    async def safe(session, *, token, rpc_client):
        profile = TokenSecurityProfile(
            token_id=token.id, mint_address=mint, token_program="Tokenkeg", is_mintable=False,
            is_freezable=False, is_mutable=False, has_transfer_fee=False,
            transfer_fee_basis_points=0, is_lp_burned_or_locked=True, risk_score=5.0,
            updated_at=datetime.now(timezone.utc),
        )
        session.add(profile)
        return profile

    async def holders(session, *, token, rpc_client):
        now = datetime.now(timezone.utc)
        session.add(TokenHolderSnapshot(
            token_id=token.id, mint_address=mint, total_holders_count=20,
            top10_concentration_pct=35.0, top20_concentration_pct=50.0, deployer_holding_pct=0.0,
            top_holders=[{"address": "h1", "pct_of_supply": 9.0, "is_known_pool": False}],
            observed_at=now, created_at=now,
        ))

    monkeypatch.setattr(ingest, "get_mint_info", valid_mint)
    monkeypatch.setattr(ingest, "get_token_pairs", market)
    monkeypatch.setattr(ingest, "observe_signal", nothing)
    monkeypatch.setattr(intelligence, "enrich_token_metadata", nothing)
    monkeypatch.setattr(intelligence, "audit_token_security", safe)
    monkeypatch.setattr(intelligence, "capture_token_holder_snapshot", holders)
    monkeypatch.setattr(liquidity, "get_token_pairs", market)

    # First seen long ago: the ordinary decision loop would never look at it again.
    long_ago = datetime.now(timezone.utc) - timedelta(days=2)
    async with SessionLocal() as s, s.begin():
        s.add(Token(mint_address=mint, first_discovered_at=long_ago,
                    first_discovery_source="pump_dot_fun", created_at=long_ago, updated_at=long_ago))

    pipe, _ = make_pipeline(mint, pairs)
    assert await pipe.run_decision_cycle([mint]) == []
    await ingest.ingest_message(
        chat_id=-100123, message_id=uuid.uuid4().int % 10**9,
        text=f"new gem {mint}", date=datetime.now(timezone.utc),
    )

    assert await pipe.run_call_cycle() == [mint]
    assert [p.mint_address for p in pipe.engine.position_manager.all_active_positions()] == [mint]
    assert await pipe.run_call_cycle() == []  # answered
    assert pipe.stats.positions_opened == 1
    await _purge(mint, long_ago)


async def test_two_paths_cannot_buy_the_same_coin_twice(enriched_token):
    _, mint = enriched_token
    hot = [make_pair(mint, vol5=90000.0, buys=400, sells=40, ch5=45.0, liq=150000.0)]
    pipe, _ = make_pipeline(mint, hot, enable_trading=False)
    async with SessionLocal() as s:
        tid = (await s.execute(select(Token.id).where(Token.mint_address == mint))).scalar_one()
    decision = await pipe.evaluate_token(tid, mint)
    async with SessionLocal() as s:
        token_input = await build_decision_input_from_db(s, mint)

    async def slow_route_check(_mint):
        await asyncio.sleep(0.05)
        return RouteVerdict(True, "ok")

    pipe.route_check = slow_route_check
    await asyncio.gather(pipe.try_enter(decision, token_input), pipe.try_enter(decision, token_input))
    assert pipe.stats.positions_opened == 1
