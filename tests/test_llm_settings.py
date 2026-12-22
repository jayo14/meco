import httpx
import pytest_asyncio
from sqlalchemy import delete

from app.api.app import app
from app.config.settings import get_settings
from app.control.llm_settings import load_llm_config
from app.control.store import LLM, load_state
from app.database.models import OperatorStateRecord
from app.database.session import SessionLocal

PROVIDER = {"api_base": "https://llm.example/v1", "model": "small"}


@pytest_asyncio.fixture
async def client(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", "secret")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "secret"},
    ) as client:
        yield client
    async with SessionLocal() as s:
        await s.execute(delete(OperatorStateRecord).where(OperatorStateRecord.key == LLM))
        await s.commit()


async def test_the_key_is_stored_encrypted_and_never_returned(client):
    reply = await client.put("/api/settings/llm", json={**PROVIDER, "api_key": "sk-private"})
    assert reply.status_code == 200
    assert reply.json()["has_key"] and "sk-private" not in reply.text
    async with SessionLocal() as s:
        assert "sk-private" not in str(await load_state(s, LLM))
        assert (await load_llm_config(s, "secret")).api_key == "sk-private"
        assert (await load_llm_config(s, "rotated")).api_base != PROVIDER["api_base"]


async def test_a_saved_key_never_follows_a_new_address(client):
    await client.put("/api/settings/llm", json={**PROVIDER, "api_key": "sk-private"})
    renamed = {**PROVIDER, "model": "other"}
    assert (await client.put("/api/settings/llm", json=renamed)).status_code == 200
    elsewhere = {**PROVIDER, "api_base": "https://other.example/v1"}
    assert (await client.put("/api/settings/llm", json=elsewhere)).status_code == 422


async def test_refuses_to_send_a_key_over_plain_http(client):
    body = {**PROVIDER, "api_base": "http://llm.example/v1", "api_key": "k"}
    assert (await client.put("/api/settings/llm", json=body)).status_code == 422
