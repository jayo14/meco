"""Token Intelligence dossier: everything Meco actually knows about one mint."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.discovery import opportunity_from_scores
from app.api.schemas import TokenDetailResponse
from app.database.models import (
    AgentInvestigationResult,
    Narrative,
    PaperPositionRecord,
    SocialMetricsSnapshot,
    Token,
    TokenDecisionRecord,
    TokenHolderSnapshot,
    TokenInvestigation,
    TokenMarketSnapshot,
    TokenNarrativeAssociation,
    TokenSecurityProfile,
)
from app.database.session import get_db

router = APIRouter(prefix="/tokens", tags=["Token Intelligence"])


def _first(rows):
    return rows.scalars().first()


@router.get("/{mint_address}", response_model=TokenDetailResponse)
async def get_token_intelligence(mint_address: str, db: AsyncSession = Depends(get_db)):
    token = _first(await db.execute(select(Token).where(Token.mint_address == mint_address)))
    if token is None:
        raise HTTPException(status_code=404, detail=f"Token {mint_address} has not been discovered by Meco.")

    latest = lambda model, ts_col: select(model).where(model.token_id == token.id).order_by(desc(ts_col)).limit(1)  # noqa: E731
    snap = _first(await db.execute(latest(TokenMarketSnapshot, TokenMarketSnapshot.observed_at)))
    first_snap = _first(
        await db.execute(
            select(TokenMarketSnapshot)
            .where(TokenMarketSnapshot.token_id == token.id, TokenMarketSnapshot.liquidity_usd.is_not(None))
            .order_by(TokenMarketSnapshot.observed_at.asc())
            .limit(1)
        )
    )
    sec = _first(await db.execute(select(TokenSecurityProfile).where(TokenSecurityProfile.token_id == token.id).limit(1)))
    hold = _first(await db.execute(latest(TokenHolderSnapshot, TokenHolderSnapshot.observed_at)))
    soc = _first(await db.execute(latest(SocialMetricsSnapshot, SocialMetricsSnapshot.snapshot_time)))

    keywords: list[str] = []
    tier = None
    narr_rows = (
        await db.execute(
            select(Narrative, TokenNarrativeAssociation.confidence)
            .join(TokenNarrativeAssociation, TokenNarrativeAssociation.narrative_id == Narrative.id)
            .where(TokenNarrativeAssociation.token_id == token.id)
            .order_by(desc(TokenNarrativeAssociation.confidence))
            .limit(3)
        )
    ).all()
    for narrative, _conf in narr_rows:
        keywords.extend(narrative.keywords or [])
        tier = tier or narrative.category
    keywords = list(dict.fromkeys(keywords))

    # Investigations with per-agent results
    investigations = []
    for inv in (
        await db.execute(
            select(TokenInvestigation)
            .where(TokenInvestigation.token_id == token.id)
            .order_by(desc(TokenInvestigation.created_at))
            .limit(10)
        )
    ).scalars():
        results = (
            await db.execute(
                select(AgentInvestigationResult).where(AgentInvestigationResult.investigation_id == inv.id)
            )
        ).scalars().all()
        findings = [
            {"agent": r.agent_name, **f} for r in results for f in (r.findings or []) if isinstance(f, dict)
        ]
        investigations.append(
            {
                "investigation_id": inv.id,
                "status": inv.status,
                "started_at": inv.created_at.isoformat(),
                "verdict": (inv.verdict or {}).get("verdict") if isinstance(inv.verdict, dict) else None,
                "agents": [
                    {
                        "agent": r.agent_name,
                        "status": r.status,
                        "confidence": r.confidence,
                        "hard_risks": r.hard_risks or [],
                        "soft_warnings": r.soft_warnings or [],
                        "model": f"{r.model_provider}/{r.model_name}" if r.model_provider else None,
                        "error": r.error_message,
                    }
                    for r in results
                ],
                "findings_count": len(findings),
                "findings": findings,
            }
        )

    decisions = []
    for d in (
        await db.execute(
            select(TokenDecisionRecord)
            .where(TokenDecisionRecord.mint_address == mint_address)
            .order_by(desc(TokenDecisionRecord.decision_timestamp))
            .limit(10)
        )
    ).scalars():
        decisions.append(
            {
                "decision_id": d.id,
                "outcome": d.outcome,
                "opportunity_score": opportunity_from_scores(d.dimension_scores),
                "confidence": d.confidence,
                "reasoning": d.reasoning_summary,
                "hard_risk_violations": d.hard_risk_violations or [],
                "missing_information": d.missing_information or [],
                "timestamp": d.decision_timestamp.isoformat(),
                "expires_at": d.expiration_time.isoformat(),
            }
        )

    positions = []
    for p in (
        await db.execute(
            select(PaperPositionRecord)
            .where(PaperPositionRecord.mint_address == mint_address)
            .order_by(desc(PaperPositionRecord.entry_time))
        )
    ).scalars():
        positions.append(
            {
                "position_id": p.id,
                "status": p.status,
                "strategy_id": p.strategy_id,
                "entry_price": p.entry_price,
                "quantity": p.quantity,
                "capital_committed": p.capital_committed,
                "unrealised_pnl": p.unrealised_pnl_usd,
                "realised_pnl": p.realised_pnl_usd,
                "exit_reason": p.exit_reason,
                "entry_time": p.entry_time.isoformat(),
            }
        )

    return TokenDetailResponse(
        token_mint=token.mint_address,
        token_id=token.id,
        name=token.name,
        symbol=token.symbol,
        decimals=token.decimals,
        total_supply=float(token.total_supply) if token.total_supply is not None else None,
        discovery_source=token.first_discovery_source or "unknown",
        discovered_at=token.first_discovered_at,
        lifecycle_state=token.lifecycle_state or "discovered",
        enrichment_status="enriched" if token.last_enriched_at else "pending",
        dex_id=snap.primary_dex_id if snap else None,
        pair_address=snap.primary_pair_address if snap else None,
        pool_liquidity_usd=snap.liquidity_usd if snap else None,
        initial_liquidity_usd=first_snap.liquidity_usd if first_snap else None,
        current_price_usd=snap.price_usd if snap else None,
        volume_5m_usd=snap.volume_5m if snap else None,
        volume_1h_usd=snap.volume_1h if snap else None,
        buys_5m=snap.buys_5m if snap else None,
        sells_5m=snap.sells_5m if snap else None,
        price_change_5m=snap.price_change_5m if snap else None,
        mint_authority=sec.mint_authority if sec else None,
        freeze_authority=sec.freeze_authority if sec else None,
        mint_authority_revoked=(not sec.is_mintable) if sec and sec.is_mintable is not None else None,
        freeze_authority_revoked=(not sec.is_freezable) if sec and sec.is_freezable is not None else None,
        # Honeypot detection is not performed by the on-chain audit; leave unknown rather than guess.
        is_honeypot=None,
        transfer_fee_bps=sec.transfer_fee_basis_points if sec else None,
        holder_count=hold.total_holders_count if hold else None,
        top10_holder_share_pct=hold.top10_concentration_pct if hold else None,
        deployer_address=hold.deployer_address if hold else None,
        social_post_count_1h=soc.mention_count if soc else None,
        social_sentiment_score=(
            round((soc.sentiment_positive or 0.0) - (soc.sentiment_negative or 0.0), 3) if soc else None
        ),
        narrative_tier=tier,
        narrative_keywords=keywords,
        investigations=investigations,
        decisions=decisions,
        positions=positions,
    )
