import pytest
from solana.exceptions import SolanaRpcException

from app.solana.rpc import FailoverRpcClient, RpcPool


def _transport_error() -> SolanaRpcException:
    return SolanaRpcException(ConnectionError(), print, None, object())


class _FakeClient:
    def __init__(self, url, behaviour, calls):
        self.url, self.behaviour, self.calls = url, behaviour, calls

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def get_slot(self):
        self.calls.append(self.url)
        if self.behaviour.get(self.url) == "down":
            raise _transport_error()
        return self.url


def _pool(behaviour, calls):
    return RpcPool(
        ["https://main.test/?api-key=k", "https://backup.test"],
        rps=0,
        client_factory=lambda url: _FakeClient(url, behaviour, calls),
    )


async def test_backup_serves_when_main_fails_and_main_rests():
    calls: list[str] = []
    pool = _pool({"https://main.test/?api-key=k": "down"}, calls)
    client = FailoverRpcClient(pool)

    assert await client.get_slot() == "https://backup.test"
    calls.clear()
    assert await client.get_slot() == "https://backup.test"
    assert calls == ["https://backup.test"]  # the failed provider is not retried straight away


async def test_error_is_raised_when_every_provider_fails():
    calls: list[str] = []
    pool = _pool({"https://main.test/?api-key=k": "down", "https://backup.test": "down"}, calls)
    with pytest.raises(SolanaRpcException):
        await pool.call("get_slot")
    assert len(calls) == 2


def test_only_read_methods_are_exposed():
    with pytest.raises(AttributeError):
        _ = FailoverRpcClient(_pool({}, [])).send_transaction
