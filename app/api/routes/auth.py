"""Sign in with Phantom. The first wallet to present the setup code becomes the owner."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.control.audit import audit
from app.control.store import OWNER, load_state, save_state
from app.database.session import get_db
from app.security.auth import SESSION_COOKIE, server_secret
from app.security.session import (
    SESSION_SECONDS,
    Challenges,
    Failures,
    create_session,
    is_wallet_address,
    session_wallet,
    verify_signature,
)

router = APIRouter(prefix="/auth", tags=["Sign in"])
challenges = Challenges()
failed_setups = Failures()


class NonceRequest(BaseModel):
    wallet: str = Field(max_length=44)


class VerifyRequest(NonceRequest):
    signature: str = Field(max_length=128)
    setup_code: str | None = Field(default=None, max_length=256)


async def owner_wallet(db: AsyncSession) -> str | None:
    record = await load_state(db, OWNER)
    return record["wallet"] if record else None


@router.post("/nonce")
async def nonce(body: NonceRequest, request: Request) -> dict:
    server_secret()
    if not is_wallet_address(body.wallet):
        raise HTTPException(status_code=422, detail="That is not a Solana wallet address.")
    text = f"Sign in to Miko at {request.url.netloc}\nWallet: {body.wallet}"
    return {"message": challenges.issue(f"login:{body.wallet}", text)}


@router.post("/verify")
async def verify(
    body: VerifyRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)
) -> dict:
    secret = server_secret()
    message = challenges.redeem(f"login:{body.wallet}")
    if message is None or not verify_signature(body.wallet, message, body.signature):
        raise HTTPException(status_code=401, detail="Signature check failed. Try again.")

    owner = await owner_wallet(db)
    if owner is None:
        if failed_setups.blocked():
            raise HTTPException(status_code=429, detail="Too many tries. Wait a minute.")
        code = (body.setup_code or "").strip()
        if not secrets.compare_digest(code.encode(), secret.encode()):
            failed_setups.record()
            raise HTTPException(status_code=403, detail="Enter the setup code from your server.")
        await save_state(db, OWNER, {"wallet": body.wallet})
    elif owner != body.wallet:
        raise HTTPException(status_code=403, detail="This Miko belongs to another wallet.")

    await audit(db, body.wallet, "signed_in")
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(
        SESSION_COOKIE,
        create_session(body.wallet, secret),
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        secure=https,
    )
    return {"wallet": body.wallet}


@router.get("/me")
async def me(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    secret = (get_settings().api_auth_token or "").strip()
    cookie = request.cookies.get(SESSION_COOKIE, "")
    return {
        "locked": not secret,
        "claimed": await owner_wallet(db) is not None,
        "wallet": session_wallet(cookie, secret) if secret else None,
    }


@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(SESSION_COOKIE)
    return {"signed_out": True}
