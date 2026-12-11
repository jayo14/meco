"""Discovery Centre API: tokens as actually persisted by discovery + enrichment."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import TokenSummaryItem
from app.database.models import (
    Token,
    TokenDecisionRecord,
    TokenHolderSnapshot,
    TokenMarketSnapshot,
    TokenSecurityProfile,
)
from app.database.session import get_db

router = APIRouter(prefix="/discovery", tags=["Discovery Centre"])


def risk_level_expr():
    """SQL risk bucket derived from the persisted security audit (unknown if never audited)."""
    sec = TokenSecurityProfile
    return case(
        (sec.id.is_(None), "unknown"),
        (Token.lifecycle_state == "suspicious", "critical"),
        (sec.risk_score >= 70, "critical"),
        ((sec.is_freezable.is_(True)) | (sec.risk_score >= 40), "high"),
        ((sec.is_mintable.is_(True)) | (sec.risk_score >= 20), "medium"),
        else_="low",
    )


def opportunity_from_scores(scores: dict | None) -> float | None:
    try:
        return float(((scores or {}).get("opportunity_quality") or {}).get("score"))
    except (TypeError, ValueError):
        return None


@router.get("", response_model=list[TokenSummaryItem])
async def list_discovered_tokens(
    db: AsyncSession = Depends(get_db),
    search: Optional[str] = Query(None, description="Search by name, symbol, or mint address"),
    source: Optional[str] = Query(None, description="Filter by first discovery source"),
    lifecycle: Optional[str] = Query(None, description="Filter by lifecycle state"),
    risk: Optional[str] = Query(None, description="low, medium, high, critical, unknown"),
    sort_by: str = Query("discovered_at", description="discovered_at | liquidity"),
    order: str = Query("desc", description="asc or desc"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    # Latest row per token (portable: no DISTINCT ON), so joins never duplicate tokens.
    latest_snap = (
        select(TokenMarketSnapshot.token_id.label("token_id"), func.max(TokenMarketSnapshot.id).label("id"))
        .group_by(TokenMarketSnapshot.token_id)
        .subquery()
    )
    latest_hold = (
        select(TokenHolderSnapshot.token_id.label("token_id"), func.max(TokenHolderSnapshot.id).label("id"))
        .group_by(TokenHolderSnapshot.token_id)
        .subquery()
    )
    latest_dec = (
        select(
            TokenDecisionRecord.mint_address.label("mint"),
            func.max(TokenDecisionRecord.decision_timestamp).label("ts"),
        )
        .group_by(TokenDecisionRecord.mint_address)
        .subquery()
    )
    risk_expr = risk_level_expr().label("risk_level")

    stmt = (
        select(Token, TokenMarketSnapshot, TokenSecurityProfile, TokenHolderSnapshot, TokenDecisionRecord, risk_expr)
        .outerjoin(latest_snap, latest_snap.c.token_id == Token.id)
        .outerjoin(TokenMarketSnapshot, TokenMarketSnapshot.id == latest_snap.c.id)
        .outerjoin(latest_hold, latest_hold.c.token_id == Token.id)
        .outerjoin(TokenHolderSnapshot, TokenHolderSnapshot.id == latest_hold.c.id)
        .outerjoin(TokenSecurityProfile, TokenSecurityProfile.token_id == Token.id)
        .outerjoin(latest_dec, latest_dec.c.mint == Token.mint_address)
        .outerjoin(
            TokenDecisionRecord,
            (TokenDecisionRecord.mint_address == latest_dec.c.mint)
            & (TokenDecisionRecord.decision_timestamp == latest_dec.c.ts),
        )
    )
    if search:
        pat = f"%{search.strip()}%"
        stmt = stmt.where(Token.name.ilike(pat) | Token.symbol.ilike(pat) | Token.mint_address.ilike(pat))
    if source:
        stmt = stmt.where(Token.first_discovery_source == source)
    if lifecycle:
        stmt = stmt.where(Token.lifecycle_state == lifecycle)
    if risk:
        stmt = stmt.where(risk_level_expr() == risk)

    if sort_by == "liquidity":
        col = TokenMarketSnapshot.liquidity_usd
        stmt = stmt.order_by(col.asc().nulls_last() if order == "asc" else col.desc().nulls_last())
    else:
        stmt = stmt.order_by(
            Token.first_discovered_at.asc() if order == "asc" else desc(Token.first_discovered_at)
        )
    stmt = stmt.limit(limit).offset(offset)

    items: list[TokenSummaryItem] = []
    for token, snap, sec, hold, dec, risk_level in (await db.execute(stmt)).all():
        items.append(
            TokenSummaryItem(
                token_mint=token.mint_address,
                token_id=token.id,
                name=token.name,
                symbol=token.symbol,
                discovery_source=token.first_discovery_source or "unknown",
                discovered_at=token.first_discovered_at,
                first_seen_price_usd=None,
                current_price_usd=snap.price_usd if snap else None,
                pool_liquidity_usd=snap.liquidity_usd if snap else None,
                volume_5m_usd=snap.volume_5m if snap else None,
                lifecycle_state=token.lifecycle_state or "discovered",
                enrichment_status="enriched" if token.last_enriched_at else "pending",
                top10_holder_share_pct=hold.top10_concentration_pct if hold else None,
                mint_authority_revoked=(not sec.is_mintable) if sec and sec.is_mintable is not None else None,
                freeze_authority_revoked=(not sec.is_freezable) if sec and sec.is_freezable is not None else None,
                risk_level=risk_level,
                opportunity_score=opportunity_from_scores(dec.dimension_scores) if dec else None,
                latest_decision_outcome=dec.outcome if dec else None,
            )
        )
    return items
