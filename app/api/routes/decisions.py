"""Decision Centre API: persisted decision-engine outcomes with their evidence."""
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.discovery import opportunity_from_scores
from app.api.schemas import DecisionRecordItem
from app.database.models import Token, TokenDecisionRecord
from app.database.session import get_db

router = APIRouter(prefix="/decisions", tags=["Decision Centre"])


def _evidence_text(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        details = item.get("details") or {}
        detail_txt = ", ".join(f"{k}={v}" for k, v in details.items()) if isinstance(details, dict) else str(details)
        base = item.get("source") or item.get("reference") or "evidence"
        return f"{base}: {detail_txt}" if detail_txt else str(base)
    return str(item)


def _risk_text(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("description") or item.get("type") or item.get("rule_code") or item)
    return str(item)


def risk_level_for(record: TokenDecisionRecord) -> str:
    if record.hard_risk_violations:
        return "critical"
    sec = ((record.dimension_scores or {}).get("security_risk") or {}).get("score")
    try:
        sec = float(sec)
    except (TypeError, ValueError):
        return "unknown"
    # security_risk dimension: higher = riskier
    return "high" if sec >= 50 else "medium" if sec >= 25 else "low"


@router.get("", response_model=list[DecisionRecordItem])
async def list_decisions(
    db: AsyncSession = Depends(get_db),
    outcome: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100),
):
    now = datetime.now(timezone.utc)
    stmt = (
        select(TokenDecisionRecord, Token.symbol)
        .outerjoin(Token, Token.mint_address == TokenDecisionRecord.mint_address)
        .order_by(desc(TokenDecisionRecord.decision_timestamp))
        .limit(limit)
    )
    if outcome:
        stmt = stmt.where(TokenDecisionRecord.outcome == outcome)

    rows = (await db.execute(stmt)).all()
    items: list[DecisionRecordItem] = []
    for d, symbol in rows:
        level = risk_level_for(d)
        if risk_level and level != risk_level:
            continue
        exp = d.expiration_time
        items.append(
            DecisionRecordItem(
                decision_id=d.id,
                token_mint=d.mint_address,
                token_symbol=symbol,
                outcome=d.outcome,
                opportunity_score=opportunity_from_scores(d.dimension_scores),
                confidence_score=d.confidence,
                risk_level=level,
                reasoning_summary=d.reasoning_summary,
                supporting_evidence=[_evidence_text(e) for e in (d.supporting_evidence or [])],
                contradictory_evidence=[_evidence_text(e) for e in (d.contradictory_evidence or [])],
                risk_factors=[_risk_text(r) for r in (d.risk_factors or [])]
                + [_risk_text(h) for h in (d.hard_risk_violations or [])],
                missing_information=d.missing_information or [],
                decision_timestamp=d.decision_timestamp,
                expiration_timestamp=exp,
                is_expired=bool(exp and exp < now),
            )
        )
    # Rank by opportunity among decisions that carry a score.
    scored = sorted((i for i in items if i.opportunity_score is not None), key=lambda i: -i.opportunity_score)
    for rank, item in enumerate(scored, 1):
        item.opportunity_rank = rank
    return items
