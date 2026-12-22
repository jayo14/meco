from app.api.routes import health
from app.config.settings import get_settings


async def test_rpc_probe_error_never_contains_the_rpc_url(monkeypatch):
    monkeypatch.setattr(get_settings(), "solana_rpc_url", "http://127.0.0.1:1/?api-key=SUPERSECRET")
    monkeypatch.setitem(health._rpc_cache, "at", 0.0)

    result = await health.probe_rpc()

    assert result["ok"] is False
    assert "SUPERSECRET" not in result["error"]
    assert "127.0.0.1" not in result["error"]
    monkeypatch.setitem(health._rpc_cache, "at", 0.0)
