"""
Single entry point for Solana RPC reads: rate limited per provider, with automatic failover.

Only read methods (`get_*`) are exposed, so retrying a call on another provider is always safe.
URLs carry API keys and are never logged; providers are identified by host name.
"""
import logging
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any, Self
from urllib.parse import urlsplit

from solana.exceptions import SolanaRpcException
from solana.rpc.async_api import AsyncClient
from solana.rpc.core import RPCException

from app.config.settings import get_settings
from app.util.rate_limit import RateLimiter

logger = logging.getLogger("meco.solana.rpc")


class Endpoint:
    def __init__(self, url: str, rps: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.url = url
        self.host = urlsplit(url).hostname or "rpc"
        self.limiter = RateLimiter(rps)
        self.clock = clock
        self.blocked_until = 0.0

    @property
    def healthy(self) -> bool:
        return self.clock() >= self.blocked_until


class RpcPool:
    """Ordered providers: the first healthy one serves each call."""

    def __init__(
        self,
        urls: list[str],
        *,
        rps: float = 8.0,
        cooldown_seconds: float = 30.0,
        client_factory: Callable[[str], Any] = AsyncClient,
    ) -> None:
        if not urls:
            raise ValueError("At least one Solana RPC URL is required")
        self.endpoints = [Endpoint(url, rps) for url in urls]
        self.cooldown_seconds = cooldown_seconds
        self.client_factory = client_factory

    async def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        # Healthy providers in configured order; resting ones only as a last resort.
        ordered = sorted(self.endpoints, key=lambda e: not e.healthy)
        last_error: Exception | None = None
        for endpoint in ordered:
            await endpoint.limiter.wait()
            try:
                async with self.client_factory(endpoint.url) as client:
                    return await getattr(client, method)(*args, **kwargs)
            except SolanaRpcException as exc:  # transport failure or HTTP 429
                endpoint.blocked_until = endpoint.clock() + self.cooldown_seconds
                last_error = exc
            except RPCException as exc:  # this provider rejected the call
                last_error = exc
            logger.warning(
                "RPC %s failed on %s (%s)", method, endpoint.host, type(last_error).__name__
            )
        raise last_error


class FailoverRpcClient:
    """Drop-in for `AsyncClient` read calls, backed by the pool."""

    def __init__(self, pool: RpcPool) -> None:
        self._pool = pool

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    def __getattr__(self, name: str) -> Any:
        if not name.startswith("get_"):
            raise AttributeError(f"Only RPC read methods are available, not {name!r}")

        async def call(*args: Any, **kwargs: Any) -> Any:
            return await self._pool.call(name, *args, **kwargs)

        return call


@lru_cache
def get_rpc_pool() -> RpcPool:
    settings = get_settings()
    return RpcPool(settings.rpc_urls, rps=settings.solana_rpc_rps)


def rpc_client() -> FailoverRpcClient:
    return FailoverRpcClient(get_rpc_pool())
