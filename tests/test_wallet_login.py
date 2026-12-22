import base64

import httpx
import pytest
import pytest_asyncio
from solders.keypair import Keypair
from sqlalchemy import delete

from app.api.app import app
from app.config.settings import get_settings
from app.control.store import OWNER
from app.database.models import OperatorStateRecord
from app.database.session import SessionLocal
from app.security.session import Failures, create_session, session_wallet

CODE = "setup-code"


@pytest_asyncio.fixture
async def client(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", CODE)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    async with SessionLocal() as s:
        await s.execute(delete(OperatorStateRecord).where(OperatorStateRecord.key == OWNER))
        await s.commit()


async def sign_in(client, key: Keypair, setup_code=None, signer: Keypair | None = None):
    wallet = str(key.pubkey())
    message = (await client.post("/api/auth/nonce", json={"wallet": wallet})).json()["message"]
    signature = base64.b64encode(bytes((signer or key).sign_message(message.encode()))).decode()
    body = {"wallet": wallet, "signature": signature, "setup_code": setup_code}
    return await client.post("/api/auth/verify", json=body)


async def test_first_wallet_needs_the_setup_code_then_owns_miko(client):
    owner, stranger = Keypair(), Keypair()
    assert (await sign_in(client, owner)).status_code == 403
    assert (await sign_in(client, owner, CODE)).status_code == 200
    assert (await client.get("/api/overview")).status_code == 200
    client.cookies.clear()
    assert (await sign_in(client, stranger, CODE)).status_code == 403
    assert (await sign_in(client, owner)).status_code == 200


async def test_rejects_a_signature_from_another_key(client):
    assert (await sign_in(client, Keypair(), CODE, signer=Keypair())).status_code == 401


async def test_cookie_writes_need_the_request_header(client):
    await sign_in(client, Keypair(), CODE)
    body = {"action": "pause_discovery"}
    assert (await client.post("/api/controls/execute", json=body)).status_code == 403


@pytest.mark.parametrize(
    "path",
    ["/api/overview", "/api/trading/positions", "/api/health", "/api/stream/events?limit=1",
     "/api/decisions", "/api/research/sources"],
)
async def test_reading_needs_a_session(client, path):
    assert (await client.get(path)).status_code == 401


def test_sessions_expire_and_cannot_be_edited():
    cookie = create_session("wallet", "secret", now=1000)
    assert session_wallet(cookie, "secret", now=1001) == "wallet"
    assert session_wallet(cookie, "secret", now=1000 + 13 * 3600) is None
    assert session_wallet(cookie.replace("wallet", "intruder"), "secret", now=1001) is None
    assert session_wallet(cookie, "rotated", now=1001) is None


def test_guessing_the_setup_code_is_slowed_down():
    failures = Failures(limit=3, window_seconds=60)
    for _ in range(3):
        assert not failures.blocked()
        failures.record()
    assert failures.blocked()
    failures.window = 0
    assert not failures.blocked()
