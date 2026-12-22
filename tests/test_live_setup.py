from types import SimpleNamespace

import pytest

from app.trading import live_setup


def settings(**changes):
    values = {
        "live_trading": True,
        "signer_socket": "/nonexistent/signer.sock",
        "live_buy_slippage_bps": 1000,
        "live_sell_slippage_bps": 2000,
    }
    return SimpleNamespace(**(values | changes))


@pytest.fixture
def state(monkeypatch):
    held = SimpleNamespace(positions=0)

    async def load_state(session, key):
        return {"wallet": "owner"}

    async def open_positions(session):
        return held.positions

    monkeypatch.setattr(live_setup, "load_state", load_state)
    monkeypatch.setattr(live_setup, "_open_real_positions", open_positions)
    monkeypatch.setattr(live_setup, "CONNECT_ATTEMPTS", 2)
    monkeypatch.setattr(live_setup, "CONNECT_WAIT_SECONDS", 0)
    return held


async def test_without_a_signer_it_practises(state):
    assert await live_setup.build_venue(None, settings(), None) is None


async def test_it_refuses_to_start_when_real_positions_would_go_unwatched(state):
    state.positions = 1
    with pytest.raises(RuntimeError, match="1 real positions are open"):
        await live_setup.build_venue(None, settings(), None)
