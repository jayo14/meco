from types import SimpleNamespace

import pytest

from app.trading import live_setup


def settings(**changes):
    values = {
        "live_trading": True,
        "live_without_practice_record": False,
        "signer_socket": "/nonexistent/signer.sock",
        "live_buy_slippage_bps": 1000,
        "live_sell_slippage_bps": 2000,
    }
    return SimpleNamespace(**(values | changes))


@pytest.fixture
def state(monkeypatch):
    held = SimpleNamespace(positions=0, shortfall=None)

    async def practice_shortfall(session):
        return held.shortfall

    async def load_state(session, key):
        return {"wallet": "owner"}

    async def open_positions(session):
        return held.positions

    monkeypatch.setattr(live_setup, "practice_shortfall", practice_shortfall)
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


async def test_real_money_waits_for_the_practice_record(state, monkeypatch):
    connected = []

    async def connect(venue, owner):
        connected.append(owner)

    monkeypatch.setattr(live_setup, "_connect", connect)
    state.shortfall = "3 of 200 finished trades"
    assert await live_setup.build_venue(None, settings(), None) is None and not connected

    override = settings(live_without_practice_record=True)
    assert await live_setup.build_venue(None, override, None) is not None

    state.positions = 1  # real money already in: it must keep being managed
    assert await live_setup.build_venue(None, settings(), None) is not None
