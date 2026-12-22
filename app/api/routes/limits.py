"""Spending limits. Lowering one applies at once; raising one needs a fresh wallet signature."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.auth import challenges
from app.api.state import system_state
from app.control.audit import audit
from app.control.limits import Limits, apply_limits, current_limits, loosens
from app.control.store import LIMITS, save_state
from app.database.session import get_db
from app.security.auth import TOKEN_CALLER, verify_operator_access
from app.security.session import verify_signature

router = APIRouter(prefix="/limits", tags=["Limits"])


class LimitsUpdate(BaseModel):
    limits: Limits
    signature: str | None = Field(default=None, max_length=128)


def _challenge_key(wallet: str, limits: Limits) -> str:
    return f"limits:{wallet}:{limits.model_dump_json()}"


def _gateway_config():
    return system_state.paper_engine.risk_gateway.config


@router.get("")
async def get_limits() -> Limits:
    return current_limits(_gateway_config())


@router.post("/challenge")
async def challenge(limits: Limits, caller: str = Depends(verify_operator_access)) -> dict:
    lines = "\n".join(f"{name}: {value}" for name, value in limits.model_dump().items())
    text = f"Raise Miko's limits\n{lines}"
    return {"message": challenges.issue(_challenge_key(caller, limits), text)}


@router.put("")
async def update_limits(
    body: LimitsUpdate,
    caller: str = Depends(verify_operator_access),
    db: AsyncSession = Depends(get_db),
) -> Limits:
    config = _gateway_config()
    if caller != TOKEN_CALLER and loosens(current_limits(config), body.limits):
        message = challenges.redeem(_challenge_key(caller, body.limits))
        if not message or not verify_signature(caller, message, body.signature or ""):
            raise HTTPException(status_code=403, detail="Sign with your wallet to raise a limit.")
    apply_limits(config, body.limits)
    await save_state(db, LIMITS, body.limits.model_dump(mode="json"))
    await audit(db, caller, "limits_changed", body.limits.model_dump(mode="json"))
    system_state.log_event("INFO", "Spending limits updated.")
    return current_limits(config)
