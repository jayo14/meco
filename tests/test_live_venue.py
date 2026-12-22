import json
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from app.market.jupiter import JupiterClient
from app.trading.live import LiveVenue
from app.wallet.signer import SignerClient, SignerError

MINT = "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm"
WALLET = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"
SOL = 1_000_000_000


class Wallet:
    """Balances that move when Jupiter 'lands' a swap."""

    def __init__(self, *, lands=True, answers=True, refuses=None):
        self.lamports, self.units = SOL, 0
        self.lands, self.answers, self.refuses = lands, answers, refuses
        self.signed = []

    async def call(self, cmd, **fields):
        if cmd == "status":
            limits = {"max_per_trade": SOL // 20, "max_daily_spend": SOL // 2, "fee_reserve": SOL // 50}
            return {
                "address": WALLET, "balance": self.lamports, "limits": limits, "spent_today": 0
            }
        if cmd in ("buy", "sell"):
            if self.refuses:
                raise SignerError(self.refuses)
            self.signed.append((cmd, fields))
            return {"transaction": "signed", "signature": "sig"}
        return {}

    async def get_token_accounts_by_owner_json_parsed(self, owner, opts, commitment):
        info = {"mint": MINT, "tokenAmount": {"amount": str(self.units), "decimals": 6}}
        data = SimpleNamespace(parsed={"info": info})
        item = SimpleNamespace(account=SimpleNamespace(data=data))
        return SimpleNamespace(value=[item] if self.units else [])

    def jupiter(self, request: httpx.Request) -> httpx.Response:
        query = dict(request.url.params)
        if request.method == "GET" and "taker" not in query:
            return httpx.Response(200, json={"outAmount": "200000000"})  # SOL = $200
        if request.method == "GET":
            self.order = query
            out = "5000000000" if query["outputMint"] == MINT else "90000000"
            return httpx.Response(
                200,
                json={"transaction": "tx", "requestId": "r", "outAmount": out,
                      "otherAmountThreshold": "1000"},
            )
        assert json.loads(request.content) == {"signedTransaction": "signed", "requestId": "r"}
        buying = self.order["outputMint"] == MINT
        amount = int(self.order["amount"])
        if self.lands:
            if buying:
                self.lamports -= amount
                self.units += 5_000_000_000
            else:
                self.units -= amount
                self.lamports += 90_000_000
        if not self.answers:
            raise httpx.ReadTimeout("lost")
        out = 5_000_000_000 if buying else 90_000_000
        status = "Success" if self.lands else "Failed"
        return httpx.Response(
            200,
            json={"status": status, "signature": "sig", "code": 0 if self.lands else -1000,
                  "totalInputAmount": str(amount), "totalOutputAmount": str(out)},
        )


def venue(wallet: Wallet) -> LiveVenue:
    client = JupiterClient("key", transport=httpx.MockTransport(wallet.jupiter))
    client.limiter.interval = 0
    live = LiveVenue(client, wallet, rpc=lambda: wallet, confirm_seconds=0, poll_seconds=0)
    live.wallet = WALLET
    return live


@pytest.mark.parametrize("answers", [True, False])
async def test_a_buy_is_filled_whether_or_not_jupiter_answers(answers):
    wallet = Wallet(answers=answers)
    fill = await venue(wallet).buy(MINT, Decimal("10"))

    assert fill.success
    assert fill.executed_size_usd == Decimal("10")  # 0.05 SOL at $200
    assert fill.executed_quantity == Decimal("5000")
    assert fill.executed_price == Decimal("0.002")
    assert wallet.signed == [
        ("buy", {"transaction": "tx", "mint": MINT, "lamports": SOL // 20, "min_tokens": 1000})
    ]
    assert wallet.order["excludeRouters"] == "jupiterz,dflow,okx"


@pytest.mark.parametrize("answers", [True, False])
async def test_a_swap_that_does_not_land_is_a_failure(answers):
    fill = await venue(Wallet(lands=False, answers=answers)).buy(MINT, Decimal("10"))
    assert not fill.success and not fill.outcome_unknown


async def test_a_refusal_from_the_signer_sends_nothing():
    wallet = Wallet(refuses="OverTradeLimit")
    fill = await venue(wallet).buy(MINT, Decimal("10"))
    assert not fill.success and "OverTradeLimit" in fill.failure_reason
    assert wallet.lamports == SOL


async def test_a_partial_sell_sells_that_share_of_what_is_held():
    wallet = Wallet()
    wallet.units = 4_000_000_000
    fill = await venue(wallet).sell(MINT, Decimal("0.5"))

    assert fill.success
    assert fill.executed_quantity == Decimal("2000")
    assert fill.executed_size_usd == Decimal("18")  # 0.09 SOL
    assert wallet.units == 2_000_000_000


async def test_selling_a_token_that_is_not_there_fails():
    fill = await venue(Wallet()).sell(MINT, Decimal("1"))
    assert not fill.success


async def test_an_absent_signer_is_reported(tmp_path):
    with pytest.raises(SignerError):
        await SignerClient(str(tmp_path / "none.sock")).call("status")


async def test_the_largest_buy_follows_the_signer_limits():
    wallet = Wallet()
    assert await venue(wallet).max_buy_usd() == Decimal("9.90")  # 0.05 SOL at $200, less 1%
    wallet.lamports = SOL // 50  # only the fee reserve is left
    assert await venue(wallet).max_buy_usd() == 0
