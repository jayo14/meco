import httpx
import pytest

from app.api.app import app
from app.config.settings import get_settings

PROTECTED = [
    ("/api/controls/execute", {"action": "pause_discovery"}),
    ("/api/agents/investigate", {"token_mint": "x" * 44}),
]


async def _post(path, body, headers=None):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post(path, json=body, headers=headers)


@pytest.mark.parametrize("path,body", PROTECTED)
async def test_disabled_when_no_token_is_configured(monkeypatch, path, body):
    monkeypatch.setattr(get_settings(), "api_auth_token", None)
    assert (await _post(path, body)).status_code == 503


@pytest.mark.parametrize("path,body", PROTECTED)
@pytest.mark.parametrize("headers", [None, {"Authorization": "Bearer wrong"}, {"X-API-Key": "wrong"}])
async def test_rejects_missing_or_wrong_token(monkeypatch, path, body, headers):
    monkeypatch.setattr(get_settings(), "api_auth_token", "right-token")
    assert (await _post(path, body, headers)).status_code == 401


async def test_trade_reviews_need_the_operator_token(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", "right-token")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        refused = await client.get("/api/agents/reviews")
        allowed = await client.get(
            "/api/agents/reviews", headers={"Authorization": "Bearer right-token"}
        )
    assert refused.status_code == 401
    assert allowed.status_code == 200
