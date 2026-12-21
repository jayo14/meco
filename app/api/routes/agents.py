"""Agent Operations API: real specialist-agent investigations."""
import asyncio
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import AgentInvestigationItem
from app.api.state import system_state
from app.database.models import (
    AgentInvestigationResult,
    Token,
    TokenInvestigation,
    TradeReviewRecord,
)
from app.database.session import get_db
from app.security.auth import verify_operator_access

logger = logging.getLogger("meco.api.agents")
router = APIRouter(prefix="/agents", tags=["Agent Operations"])

_background: set[asyncio.Task] = set()


class InvestigateRequest(BaseModel):
    token_mint: str


@router.get("/investigations", response_model=list[AgentInvestigationItem])
async def list_agent_investigations(
    db: AsyncSession = Depends(get_db),
    status: str | None = Query(None, description="running, completed, partial, failed, ..."),
    limit: int = Query(50, ge=1, le=100),
):
    stmt = (
        select(TokenInvestigation, Token.name)
        .outerjoin(Token, TokenInvestigation.token_id == Token.id)
        .order_by(desc(TokenInvestigation.created_at))
        .limit(limit)
    )
    if status:
        stmt = stmt.where(TokenInvestigation.status == status)

    items: list[AgentInvestigationItem] = []
    for inv, token_name in (await db.execute(stmt)).all():
        results = (
            await db.execute(
                select(AgentInvestigationResult).where(AgentInvestigationResult.investigation_id == inv.id)
            )
        ).scalars().all()
        findings = [
            {"agent": r.agent_name, "status": r.status, **f}
            for r in results
            for f in (r.findings or [])
            if isinstance(f, dict)
        ]
        models = sorted({f"{r.model_provider}/{r.model_name}" for r in results if r.model_provider})
        verdict = inv.verdict.get("verdict") if isinstance(inv.verdict, dict) else None
        duration = (
            (inv.completion_time - inv.start_time).total_seconds()
            if inv.completion_time and inv.start_time
            else None
        )
        items.append(
            AgentInvestigationItem(
                investigation_id=inv.id,
                token_mint=inv.mint_address,
                token_name=token_name,
                status=inv.status,
                started_at=inv.start_time or inv.created_at,
                completed_at=inv.completion_time,
                duration_seconds=duration,
                agent_findings_count=len(findings),
                findings=findings,
                models_used=models,
                summary_verdict=verdict or inv.status,
            )
        )
    return items


@router.post("/investigate", dependencies=[Depends(verify_operator_access)])
async def trigger_investigation(payload: InvestigateRequest, db: AsyncSession = Depends(get_db)):
    """Queue an on-demand investigation + decision for an already-discovered token."""
    pipeline = system_state.pipeline
    if pipeline is None:
        raise HTTPException(status_code=503, detail="Trading pipeline is not running in this process.")
    token = (
        await db.execute(select(Token).where(Token.mint_address == payload.token_mint))
    ).scalars().first()
    if token is None:
        raise HTTPException(status_code=404, detail="Token not discovered by Meco; nothing to investigate.")

    async def _run() -> None:
        try:
            await pipeline.evaluate_token(token.id, token.mint_address)
        except Exception as exc:
            logger.exception("On-demand investigation failed")
            system_state.log_event("ERROR", f"On-demand investigation of {token.mint_address[:10]}… failed: {exc}")

    task = asyncio.create_task(_run())
    _background.add(task)
    task.add_done_callback(_background.discard)
    system_state.log_event("INFO", f"Investigation queued for {token.mint_address[:10]}…")
    return {
        "message": "Investigation successfully dispatched",
        "task_id": f"inv-{token.mint_address[:8]}",
        "token_mint": token.mint_address,
        "dispatched_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/reviews", dependencies=[Depends(verify_operator_access)])
async def list_trade_reviews(
    limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    """Latest model rulings on approved trades, with what each agent said."""
    stmt = select(TradeReviewRecord).order_by(desc(TradeReviewRecord.created_at)).limit(limit)
    return [
        {
            "mint_address": r.mint_address,
            "action": r.action,
            "size_fraction": r.size_fraction,
            "reason": r.reason,
            "opinions": r.opinions,
            "model": r.model,
            "tokens_used": r.tokens_used,
            "applied_to": r.applied_to,
            "created_at": r.created_at.isoformat(),
        }
        for r in (await db.execute(stmt)).scalars()
    ]
