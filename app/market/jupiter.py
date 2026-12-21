"""
Jupiter Swap API V2 quotes. Signing and `/execute` arrive with the signer (live execution).
"""
from dataclasses import dataclass

import httpx

from app.util.rate_limit import RateLimiter

JUPITER_BASE_URL = "https://api.jup.ag"
SOL_MINT = "So11111111111111111111111111111111111111112"
LAMPORTS_PER_SOL = 1_000_000_000


class JupiterError(Exception):
    """Jupiter could not answer. This says nothing about the token itself."""


@dataclass(frozen=True)
class Quote:
    in_amount: int
    out_amount: int


class JupiterClient:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # Free key: 1 request/s. Without a key: 0.5 request/s.
        self.limiter = RateLimiter(1.0 if api_key else 0.5)
        self.headers = {"x-api-key": api_key} if api_key else {}
        self.transport = transport

    async def quote(self, input_mint: str, output_mint: str, amount: int) -> Quote | None:
        """Best quote for swapping `amount` (smallest units), or None if there is no route."""
        await self.limiter.wait()
        params = {"inputMint": input_mint, "outputMint": output_mint, "amount": str(amount)}
        try:
            async with httpx.AsyncClient(
                base_url=JUPITER_BASE_URL,
                headers=self.headers,
                timeout=10.0,
                transport=self.transport,
            ) as client:
                response = await client.get("/swap/v2/order", params=params)
        except httpx.HTTPError as exc:
            raise JupiterError(type(exc).__name__) from exc

        if response.status_code in (400, 404):
            return None
        if response.status_code != 200:
            raise JupiterError(f"HTTP {response.status_code}")
        try:
            body = response.json()
            out_amount = int(body.get("outAmount") or 0)
        except (ValueError, AttributeError) as exc:
            raise JupiterError("unreadable response") from exc
        return Quote(amount, out_amount) if out_amount > 0 else None
