import httpx

from app.market.jupiter import SOL_MINT, JupiterClient
from app.trading.route_check import RoundTripCheck

TOKEN = "TokenMint1111111111111111111111111111111111"


def _check(sell_out: int | None = None, *, status: int = 200) -> RoundTripCheck:
    def handler(request: httpx.Request) -> httpx.Response:
        if status != 200:
            return httpx.Response(status)
        if request.url.params["inputMint"] == SOL_MINT:
            return httpx.Response(200, json={"outAmount": "1000000"})
        if sell_out is None:
            return httpx.Response(400, json={"error": "no route"})
        return httpx.Response(200, json={"outAmount": str(sell_out)})

    client = JupiterClient("key", transport=httpx.MockTransport(handler))
    client.limiter.interval = 0.0
    return RoundTripCheck(client, probe_sol=0.05, max_loss_pct=15.0)


async def test_accepts_token_that_sells_back_at_a_small_loss():
    assert (await _check(sell_out=48_000_000)(TOKEN)).ok


async def test_rejects_token_that_cannot_be_sold():
    verdict = await _check(sell_out=None)(TOKEN)
    assert not verdict.ok
    assert verdict.reason == "no route to sell"


async def test_rejects_heavy_round_trip_loss():
    assert not (await _check(sell_out=20_000_000)(TOKEN)).ok


async def test_rejects_when_jupiter_cannot_answer():
    verdict = await _check(status=429)(TOKEN)
    assert not verdict.ok
    assert "could not be checked" in verdict.reason
