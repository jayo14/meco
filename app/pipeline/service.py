"""
Autonomous pipeline for Meco: the loop that actually *drives* the system.

    enriched token -> specialist agent investigation -> decision engine -> (strategy proposals
    -> pre-trade risk gateway -> simulated execution) -> position monitoring -> exits

Everything here is simulation. There is no wallet, no signing and no live-trading path.

Design rules
------------
* Prices and liquidity used for a paper entry/exit always come from a *fresh* market fetch. If the
  fetch fails, the action is skipped. We never trade on stale or invented numbers.
* A transient fetch failure never closes a position. Only repeated "no pool at all" answers are
  treated as a dead pool (rug), and then the position is written off at zero.
* Every decision, proposal, position and order is persisted so a restart loses nothing.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm.client import LLMClient
from app.agents.llm.models import LLMConfig
from app.agents.models import TokenInvestigationRequest
from app.agents.orchestrator import AgentOrchestrator
from app.agents.review import TradeReview, TradeReviewer
from app.database.models import (
    DiscoveryEvent,
    EnrichmentTask,
    Token,
    TokenDecisionRecord,
    TradeReviewRecord,
)
from app.decision.bridge import build_decision_input_from_db
from app.decision.engine import DecisionEngine
from app.decision.models import DecisionOutcome, TokenDecisionInput, TokenDecisionResult
from app.intelligence.lifecycle import TokenLifecycleState
from app.intelligence.liquidity import capture_token_liquidity_snapshot
from app.intelligence.orchestrator import enrich_token
from app.learning.service import Learner
from app.market.dexscreener import MarketPair, get_token_pairs
from app.market.snapshot import select_primary_pair
from app.trading.accounting import quantize_usd
from app.trading.engine import PaperTradingEngine
from app.trading.live import LiveVenue
from app.trading.models import (
    ExecutionResult,
    ExitReason,
    OrderSide,
    PaperOrder,
    PaperPosition,
    ProposalStatus,
    TradeProposal,
)
from app.trading.persistence import PersistenceManager
from app.trading.route_check import RouteVerdict

logger = logging.getLogger("meco.pipeline")

SELL_RETRY_SECONDS = 30.0
# Practice assumes a large account. A real wallet starts small; below this, fees dominate.
LIVE_MIN_TRADE_USD = Decimal(2)
# A call older than this is no longer worth acting on.
CALL_MAX_AGE = timedelta(minutes=5)
# A called coin that cannot be judged yet (often: no pool so far) is tried again after this.
CALL_RETRY_SECONDS = 15.0

PairsFetcher = Callable[[str], Awaitable[list[MarketPair]]]
RouteCheck = Callable[[str], Awaitable[RouteVerdict]]

# Lifecycle states in which a token has a live pool worth deciding on.
_DECIDABLE_STATES = (
    TokenLifecycleState.LIQUIDITY_DETECTED.value,
    TokenLifecycleState.TRADING_ACTIVE.value,
)


@dataclass
class PipelineConfig:
    decision_interval: float = 10.0
    call_interval: float = 1.0
    monitor_interval: float = 2.0
    snapshot_interval: float = 300.0
    batch_size: int = 5
    max_token_age_seconds: int = 6 * 3600
    investigation_timeout: float = 60.0
    # Refresh the stored market snapshot if it is older than this before deciding.
    snapshot_max_age_seconds: float = 45.0
    # Consecutive "this token has no pool at all" answers before a position is written off.
    dead_pool_ticks: int = 20  # about 40s at the default monitor interval
    enable_trading: bool = True
    strategies: tuple[str, ...] = ("momentum_breakout", "liquidity_surge")


@dataclass
class PipelineStats:
    """Real counters exposed on the dashboard (replaces the old hard-coded numbers)."""

    cycles: int = 0
    tokens_evaluated: int = 0
    decisions_by_outcome: dict[str, int] = field(default_factory=dict)
    proposals_created: int = 0
    positions_opened: int = 0
    positions_closed: int = 0
    last_cycle_at: datetime | None = None
    last_monitor_at: datetime | None = None
    last_error: str | None = None
    last_error_at: datetime | None = None


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        d = Decimal(str(value))
    except Exception:
        return None
    return d if d.is_finite() else None


class TradingPipeline:
    """Owns the investigate -> decide -> paper-trade -> monitor loops."""

    def __init__(
        self,
        session_factory: Callable[[], AsyncSession],
        engine: PaperTradingEngine,
        *,
        state: Any | None = None,
        decision_engine: DecisionEngine | None = None,
        agent_orchestrator: AgentOrchestrator | None = None,
        pairs_fetcher: PairsFetcher = get_token_pairs,
        config: PipelineConfig | None = None,
        route_check: RouteCheck | None = None,
        reviewer: TradeReviewer | None = None,
        venue: LiveVenue | None = None,
        learner: Learner | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.engine = engine
        self.state = state  # MecoSystemState (pause flags, active strategies, event log)
        self.decision_engine = decision_engine or DecisionEngine()
        # Fast path: rules only. A model must never sit between a signal and an order.
        self.agents = agent_orchestrator or AgentOrchestrator(
            llm_client=LLMClient(LLMConfig(provider="none"))
        )
        self.reviewer = reviewer
        self.learner = learner
        # With a venue, orders are real; without one they are simulated by the engine.
        self.venue = venue
        engine.live = venue is not None
        if venue is not None:
            engine.sizer.config.min_position_size_usd = LIVE_MIN_TRADE_USD
        self._signer_stopped: bool | None = None  # as last told to the signer
        self._in_flight = 0  # real swaps whose outcome is not yet in the ledger
        self._selling: set[str] = set()
        self._retry_sell_at: dict[str, float] = {}
        self._retry_call_at: dict[str, float] = {}
        self._entry_lock = asyncio.Lock()  # one buy at a time, so limits see the one before
        self._reviews: set[asyncio.Task] = set()
        self.notify: Callable[[str], None] = lambda _text: None  # trade reports (Telegram)
        self._ruled_at_entry: set[str] = set()  # decision ids
        self.fetch_pairs = pairs_fetcher
        self.route_check = route_check
        self.config = config or PipelineConfig()
        self.stats = PipelineStats()
        self._tasks: list[asyncio.Task] = []
        self._running = False
        self._dead_pool_counts: dict[str, int] = {}
        self._persist_lock = asyncio.Lock()

    # ------------------------------------------------------------------ lifecycle

    async def recover(self) -> None:
        """Restore paper-trading state and clean up investigations orphaned by a crash."""
        async with self.session_factory() as session:
            restored = await PersistenceManager.recover_engine_state(session, self.engine)
            logger.info("Pipeline recovery: %d open paper positions restored.", restored)
        async with self.session_factory() as session:
            await self.agents.recover_in_progress_investigations(session)
        if self.venue is not None:
            await self._reconcile_with_chain()

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        await self.recover()
        self._tasks = [
            asyncio.create_task(self._loop(self.run_call_cycle, self.config.call_interval, "calls")),
            asyncio.create_task(self._loop(self.run_decision_cycle, self.config.decision_interval, "decision")),
            asyncio.create_task(self._loop(self.run_monitor_cycle, self.config.monitor_interval, "monitor")),
            asyncio.create_task(self._loop(self.snapshot_portfolio, self.config.snapshot_interval, "snapshot")),
        ]
        if self.learner is not None:
            self._tasks += [
                asyncio.create_task(self._loop(self.learner.track, 30.0, "outcomes")),
                asyncio.create_task(self._loop(self.learner.refresh, 900.0, "training")),
            ]
        logger.info(
            "Trading pipeline started (trading=%s, strategies=%s).",
            self.config.enable_trading,
            ",".join(self.config.strategies),
        )

    async def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks = []
        for review in list(self._reviews):
            review.cancel()
        await asyncio.gather(*self._reviews, return_exceptions=True)
        try:
            await self.snapshot_portfolio()  # final ledger checkpoint
        except Exception:
            logger.exception("Final portfolio snapshot failed")
        logger.info("Trading pipeline stopped.")

    async def _loop(self, fn: Callable[[], Awaitable[Any]], interval: float, name: str) -> None:
        while self._running:
            try:
                await fn()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._record_error(f"{name} loop: {exc}")
                logger.exception("Pipeline %s loop error", name)
            await asyncio.sleep(interval)

    def _record_error(self, message: str) -> None:
        self.stats.last_error = message
        self.stats.last_error_at = datetime.now(timezone.utc)
        if self.state is not None:
            self.state.log_event("ERROR", message)

    def _log(self, level: str, message: str) -> None:
        if self.state is not None:
            self.state.log_event(level, message)

    def _enrichment_paused(self) -> bool:
        return bool(self.state and self.state.is_enrichment_paused)

    def _trading_paused(self) -> bool:
        return bool(self.state and self.state.is_paper_trading_paused)

    def _enabled_strategies(self) -> list[str]:
        out = []
        for sid in self.config.strategies:
            if self.state is not None and not self.state.active_strategies.get(sid, True):
                continue
            out.append(sid)
        return out

    # ------------------------------------------------------------------ decision cycle

    async def select_candidates(
        self, session: AsyncSession, now: datetime, only_mints: Collection[str] | None = None
    ) -> list[Token]:
        """Enriched, liquid, recent tokens with no still-valid decision."""
        oldest = now - timedelta(seconds=self.config.max_token_age_seconds)
        has_valid_decision = (
            select(TokenDecisionRecord.id)
            .where(
                TokenDecisionRecord.mint_address == Token.mint_address,
                TokenDecisionRecord.expiration_time > now,
            )
            .exists()
        )
        stmt = (
            select(Token)
            .where(
                Token.last_enriched_at.is_not(None),
                Token.lifecycle_state.in_(_DECIDABLE_STATES),
                Token.first_discovered_at >= oldest,
                ~has_valid_decision,
            )
            .order_by(Token.last_enriched_at.desc())
            .limit(self.config.batch_size)
        )
        if only_mints is not None:
            stmt = stmt.where(Token.mint_address.in_(list(only_mints)))
        return list((await session.execute(stmt)).scalars().all())

    async def run_decision_cycle(self, only_mints: Collection[str] | None = None) -> list[str]:
        """One pass: evaluate up to `batch_size` candidate tokens (optionally restricted). Returns evaluated mints."""
        now = datetime.now(timezone.utc)
        self.stats.cycles += 1
        self.stats.last_cycle_at = now
        if self._enrichment_paused():
            return []

        async with self.session_factory() as session:
            candidates = await self.select_candidates(session, now, only_mints)
            mints = [(t.id, t.mint_address) for t in candidates]

        evaluated: list[str] = []
        for token_id, mint in mints:
            try:
                await self.evaluate_token(token_id, mint)
                evaluated.append(mint)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._record_error(f"evaluating {mint[:10]}…: {exc}")
                logger.exception("Evaluation failed for %s", mint)
        return evaluated

    async def run_call_cycle(self) -> list[str]:
        """
        A coin someone just called jumps the queue, however old it is or recently judged.
        Calls are read from the database because the channel reader is a separate process.
        """
        if self._enrichment_paused():
            return []
        answered = (
            select(TokenDecisionRecord.id)
            .where(
                TokenDecisionRecord.mint_address == DiscoveryEvent.mint_address,
                TokenDecisionRecord.decision_timestamp >= DiscoveryEvent.received_at,
            )
            .exists()
        )
        stmt = (
            select(Token.id, Token.mint_address)
            .join(DiscoveryEvent, DiscoveryEvent.token_id == Token.id)
            .where(
                DiscoveryEvent.source == "telegram",
                DiscoveryEvent.event_type == "signal_call",
                DiscoveryEvent.received_at >= datetime.now(timezone.utc) - CALL_MAX_AGE,
                ~answered,
            )
            .distinct()
        )
        async with self.session_factory() as session:
            waiting = (await session.execute(stmt)).all()

        evaluated: list[str] = []
        for token_id, mint in waiting:
            if time.monotonic() < self._retry_call_at.get(mint, 0.0):
                continue
            self._retry_call_at[mint] = time.monotonic() + CALL_RETRY_SECONDS
            try:
                async with self.session_factory() as session, session.begin():
                    token = await session.get(Token, token_id)
                    await enrich_token(session, token)
                    tradable = token.lifecycle_state in _DECIDABLE_STATES
                if tradable:
                    await self.evaluate_token(token_id, mint)
                    evaluated.append(mint)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._record_error(f"call for {mint[:10]}…: {exc}")
                logger.exception("Could not act on the call for %s", mint)
        return evaluated

    async def evaluate_token(self, token_id: int, mint: str) -> TokenDecisionResult | None:
        """Investigate, decide, persist the decision, and (if warranted) paper-trade."""
        # 0. Make sure the stored market snapshot is fresh enough to decide on.
        async with self.session_factory() as session, session.begin():
            token = await session.get(Token, token_id)
            if token is None:
                return None
            await self._refresh_snapshot_if_stale(session, token)

        # 1. Specialist agent investigation (persists its own records)
        async with self.session_factory() as session:
            package = await self.agents.investigate_token(
                session,
                TokenInvestigationRequest(
                    mint_address=mint,
                    trigger="pipeline",
                    timeout_seconds=self.config.investigation_timeout,
                    force_refresh=True,
                ),
            )

        # 2. Build decision input from persisted evidence and evaluate deterministically
        async with self.session_factory() as session:
            token_input = await build_decision_input_from_db(
                session, mint, investigation_id=package.investigation_id
            )
            decision = self.decision_engine.evaluate(token_input)
            await self._persist_decision(session, decision, package.investigation_id)

        self.stats.tokens_evaluated += 1
        key = decision.outcome.value
        self.stats.decisions_by_outcome[key] = self.stats.decisions_by_outcome.get(key, 0) + 1
        self._log("INFO", f"Decision {key} for {mint[:10]}… (confidence {decision.confidence:.2f})")

        blocked = await self._record_for_learning(token_input, decision)

        # 3. Paper trade only on a candidate outcome
        if blocked:
            self._log("INFO", f"Skipped {mint[:10]}…: calls like this have lost money.")
        elif (
            decision.outcome == DecisionOutcome.PAPER_TRADE_CANDIDATE
            and self.config.enable_trading
            and not self._trading_paused()
        ):
            await self._enter_with_review(decision, token_input)
        return decision

    async def _record_for_learning(
        self, token_input: TokenDecisionInput, decision: TokenDecisionResult
    ) -> bool:
        """True if the learned filter blocks this buy. A fault here never stops trading."""
        if self.learner is None:
            return False
        try:
            return await self.learner.observe(token_input, decision)
        except Exception as exc:
            self._record_error(f"learning from {decision.mint_address[:10]}…: {exc}")
            logger.exception("Could not record %s for learning", decision.mint_address)
            return False

    async def _mirror_stop(self) -> None:
        """
        Stop, wherever it came from, also stops the signer buying. It still sells. A failed call
        is retried on the next tick.
        """
        if self.venue is None:
            return
        stopped = self.engine.risk_gateway.is_emergency_stop_active
        if stopped != self._signer_stopped:
            await self.venue.set_stopped(stopped)
            self._signer_stopped = stopped

    # ------------------------------------------------------------------ slow path

    async def _enter_with_review(
        self, decision: TokenDecisionResult, token_input: TokenDecisionInput
    ) -> None:
        """Enter on the rules; the models review alongside and may only block or reduce."""
        if self.reviewer is None:
            await self.try_enter(decision, token_input)
            return
        review = asyncio.create_task(self.reviewer.review(decision, token_input))
        opened = await self.try_enter(decision, token_input, review)
        follow_up = asyncio.create_task(self._follow_up(review, decision, opened))
        self._reviews.add(follow_up)
        follow_up.add_done_callback(self._reviews.discard)

    async def drain_reviews(self) -> None:
        """Wait for outstanding reviews to finish and be applied."""
        await asyncio.gather(*self._reviews, return_exceptions=True)

    async def _follow_up(
        self,
        review: asyncio.Task,
        decision: TokenDecisionResult,
        opened: list[PaperPosition],
    ) -> None:
        try:
            ruling: TradeReview | None = await review
            if ruling is None:
                return
            mint = decision.mint_address
            applied_to = "none"
            if decision.decision_id in self._ruled_at_entry:
                self._ruled_at_entry.discard(decision.decision_id)
                applied_to = "entry"
            elif ruling.action != "proceed":
                veto = ruling.action == "veto"
                reason = ExitReason.REVIEW_VETO if veto else ExitReason.REVIEW_SHRINK
                fraction = Decimal(1) - Decimal(str(ruling.size_fraction))
                for position in opened:
                    if await self._sell(position.position_id, reason, fraction):
                        applied_to = "position"
            async with self.session_factory() as session, session.begin():
                session.add(
                    TradeReviewRecord(
                        decision_id=decision.decision_id,
                        mint_address=mint,
                        action=ruling.action,
                        size_fraction=ruling.size_fraction,
                        reason=ruling.reason,
                        opinions=ruling.opinions,
                        model=ruling.model,
                        tokens_used=ruling.tokens_used,
                        applied_to=applied_to,
                    )
                )
            self._log("INFO", f"Review of {mint[:10]}…: {ruling.action} ({ruling.reason[:120]})")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._record_error(f"review of {decision.mint_address[:10]}…: {exc}")
            logger.exception("Trade review failed for %s", decision.mint_address)

    async def _refresh_snapshot_if_stale(self, session: AsyncSession, token: Token) -> None:
        from app.database.models import TokenMarketSnapshot

        latest = (
            await session.execute(
                select(TokenMarketSnapshot.observed_at)
                .where(TokenMarketSnapshot.token_id == token.id)
                .order_by(TokenMarketSnapshot.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if latest is not None and latest.tzinfo is None:
            latest = latest.replace(tzinfo=timezone.utc)
        if latest is not None and (now - latest).total_seconds() <= self.config.snapshot_max_age_seconds:
            return
        try:
            pairs = await self.fetch_pairs(token.mint_address)
        except Exception as exc:
            logger.warning("Snapshot refresh failed for %s: %s", token.mint_address, exc)
            return
        await capture_token_liquidity_snapshot(session, token=token, pairs_override=pairs)

    async def _persist_decision(
        self, session: AsyncSession, decision: TokenDecisionResult, investigation_id: str | None
    ) -> None:
        session.add(
            TokenDecisionRecord(
                id=decision.decision_id,
                token_id=decision.token_id,
                mint_address=decision.mint_address,
                investigation_id=investigation_id,
                outcome=decision.outcome.value,
                reasoning_summary=decision.reasoning_summary,
                dimension_scores=decision.dimension_scores.model_dump(mode="json"),
                hard_risk_violations=[h.model_dump(mode="json") for h in decision.hard_risk_violations],
                supporting_evidence=[e.model_dump(mode="json") for e in decision.supporting_evidence],
                contradictory_evidence=[e.model_dump(mode="json") for e in decision.contradictory_evidence],
                risk_factors=decision.risk_factors,
                missing_information=decision.missing_information,
                confidence=decision.confidence,
                decision_timestamp=decision.decision_timestamp,
                expiration_time=decision.expiration_time,
                engine_version=decision.engine_version,
                scoring_config_version=decision.scoring_config_version,
                explanation=decision.explain().model_dump(mode="json"),
                is_active=True,
            )
        )
        await session.commit()

    # ------------------------------------------------------------------ paper entry

    def _has_open_position(self, mint: str) -> bool:
        return any(p.mint_address == mint for p in self.engine.position_manager.all_active_positions())

    async def try_enter(
        self,
        decision: TokenDecisionResult,
        token_input: TokenDecisionInput,
        review: asyncio.Task | None = None,
    ) -> list[PaperPosition]:
        async with self._entry_lock:
            return await self._try_enter(decision, token_input, review)

    async def _try_enter(
        self,
        decision: TokenDecisionResult,
        token_input: TokenDecisionInput,
        review: asyncio.Task | None,
    ) -> list[PaperPosition]:
        mint = decision.mint_address
        if self._has_open_position(mint):
            return []

        # Fresh quote or no trade.
        try:
            pairs = await self.fetch_pairs(mint)
        except Exception as exc:
            self._log("WARNING", f"Skipped entry on {mint[:10]}…: price fetch failed ({exc})")
            return []
        primary = select_primary_pair(pairs)
        price = _to_decimal(primary.price_usd) if primary else None
        liquidity = _to_decimal(primary.liquidity_usd) if primary else None
        if primary is None or not price or price <= 0 or not liquidity or liquidity <= 0:
            self._log("WARNING", f"Skipped entry on {mint[:10]}…: no tradable pool at execution time")
            return []

        if self.route_check is not None:
            verdict = await self.route_check(mint)
            if not verdict.ok:
                self._log("WARNING", f"Skipped entry on {mint[:10]}…: {verdict.reason}")
                return []

        # A ruling that is already in applies before any money moves.
        size_share = Decimal(1)
        if review is not None and review.done() and review.exception() is None:
            ruling = review.result()
            if ruling is not None and ruling.action != "proceed":
                self._ruled_at_entry.add(decision.decision_id)
                if ruling.action == "veto":
                    return []
                size_share = Decimal(str(ruling.size_fraction))

        opened: list[PaperPosition] = []
        now = datetime.now(timezone.utc)
        for strategy_id in self._enabled_strategies():
            if self._has_open_position(mint):
                break  # one position per token across strategies
            proposal = self.engine.process_decision(
                decision=decision, token_input=token_input, strategy_id=strategy_id, as_of=now
            )
            if proposal is None:
                continue
            self.stats.proposals_created += 1
            proposal.proposed_position_size_usd = quantize_usd(
                proposal.proposed_position_size_usd * size_share
            )
            async with self.session_factory() as session:
                await PersistenceManager.save_proposal(session, proposal)

            if proposal.status != ProposalStatus.PENDING:
                continue

            if self.venue is None:
                position = self.engine.execute_proposal(
                    proposal_id=proposal.proposal_id,
                    pool_liquidity_usd=liquidity,
                    displayed_spot_price=price,
                    dex_id=primary.dex_id or "raydium",
                    as_of=datetime.now(timezone.utc),
                )
            else:
                position = await self._enter_live(proposal, liquidity)
            async with self.session_factory() as session:
                await PersistenceManager.save_proposal(session, proposal)  # final status
                if position is not None:
                    await PersistenceManager.save_position(session, position)
            if position is not None:
                opened.append(position)
                self.stats.positions_opened += 1
                self._log(
                    "INFO",
                    f"{self._mode} ENTRY {strategy_id} {mint[:10]}… "
                    f"${position.capital_committed} @ {position.entry_price}",
                )
            if self.venue is not None and proposal.status != ProposalStatus.REJECTED:
                break  # one real buy attempt per signal: its outcome may still be on the way
        if opened:
            await self.snapshot_portfolio()
        for position in opened:
            self.notify(f"{self._mode} BUY ${position.capital_committed} of {position.mint_address}")
        return opened

    async def _enter_live(
        self, proposal: TradeProposal, liquidity: Decimal
    ) -> PaperPosition | None:
        await self._sync_cash()
        proposal.proposed_position_size_usd = min(
            proposal.proposed_position_size_usd, await self.venue.max_buy_usd()
        )
        now = datetime.now(timezone.utc)
        if proposal.proposed_position_size_usd < LIVE_MIN_TRADE_USD:
            self._log("WARNING", "Skipped a buy: the wallet or its limits leave too little to trade.")
            return None
        if self.engine.approve_entry(proposal.proposal_id, liquidity, now) is None:
            return None
        # Saved before anything is sent, so a crash cannot lose track of the money.
        proposal.status = ProposalStatus.SUBMITTED
        async with self.session_factory() as session:
            await PersistenceManager.save_proposal(session, proposal)
        self._in_flight += 1
        try:
            fill = await self.venue.buy(proposal.mint_address, proposal.proposed_position_size_usd)
            position = self.engine.settle_entry(proposal, fill, liquidity, datetime.now(timezone.utc))
        finally:
            self._in_flight -= 1
        if fill.outcome_unknown:
            # Left as submitted: the next start checks the chain for it.
            proposal.status = ProposalStatus.SUBMITTED
            self.notify(
                f"A real buy of {proposal.mint_address} was sent but its result is unknown. "
                "Restart Miko to check the wallet."
            )
        if position is None:
            self._log("WARNING", f"Buy failed for {proposal.mint_address[:10]}…: {fill.failure_reason}")
        return position

    async def _sync_cash(self) -> None:
        """Match the ledger's cash to the wallet, when no swap is half recorded."""
        if self.venue is None or self._in_flight:
            return
        value = await self.venue.wallet_usd()
        if not self._in_flight:
            self.engine.account.sync_cash(value)

    async def _reconcile_with_chain(self) -> None:
        """After a restart the wallet is the truth: correct the database to match it."""
        held = await self.venue.holdings()
        positions = self.engine.position_manager.all_active_positions()
        for position in positions:
            if position.mint_address in held:
                continue
            self._log("CRITICAL", f"{position.mint_address[:10]}… is no longer in the wallet.")
            await self._record_write_off(position.position_id)

        async with self.session_factory() as session:
            submitted = await PersistenceManager.submitted_proposals(session)
        known = {p.mint_address for p in positions}
        for proposal in submitted:
            arrived = proposal.mint_address in held - known
            position = None
            if arrived:
                units, decimals = await self.venue.token_balance(proposal.mint_address)
                position = self.engine.adopt_position(
                    proposal, Decimal(units) / Decimal(10) ** decimals
                )
                known.add(proposal.mint_address)
                self._log("WARNING", f"Recovered an unrecorded buy of {proposal.mint_address[:10]}…")
            proposal.status = ProposalStatus.EXECUTED if arrived else ProposalStatus.FAILED
            async with self.session_factory() as session:
                await PersistenceManager.save_proposal(session, proposal)
                if position is not None:
                    await PersistenceManager.save_position(session, position)
        for mint in held - known:
            self._log("CRITICAL", f"The wallet holds {mint} with no record of it.")

    async def _record_write_off(self, position_id: str) -> None:
        fill = ExecutionResult(
            success=True,
            side=OrderSide.SELL,
            requested_size_usd=Decimal(0),
            requested_price=Decimal(0),
        )
        result = self.engine.record_sale(position_id, fill, Decimal(1), ExitReason.MISSING_FROM_WALLET)
        if result is None:
            return
        position, order = result
        async with self.session_factory() as session:
            await PersistenceManager.save_position(session, position)
            await PersistenceManager.save_order(session, order)

    # ------------------------------------------------------------------ monitoring

    async def run_monitor_cycle(self) -> list[PaperOrder]:
        """Mark open positions to market and execute any triggered exits."""
        await self._mirror_stop()
        positions = self.engine.position_manager.all_active_positions()
        if not positions:
            self.stats.last_monitor_at = datetime.now(timezone.utc)
            return []

        mint_set = sorted({p.mint_address for p in positions})
        prices: dict[str, Decimal] = {}
        liquidities: dict[str, Decimal] = {}
        # Concurrently, so one slow answer does not delay every other position's exit.
        results = await asyncio.gather(
            *(self.fetch_pairs(mint) for mint in mint_set), return_exceptions=True
        )
        for mint, pairs in zip(mint_set, results, strict=True):
            if isinstance(pairs, BaseException):
                # Transient failure: keep last mark, do NOT treat as a rug.
                logger.warning("Monitor fetch failed for %s: %s", mint, pairs)
                continue
            primary = select_primary_pair(pairs)
            price = _to_decimal(primary.price_usd) if primary else None
            liq = _to_decimal(primary.liquidity_usd) if primary else None
            if primary is None or not price or price <= 0:
                n = self._dead_pool_counts.get(mint, 0) + 1
                self._dead_pool_counts[mint] = n
                if n >= self.config.dead_pool_ticks:
                    prices[mint] = Decimal(0)
                    liquidities[mint] = Decimal(0)
                    self._log("CRITICAL", f"No pool found for {mint[:10]}… x{n}: treating position as rugged.")
                continue
            self._dead_pool_counts.pop(mint, None)
            prices[mint] = price
            liquidities[mint] = liq or Decimal(0)

        risk_flags = await self._risk_flags(mint_set)
        if self.venue is not None:
            return await self._run_live_exits(prices, liquidities, risk_flags)
        before_open = {p.position_id for p in positions}
        orders = self.engine.evaluate_market_tick(
            mark_prices=prices,
            pool_liquidities=liquidities,
            risk_flags=risk_flags,
        )

        # Persist every position that was touched (marks, partial exits, closes).
        by_id = {p.position_id: p for p in positions}
        async with self.session_factory() as session:
            for pos in by_id.values():
                await PersistenceManager.save_position(session, pos)
            for order in orders:
                self._report_sale(order)
                await PersistenceManager.save_order(session, order)
        closed_now = [
            p for p in by_id.values() if p.position_id in before_open and p.status.value == "closed"
        ]
        for p in closed_now:
            self.stats.positions_closed += 1
            self._log(
                "INFO",
                f"PAPER EXIT {p.mint_address[:10]}… reason={p.exit_reason.value if p.exit_reason else '?'} "
                f"pnl=${p.realised_pnl_usd}",
            )
        if orders:
            await self.snapshot_portfolio()
        self.stats.last_monitor_at = datetime.now(timezone.utc)
        return orders

    async def _run_live_exits(
        self,
        prices: dict[str, Decimal],
        liquidities: dict[str, Decimal],
        risk_flags: dict[str, bool],
    ) -> list[PaperOrder]:
        due = self.engine.position_manager.due_exits(prices, liquidities, risk_flags)
        sold = await asyncio.gather(
            *(
                self._sell(position.position_id, signal.reason, signal.fraction)
                for position, signal, _, _ in due
            )
        )
        async with self.session_factory() as session:  # keep the marks and peaks
            for position in self.engine.position_manager.all_active_positions():
                await PersistenceManager.save_position(session, position)
        self.stats.last_monitor_at = datetime.now(timezone.utc)
        return [result[1] for result in sold if result is not None]

    async def _risk_flags(self, mints: list[str]) -> dict[str, bool]:
        async with self.session_factory() as session:
            rows = (
                await session.execute(
                    select(Token.mint_address, Token.lifecycle_state).where(Token.mint_address.in_(mints))
                )
            ).all()
        return {m: state == TokenLifecycleState.SUSPICIOUS.value for m, state in rows}

    # ------------------------------------------------------------------ ledger

    async def snapshot_portfolio(self) -> None:
        try:
            await self._sync_cash()
        except Exception as exc:
            logger.warning("Could not read the wallet balance: %s", type(exc).__name__)
        async with self._persist_lock:
            snap = self.engine.get_portfolio_snapshot()
            async with self.session_factory() as session:
                await PersistenceManager.save_portfolio_snapshot(session, snap)
        ok, msg = self.engine.reconcile_accounting()
        if not ok:
            self._record_error(f"Accounting reconciliation FAILED: {msg}")

    # ------------------------------------------------------------------ operator actions

    async def investigate_now(self, mint: str) -> TokenDecisionResult | None:
        """On-demand investigation + decision for a specific known token (dashboard button)."""
        async with self.session_factory() as session:
            token = (
                await session.execute(select(Token).where(Token.mint_address == mint))
            ).scalar_one_or_none()
        if token is None:
            return None
        return await self.evaluate_token(token.id, mint)

    @property
    def _mode(self) -> str:
        return "Practice" if self.venue is None else "REAL"

    def _report_sale(self, order: PaperOrder) -> None:
        reason = str((order.details or {}).get("reason", "exit")).replace("_", " ")
        self.notify(
            f"{self._mode} SELL ({reason}) ${order.executed_size_usd} of {order.mint_address}"
        )

    async def close_position_now(self, position_id: str) -> tuple[PaperPosition, PaperOrder] | None:
        """Operator manual exit."""
        return await self._sell(position_id, ExitReason.MANUAL_EXIT)

    async def _sell(
        self, position_id: str, reason: ExitReason, fraction: Decimal = Decimal(1)
    ) -> tuple[PaperPosition, PaperOrder] | None:
        """Sell at a fresh mark; ledger and DB are updated consistently."""
        pos = self.engine.position_manager.open_positions.get(position_id)
        if pos is None:
            return None
        if self.venue is not None:
            result = await self._sell_live(pos, reason, fraction)
        else:
            price: Decimal = pos.current_mark_price
            liq: Decimal | None = None
            try:
                primary = select_primary_pair(await self.fetch_pairs(pos.mint_address))
                if primary is not None:
                    price = _to_decimal(primary.price_usd) or price
                    liq = _to_decimal(primary.liquidity_usd)
            except Exception as exc:
                logger.warning("Selling at last mark (fetch failed): %s", exc)
            result = self.engine.sell_position(
                position_id, price, liq, fraction=fraction, reason=reason
            )
        if result is None:
            return None
        position, order = result
        self._report_sale(order)
        async with self.session_factory() as session:
            await PersistenceManager.save_position(session, position)
            await PersistenceManager.save_order(session, order)
        if position.status.value == "closed":
            self.stats.positions_closed += 1
        await self.snapshot_portfolio()
        return result

    async def _sell_live(
        self, position: PaperPosition, reason: ExitReason, fraction: Decimal
    ) -> tuple[PaperPosition, PaperOrder] | None:
        """One swap per position at a time; a failed sale is retried, never written off."""
        key = position.position_id
        automatic = reason is not ExitReason.MANUAL_EXIT
        if key in self._selling or (automatic and time.monotonic() < self._retry_sell_at.get(key, 0)):
            return None
        self._selling.add(key)
        self._in_flight += 1
        try:
            fill = await self.venue.sell(position.mint_address, fraction)
            if not fill.success:
                self._retry_sell_at[key] = time.monotonic() + SELL_RETRY_SECONDS
                self._log(
                    "CRITICAL",
                    f"Sell failed for {position.mint_address[:10]}…, will retry: {fill.failure_reason}",
                )
                return None
            self._retry_sell_at.pop(key, None)
            return self.engine.record_sale(key, fill, fraction, reason)
        finally:
            self._selling.discard(key)
            self._in_flight -= 1


async def ensure_enrichment_scheduled(session_factory, orchestrator, max_age_seconds: int = 3600) -> int:
    """
    Safety net: tokens registered by other processes (e.g. the Telegram listener) never get
    enrichment tasks scheduled by the discovery callback. Enqueue any recent, never-enriched token
    that has no task yet. Returns the number scheduled.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max_age_seconds)
    async with session_factory() as session:
        has_task = (
            select(EnrichmentTask.id).where(EnrichmentTask.token_id == Token.id).exists()
        )
        rows = (
            await session.execute(
                select(Token.id, Token.mint_address)
                .where(
                    Token.last_enriched_at.is_(None),
                    Token.first_discovered_at >= cutoff,
                    ~has_task,
                )
                .limit(50)
            )
        ).all()
    for token_id, mint in rows:
        await orchestrator.schedule_initial_enrichment(token_id, mint)
    return len(rows)


def new_id() -> str:  # small helper for tests/ids
    return str(uuid.uuid4())
