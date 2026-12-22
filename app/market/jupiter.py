"""
Jupiter Swap API V2: quotes, orders and execution. Signing happens in the signer process.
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


@dataclass(frozen=True)
class Order:
    transaction: str  # base64, unsigned
    request_id: str
    out_amount: int
    min_out: int  # after slippage


@dataclass(frozen=True)
class Execution:
    success: bool
    signature: str | None
    input_amount: int
    output_amount: int
    error: str | None = None


# Only routes whose transaction needs no other signer, so the signer can check all of it.
EXCLUDED_ROUTERS = "jupiterz,dflow,okx"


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

    async def _call(self, method: str, path: str, **request) -> httpx.Response:
        await self.limiter.wait()
        try:
            async with httpx.AsyncClient(
                base_url=JUPITER_BASE_URL,
                headers=self.headers,
                timeout=30.0 if method == "POST" else 10.0,
                transport=self.transport,
            ) as client:
                return await client.request(method, path, **request)
        except httpx.HTTPError as exc:
            raise JupiterError(type(exc).__name__) from exc

    async def _order_body(self, params: dict) -> dict | None:
        """The `/order` reply, or None if there is no route."""
        response = await self._call("GET", "/swap/v2/order", params=params)
        if response.status_code in (400, 404):
            return None
        if response.status_code != 200:
            raise JupiterError(f"HTTP {response.status_code}")
        try:
            body = response.json()
            int(body.get("outAmount") or 0)
        except (ValueError, AttributeError) as exc:
            raise JupiterError("unreadable response") from exc
        return body

    async def quote(self, input_mint: str, output_mint: str, amount: int) -> Quote | None:
        """Best quote for swapping `amount` (smallest units), or None if there is no route."""
        body = await self._order_body(
            {"inputMint": input_mint, "outputMint": output_mint, "amount": str(amount)}
        )
        out_amount = int((body or {}).get("outAmount") or 0)
        return Quote(amount, out_amount) if out_amount > 0 else None

    async def order(
        self, input_mint: str, output_mint: str, amount: int, taker: str, slippage_bps: int
    ) -> Order | None:
        """A swap ready to sign, or None if there is no route."""
        body = await self._order_body(
            {
                "inputMint": input_mint,
                "outputMint": output_mint,
                "amount": str(amount),
                "taker": taker,
                "slippageBps": str(slippage_bps),
                "excludeRouters": EXCLUDED_ROUTERS,
            }
        )
        if body is None:
            return None
        if not body.get("transaction"):
            raise JupiterError(str(body.get("errorMessage") or "no transaction was built"))
        try:
            return Order(
                body["transaction"],
                body["requestId"],
                int(body["outAmount"]),
                int(body["otherAmountThreshold"]),
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise JupiterError("unreadable response") from exc

    async def execute(self, signed_transaction: str, request_id: str) -> Execution:
        """Send a signed order. An error here does not mean the swap did not happen."""
        response = await self._call(
            "POST",
            "/swap/v2/execute",
            json={"signedTransaction": signed_transaction, "requestId": request_id},
        )
        if response.status_code != 200:
            raise JupiterError(f"HTTP {response.status_code}")
        try:
            body = response.json()
            success = body["status"] == "Success"
            return Execution(
                success,
                body.get("signature"),
                int(body.get("totalInputAmount") or 0),
                int(body.get("totalOutputAmount") or 0),
                None if success else str(body.get("error") or f"code {body.get('code')}"),
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise JupiterError("unreadable response") from exc
