"""Owner settings. Keys go in and are never sent back."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm.check import check_models
from app.agents.review import TradeReviewer
from app.api.state import system_state
from app.control.audit import audit
from app.control.llm_settings import (
    LLMSettings,
    NeedsKey,
    build_llm_client,
    save_llm_settings,
)
from app.control.store import LLM, load_state
from app.control.telegram_settings import (
    BOT_TOKEN,
    load_bot_link,
    new_link_code,
    save_bot_token,
)
from app.database.session import get_db
from app.security.auth import server_secret, verify_operator_access
from app.telegram.api import TelegramError, call_api

router = APIRouter(prefix="/settings", tags=["Settings"])


class LLMUpdate(LLMSettings):
    api_key: str | None = Field(default=None, max_length=512)


@router.get("/llm")
async def get_llm(db: AsyncSession = Depends(get_db)) -> dict:
    saved = await load_state(db, LLM) or {}
    client = await build_llm_client(db, server_secret())
    return {
        "enabled": client.enabled,
        "api_base": client.config.api_base or "",
        "model": client.config.model if client.enabled else "",
        "fast_model": client.config.fast_model or "",
        "strong_model": client.config.strong_model or "",
        "has_key": bool(saved.get("api_key") or client.config.api_key),
    }


@router.put("/llm")
async def update_llm(
    body: LLMUpdate,
    db: AsyncSession = Depends(get_db),
    caller: str = Depends(verify_operator_access),
) -> dict:
    secret = server_secret()
    settings = LLMSettings(**body.model_dump(exclude={"api_key"}))
    try:
        await save_llm_settings(db, settings, body.api_key, secret)
    except NeedsKey as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    client = await build_llm_client(db, secret)
    if system_state.pipeline is not None:
        system_state.pipeline.reviewer = TradeReviewer(client)
    await audit(db, caller, "ai_settings_changed", {"api_base": settings.api_base})
    system_state.log_event("INFO", "AI provider settings updated.")
    return await get_llm(db)


@router.post("/llm/test")
async def test_llm(db: AsyncSession = Depends(get_db)) -> list[dict]:
    client = await build_llm_client(db, server_secret())
    if not client.enabled:
        raise HTTPException(status_code=409, detail="Save a provider and key first.")
    return await check_models(client)


class BotUpdate(BaseModel):
    token: str = Field(max_length=100)


@router.get("/telegram")
async def get_telegram(db: AsyncSession = Depends(get_db)) -> dict:
    link = await load_bot_link(db, server_secret())
    return {
        "configured": link is not None,
        "username": link.username if link else "",
        "linked": bool(link and link.chat_id),
    }


@router.put("/telegram")
async def update_telegram(
    body: BotUpdate,
    db: AsyncSession = Depends(get_db),
    caller: str = Depends(verify_operator_access),
) -> dict:
    token = body.token.strip()
    if not BOT_TOKEN.match(token):
        raise HTTPException(status_code=422, detail="That does not look like a bot token.")
    try:
        bot = await call_api(token, "getMe")
    except TelegramError as exc:
        raise HTTPException(status_code=422, detail=f"Telegram refused it: {exc}") from exc
    await save_bot_token(db, token, bot.get("username", ""), server_secret())
    await audit(db, caller, "telegram_bot_saved", {"username": bot.get("username", "")})
    system_state.log_event("INFO", "Telegram bot saved.")
    return await get_telegram(db)


@router.post("/telegram/link-code")
async def telegram_link_code(db: AsyncSession = Depends(get_db)) -> dict:
    code = await new_link_code(db)
    if code is None:
        raise HTTPException(status_code=409, detail="Save the bot token first.")
    return {"command": f"/link {code}"}
