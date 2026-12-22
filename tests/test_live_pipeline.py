# ruff: noqa: F811 -- pytest fixtures imported from test_pipeline
"""The pipeline with a venue: same rules and ledger as practice, real fills."""
from decimal import Decimal

from sqlalchemy import select
from test_pipeline import (  # noqa: F401 (fixture)
    enriched_token,
    make_pair,
    make_pipeline,
)

from app.database.models import PaperProposalRecord
from app.database.session import SessionLocal
from app.trading.models import ExecutionResult, OrderSide


class Venue:
    def __init__(self, wallet_usd="1000", *, fills=True, unknown=False):
        self.cash = Decimal(wallet_usd)
        self.fills, self.unknown = fills, unknown
        self.held: dict[str, int] = {}
        self.buys = 0
        self.max_buy = Decimal(1000)
        self.stops: list[bool] = []
        self.sells: list[tuple[str, Decimal]] = []

    async def set_stopped(self, stopped):
        self.stops.append(stopped)

    async def wallet_usd(self):
        return self.cash

    async def max_buy_usd(self):
        return self.max_buy

    async def holdings(self):
        return set(self.held)

    async def token_balance(self, mint):
        return self.held[mint], 6

    def _result(self, side, value, quantity):
        price = value / quantity if quantity else Decimal(0)
        return ExecutionResult(
            success=True, side=side, requested_size_usd=value, executed_size_usd=value,
            executed_quantity=quantity, requested_price=price, executed_price=price,
        )

    def _failure(self, side):
        return ExecutionResult(
            success=False, side=side, requested_size_usd=Decimal(0),
            requested_price=Decimal(0), failure_reason="no", outcome_unknown=self.unknown,
        )

    async def buy(self, mint, size_usd):
        self.buys += 1
        if not self.fills:
            return self._failure(OrderSide.BUY)
        self.cash -= size_usd
        quantity = size_usd / Decimal("0.001")
        self.held[mint] = int(quantity * 10**6)
        return self._result(OrderSide.BUY, size_usd, quantity)

    async def sell(self, mint, fraction):
        self.sells.append((mint, fraction))
        if not self.fills:
            return self._failure(OrderSide.SELL)
        quantity = Decimal(self.held[mint]) / 10**6 * fraction
        value = quantity * Decimal("0.001")
        self.cash += value
        if fraction == 1:
            del self.held[mint]
        return self._result(OrderSide.SELL, value, quantity)


async def _enter(enriched_token, venue):
    """A live pipeline after one decision cycle on a token that qualifies."""
    _, mint = enriched_token
    pair = make_pair(mint, price=0.001, vol5=90000.0, buys=400, sells=40, ch5=45.0, liq=150000.0)
    pipe, _ = make_pipeline(mint, [pair], venue=venue)
    await pipe.run_decision_cycle([mint])
    return pipe, mint


def _positions(pipe, mint):
    return [p for p in pipe.engine.position_manager.all_active_positions() if p.mint_address == mint]


async def _proposal(mint):
    async with SessionLocal() as session:
        return (
            await session.execute(
                select(PaperProposalRecord).where(PaperProposalRecord.mint_address == mint)
            )
        ).scalars().first()


async def test_a_real_entry_and_exit_go_through_the_venue_and_the_ledger(enriched_token):
    venue = Venue("1000")
    pipe, mint = await _enter(enriched_token, venue)

    [position] = _positions(pipe, mint)
    assert position.live and mint in venue.held
    # Sized from the wallet's money, not the practice balance.
    assert pipe.engine.account.starting_capital == Decimal("1000.00")
    assert (await _proposal(mint)).live

    await pipe.close_position_now(position.position_id)
    assert venue.sells == [(mint, Decimal(1))] and not _positions(pipe, mint)
    assert pipe.engine.reconcile_accounting()[0]


async def test_a_real_buy_is_trimmed_to_what_the_signer_accepts(enriched_token):
    venue = Venue("1000")
    venue.max_buy = Decimal("7.50")
    pipe, mint = await _enter(enriched_token, venue)

    [position] = _positions(pipe, mint)
    assert position.capital_committed == Decimal("7.50")
    await pipe.close_position_now(position.position_id)


async def test_a_small_real_wallet_still_trades_in_small_sizes(enriched_token):
    venue = Venue("100")
    venue.max_buy = Decimal("9.90")
    pipe, mint = await _enter(enriched_token, venue)

    [position] = _positions(pipe, mint)
    assert Decimal(2) <= position.capital_committed <= Decimal("9.90")
    await pipe.close_position_now(position.position_id)


async def test_a_failed_buy_gives_the_money_back(enriched_token):
    pipe, mint = await _enter(enriched_token, Venue("1000", fills=False))

    assert not _positions(pipe, mint)
    assert pipe.engine.account.reserved_capital == 0
    assert (await _proposal(mint)).status == "failed"


async def test_a_failed_sell_keeps_the_position(enriched_token):
    venue = Venue()
    pipe, mint = await _enter(enriched_token, venue)
    venue.fills = False

    [position] = _positions(pipe, mint)
    assert await pipe.close_position_now(position.position_id) is None
    assert _positions(pipe, mint)


async def test_a_restart_finds_a_buy_whose_outcome_was_never_recorded(enriched_token):
    venue = Venue(fills=False, unknown=True)
    pipe, mint = await _enter(enriched_token, venue)
    assert (await _proposal(mint)).status == "submitted" and not _positions(pipe, mint)
    assert venue.buys == 1  # no second strategy tries while the first may still land

    venue.held[mint] = 5_000_000_000  # it had landed after all
    restarted, _ = make_pipeline(mint, [make_pair(mint)], venue=venue)
    await restarted.recover()

    [position] = _positions(restarted, mint)
    assert position.quantity == Decimal(5000)
    assert (await _proposal(mint)).status == "executed"


async def test_a_restart_closes_what_is_no_longer_in_the_wallet(enriched_token):
    venue = Venue()
    _, mint = await _enter(enriched_token, venue)
    venue.held.clear()

    restarted, _ = make_pipeline(mint, [make_pair(mint)], venue=venue)
    await restarted.recover()
    assert not _positions(restarted, mint)


async def test_practice_mode_never_loads_real_positions(enriched_token):
    venue = Venue()
    pipe, mint = await _enter(enriched_token, venue)

    practice, _ = make_pipeline(mint, [make_pair(mint)])
    await practice.recover()
    assert not _positions(practice, mint)
    # Leave nothing open for other tests' restarts to find.
    for position in _positions(pipe, mint):
        await pipe.close_position_now(position.position_id)


async def test_kill_switch_drill(enriched_token):
    """Stop: the signer is told, nothing is bought, and an open trade can still be sold."""
    venue = Venue("1000")
    pipe, mint = await _enter(enriched_token, venue)
    [position] = _positions(pipe, mint)
    await pipe.run_monitor_cycle()
    assert venue.stops == [False]

    pipe.engine.trigger_emergency_stop("drill")
    await pipe.run_monitor_cycle()
    await pipe.run_monitor_cycle()
    assert venue.stops == [False, True]  # told once

    assert await pipe.close_position_now(position.position_id) is not None
    assert _positions(pipe, mint) == []

    pipe.engine.reset_emergency_stop()
    await pipe.run_monitor_cycle()
    assert venue.stops == [False, True, False]
