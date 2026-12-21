"""
Intelligence Bridge: Reconstructs TokenDecisionInput from database models
and connects AgentOrchestrator investigation results to the Decision Engine.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import (
    AgentFinding,
    AgentOutput,
    AgentStatus,
    EvidenceItem,
    HardRiskCondition,
    SoftWarning,
)
from app.database.models import (
    AgentInvestigationResult,
    DiscoveryEvent,
    MarketObservation,
    MarketPairObservation,
    SocialMetricsSnapshot,
    Token,
    TokenHolderSnapshot,
    TokenInvestigation,
    TokenMarketSnapshot,
    TokenSecurityProfile,
)
from app.decision.models import TokenDecisionInput
from app.intelligence.deployer import build_deployer_intelligence

logger = logging.getLogger("meco.decision.bridge")


def _max_single_holder_pct(top_holders: list | None) -> float:
    """Largest single holder share (%), excluding addresses flagged as pools/curves."""
    best = 0.0
    for h in top_holders or []:
        if not isinstance(h, dict) or h.get("is_known_pool"):
            continue
        best = max(best, float(h.get("pct_of_supply") or 0.0))
    return best


async def build_decision_input_from_db(
    session: AsyncSession,
    mint_address: str,
    investigation_id: str | None = None,
    as_of: datetime | None = None,
) -> TokenDecisionInput:
    """
    Query database models up to timestamp as_of to build a rich,
    zero-leakage TokenDecisionInput.
    """
    eval_time = as_of or datetime.now(timezone.utc)
    if eval_time.tzinfo is None:
        eval_time = eval_time.replace(tzinfo=timezone.utc)

    # 1. Canonical Token
    token_stmt = select(Token).where(Token.mint_address == mint_address)
    token_res = await session.execute(token_stmt)
    token = token_res.scalar_one_or_none()
    token_id = token.id if token else None

    canonical_token = {}
    if token:
        canonical_token = {
            "mint_address": token.mint_address,
            "name": token.name,
            "symbol": token.symbol,
            "decimals": token.decimals,
            "total_supply": token.total_supply,
            "verification_status": token.verification_status,
            "lifecycle_state": token.lifecycle_state,
        }

    input_timestamps: dict[str, datetime] = {}

    # 2. Discovery History
    disc_stmt = (
        select(DiscoveryEvent)
        .where(
            DiscoveryEvent.mint_address == mint_address,
            DiscoveryEvent.received_at <= eval_time,
        )
        .order_by(DiscoveryEvent.received_at.asc())
    )
    disc_res = await session.execute(disc_stmt)
    disc_events = [
        {
            "source": d.source,
            "event_type": d.event_type,
            "timestamp": d.received_at,
            "metadata": d.raw_payload,
        }
        for d in disc_res.scalars().all()
    ]

    # 3. Security Findings
    sec_stmt = (
        select(TokenSecurityProfile)
        .where(
            TokenSecurityProfile.mint_address == mint_address,
            TokenSecurityProfile.updated_at <= eval_time,
        )
        .order_by(TokenSecurityProfile.updated_at.desc())
    )
    sec_res = await session.execute(sec_stmt)
    sec = sec_res.scalars().first()
    sec_dict = None
    if sec:
        sec_dict = {
            "mint_authority": sec.mint_authority,
            "freeze_authority": sec.freeze_authority,
            "has_mint_authority": sec.is_mintable or bool(sec.mint_authority),
            "has_freeze_authority": sec.is_freezable or bool(sec.freeze_authority),
            "is_mutable": sec.is_mutable,
            "transfer_fee_bps": sec.transfer_fee_basis_points or 0,
            "lp_burned_percentage": 100.0 if sec.is_lp_burned_or_locked else 0.0,
            "permanent_delegate": sec.permanent_delegate,
            "blocking_extensions": (sec.raw_onchain_data or {}).get("blocking_extensions", []),
            "is_honeypot": False,
            "honeypot_risk": False,
        }
        input_timestamps["security_findings"] = sec.updated_at

    # 4. Holder Distribution
    holder_stmt = (
        select(TokenHolderSnapshot)
        .where(
            TokenHolderSnapshot.mint_address == mint_address,
            TokenHolderSnapshot.observed_at <= eval_time,
        )
        .order_by(TokenHolderSnapshot.observed_at.desc())
    )
    holder_res = await session.execute(holder_stmt)
    holder = holder_res.scalars().first()
    holder_dict = None
    if holder:
        holder_dict = {
            "top_10_percentage": holder.top10_concentration_pct or 0.0,
            "unique_holders_count": holder.total_holders_count or 0,
            "deployer_holding_pct": holder.deployer_holding_pct or 0.0,
            "max_single_holder_pct": _max_single_holder_pct(holder.top_holders),
        }
        input_timestamps["holder_distribution"] = holder.observed_at

    # 5. Liquidity Pool
    pool_stmt = (
        select(MarketPairObservation)
        .where(
            MarketPairObservation.base_token_address == mint_address,
            MarketPairObservation.observed_at <= eval_time,
        )
        .order_by(MarketPairObservation.observed_at.desc())
    )
    pool_res = await session.execute(pool_stmt)
    pool = pool_res.scalars().first()
    pool_dict = None
    if pool:
        pool_dict = {
            "pair_address": pool.pair_address,
            "dex": pool.dex_id,
            "price_usd": pool.price_usd,
            "liquidity_usd": pool.liquidity_usd,
            "volume_5m": pool.volume_5m,
            "volume_1h": pool.volume_1h,
            "volume_24h": pool.volume_24h,
            "buys_5m": pool.buys_5m,
            "sells_5m": pool.sells_5m,
            "price_change_5m": pool.price_change_5m,
            "price_change_1h": pool.price_change_1h,
            "pair_created_at": pool.pair_created_at,
        }
        input_timestamps["liquidity_pool"] = pool.observed_at

    if pool_dict is None:
        snap_stmt = (
            select(TokenMarketSnapshot)
            .where(
                TokenMarketSnapshot.mint_address == mint_address,
                TokenMarketSnapshot.observed_at <= eval_time,
                TokenMarketSnapshot.liquidity_usd.is_not(None),
            )
            .order_by(TokenMarketSnapshot.observed_at.desc())
            .limit(1)
        )
        snap = (await session.execute(snap_stmt)).scalars().first()
        if snap:
            pool_dict = {
                "pair_address": snap.primary_pair_address,
                "dex": snap.primary_dex_id,
                "price_usd": snap.price_usd,
                "liquidity_usd": snap.liquidity_usd,
                "volume_5m": snap.volume_5m,
                "volume_1h": snap.volume_1h,
                "volume_24h": snap.volume_24h,
                "buys_5m": snap.buys_5m,
                "sells_5m": snap.sells_5m,
                "price_change_5m": snap.price_change_5m,
                "price_change_1h": snap.price_change_1h,
                "pair_created_at": snap.earliest_pair_created_at,
            }
            input_timestamps["liquidity_pool"] = snap.observed_at

    # 6. Market Observations
    obs_stmt = (
        select(MarketObservation)
        .where(
            MarketObservation.token_address == mint_address,
            MarketObservation.observed_at <= eval_time,
        )
        .order_by(MarketObservation.observed_at.asc())
        .limit(20)
    )
    obs_res = await session.execute(obs_stmt)
    observations = [
        {
            "price_usd": o.price_usd,
            "volume_5m": o.volume_5m,
            "buys_5m": o.buys_5m,
            "sells_5m": o.sells_5m,
            "price_change_5m": o.price_change_5m,
            "timestamp": o.observed_at,
        }
        for o in obs_res.scalars().all()
    ]
    if observations:
        input_timestamps["market_observations"] = observations[-1]["timestamp"]

    # 7. Social Intelligence
    social_stmt = (
        select(SocialMetricsSnapshot)
        .where(
            SocialMetricsSnapshot.token_id == token_id,
            SocialMetricsSnapshot.snapshot_time <= eval_time,
        )
        .order_by(SocialMetricsSnapshot.snapshot_time.desc())
    )
    social_res = await session.execute(social_stmt)
    soc = social_res.scalars().first()
    social_dict = None
    if soc:
        social_dict = {
            "mention_count": soc.mention_count,
            "mention_velocity": soc.mention_velocity,
            "unique_authors_count": soc.unique_authors_count,
            "author_concentration": soc.author_concentration,
            "sentiment_positive": soc.sentiment_positive,
            "sentiment_negative": soc.sentiment_negative,
            "spam_score": soc.spam_score,
        }
        input_timestamps["social_intelligence"] = soc.snapshot_time

    # 8. Reconstruct Agent Outputs from TokenInvestigation
    agent_outputs: dict[str, AgentOutput] = {}
    if investigation_id:
        inv_stmt = select(TokenInvestigation).where(TokenInvestigation.id == investigation_id)
    else:
        inv_stmt = (
            select(TokenInvestigation)
            .where(
                TokenInvestigation.mint_address == mint_address,
                TokenInvestigation.created_at <= eval_time,
            )
            .order_by(TokenInvestigation.created_at.desc())
        )
    inv_res = await session.execute(inv_stmt.limit(1))
    inv = inv_res.scalars().first()

    if inv:
        results_stmt = select(AgentInvestigationResult).where(
            AgentInvestigationResult.investigation_id == inv.id
        )
        results_res = await session.execute(results_stmt)
        for r in results_res.scalars().all():
            agent_outputs[r.agent_name] = AgentOutput(
                agent_name=r.agent_name,
                status=AgentStatus(r.status) if r.status in AgentStatus.__members__.values() else AgentStatus.COMPLETED,
                confidence=r.confidence,
                insufficient_evidence=r.insufficient_evidence,
                findings=[AgentFinding(**f) for f in (r.findings or [])],
                evidence_references=[EvidenceItem(**e) for e in (r.evidence_references or [])],
                unanswered_questions=r.unanswered_questions or [],
                hard_risks=[HardRiskCondition(**h) for h in (r.hard_risks or [])],
                soft_warnings=[SoftWarning(**w) for w in (r.soft_warnings or [])],
                metrics=r.metrics or {},
                error_message=r.error_message,
                model_provider=r.model_provider,
                model_name=r.model_name,
            )

    return TokenDecisionInput(
        mint_address=mint_address,
        token_id=token_id,
        as_of=eval_time,
        canonical_token=canonical_token,
        discovery_history=disc_events,
        lifecycle_state=token.lifecycle_state if token else "discovered",
        security_findings=sec_dict,
        holder_distribution=holder_dict,
        deployer_intelligence=(
            await build_deployer_intelligence(session, token, eval_time) if token else None
        ),
        liquidity_pool=pool_dict,
        market_observations=observations,
        social_intelligence=social_dict,
        research_agent_output=agent_outputs.get("research"),
        risk_agent_output=agent_outputs.get("risk"),
        market_agent_output=agent_outputs.get("market_analysis"),
        social_agent_output=agent_outputs.get("social"),
        statistical_model_outputs=None,
        input_timestamps=input_timestamps,
    )
