import base64
from decimal import Decimal

import httpx
import pytest_asyncio
from solders.keypair import Keypair
from sqlalchemy import delete

from app.api.app import app
from app.api.state import system_state
from app.config.settings import get_settings
from app.control.limits import Limits, apply_limits, current_limits
from app.control.store import LIMITS
from app.database.models import OperatorStateRecord
from app.database.session import SessionLocal
from app.security.auth import CSRF_HEADER, SESSION_COOKIE
from app.security.session import create_session
from app.trading.risk_gateway import PreTradeRiskGateway


@pytest_asyncio.fixture
async def wallet_client(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", "secret")
    config = system_state.paper_engine.risk_gateway.config
    before = current_limits(config)
    key = Keypair()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        cookies={SESSION_COOKIE: create_session(str(key.pubkey()), "secret")},
        headers={CSRF_HEADER: "1"},
    ) as client:
        yield client, key
    apply_limits(config, before)
    async with SessionLocal() as s:
        await s.execute(delete(OperatorStateRecord).where(OperatorStateRecord.key == LIMITS))
        await s.commit()


def _body(per_trade: int, signature: str | None = None) -> dict:
    limits = Limits(max_per_trade_usd=Decimal(per_trade)).model_dump(mode="json")
    return {"limits": limits, "signature": signature}


async def test_lowering_is_free_and_raising_needs_a_signature(wallet_client):
    client, key = wallet_client
    assert (await client.put("/api/limits", json=_body(50))).status_code == 200
    assert (await client.put("/api/limits", json=_body(200))).status_code == 403

    message = (await client.post("/api/limits/challenge", json=_body(200)["limits"])).json()["message"]
    signature = base64.b64encode(bytes(key.sign_message(message.encode()))).decode()
    assert (await client.put("/api/limits", json=_body(300, signature))).status_code == 403
    assert (await client.put("/api/limits", json=_body(200, signature))).status_code == 200
    assert (await client.get("/api/limits")).json()["max_per_trade_usd"] == "200"


async def test_saved_limits_are_restored(wallet_client):
    client, _ = wallet_client
    await client.put("/api/limits", json=_body(75))
    apply_limits(system_state.paper_engine.risk_gateway.config, Limits())
    async with SessionLocal() as session:
        await system_state.restore(session)
    assert system_state.paper_engine.risk_gateway.config.max_position_size_usd == Decimal("75")


def test_gateway_defaults_match_the_limit_defaults():
    assert current_limits(PreTradeRiskGateway().config) == Limits()
