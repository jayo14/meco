"""
Real swaps: Jupiter builds them, the signer checks and signs them, Jupiter lands them.

A swap is only reported as filled or failed once that is known. If Jupiter's answer is lost or
negative, the wallet's own balances decide.
"""
import asyncio
import logging
import time
from decimal import ROUND_DOWN, Decimal

from solana.rpc.commitment import Confirmed
from solana.rpc.models import TokenAccountOpts
from solders.pubkey import Pubkey

from app.market.jupiter import LAMPORTS_PER_SOL, SOL_MINT, JupiterClient, JupiterError
from app.solana.rpc import rpc_client
from app.trading.models import ExecutionResult, OrderSide
from app.wallet.signer import SignerClient, SignerError

logger = logging.getLogger("meco.trading.live")

USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDC_UNITS = 1_000_000
TOKEN_PROGRAMS = (
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
)


class LiveVenue:
    def __init__(
        self,
        jupiter: JupiterClient,
        signer: SignerClient,
        *,
        rpc=rpc_client,
        buy_slippage_bps: int = 1000,
        sell_slippage_bps: int = 2000,
        confirm_seconds: float = 90.0,
        poll_seconds: float = 3.0,
    ) -> None:
        self.jupiter = jupiter
        self.signer = signer
        self.rpc = rpc
        self.buy_slippage_bps = buy_slippage_bps
        self.sell_slippage_bps = sell_slippage_bps
        self.confirm_seconds = confirm_seconds
        self.poll_seconds = poll_seconds
        self.wallet = ""
        self._sol_price: tuple[float, Decimal] | None = None

    async def connect(self, owner: str) -> None:
        """Learn the trading wallet's address and make sure it pays out to `owner` only."""
        await self.signer.call("set_owner", owner=owner)  # refuses a different owner
        self.wallet = (await self.signer.call("status"))["address"]

    async def set_stopped(self, stopped: bool) -> None:
        """While stopped the signer refuses every buy. Selling still works."""
        await self.signer.call("stop" if stopped else "resume")

    # ------------------------------------------------------------------ balances

    async def sol_usd(self) -> Decimal:
        if self._sol_price is None or time.monotonic() - self._sol_price[0] > 30:
            quote = await self.jupiter.quote(SOL_MINT, USDC_MINT, LAMPORTS_PER_SOL)
            if quote is None:
                raise JupiterError("no SOL price")
            self._sol_price = (time.monotonic(), Decimal(quote.out_amount) / USDC_UNITS)
        return self._sol_price[1]

    async def lamports(self) -> int:
        return int((await self.signer.call("status"))["balance"])

    async def wallet_usd(self) -> Decimal:
        return Decimal(await self.lamports()) / LAMPORTS_PER_SOL * await self.sol_usd()

    async def max_buy_usd(self) -> Decimal:
        """The largest buy the signer would accept now, a little under to absorb price moves."""
        status = await self.signer.call("status")
        limits = status["limits"]
        lamports = min(
            limits["max_per_trade"],
            limits["max_daily_spend"] - status["spent_today"],
            status["balance"] - limits["fee_reserve"],
        )
        value = Decimal(max(lamports, 0)) / LAMPORTS_PER_SOL * await self.sol_usd()
        return (value * Decimal("0.99")).quantize(Decimal("0.01"), rounding=ROUND_DOWN)

    async def _accounts(self, opts: TokenAccountOpts) -> list[dict]:
        reply = await self.rpc().get_token_accounts_by_owner_json_parsed(
            Pubkey.from_string(self.wallet), opts, commitment=Confirmed
        )
        return [item.account.data.parsed["info"] for item in reply.value]

    async def token_balance(self, mint: str) -> tuple[int, int]:
        """(smallest units held, decimals)."""
        infos = await self._accounts(TokenAccountOpts(mint=Pubkey.from_string(mint)))
        amounts = [info["tokenAmount"] for info in infos]
        decimals = int(amounts[0]["decimals"]) if amounts else 0
        return sum(int(a["amount"]) for a in amounts), decimals

    async def holdings(self) -> set[str]:
        """Mints the wallet holds any amount of."""
        held: set[str] = set()
        for program in TOKEN_PROGRAMS:
            infos = await self._accounts(
                TokenAccountOpts(program_id=Pubkey.from_string(program))
            )
            held.update(i["mint"] for i in infos if int(i["tokenAmount"]["amount"]) > 0)
        return held - {SOL_MINT}

    # ------------------------------------------------------------------ swaps

    async def buy(self, mint: str, size_usd: Decimal) -> ExecutionResult:
        try:
            price = await self.sol_usd()
            lamports = int(size_usd / price * LAMPORTS_PER_SOL)
            held_before, _ = await self.token_balance(mint)
            sol_before = await self.lamports()
            order = await self.jupiter.order(
                SOL_MINT, mint, lamports, self.wallet, self.buy_slippage_bps
            )
            if order is None:
                return _failed(OrderSide.BUY, size_usd, "no route to buy")
            signed = await self.signer.call(
                "buy",
                transaction=order.transaction,
                mint=mint,
                lamports=lamports,
                min_tokens=order.min_out,
            )
        except Exception as exc:
            return _failed(OrderSide.BUY, size_usd, f"not sent: {_reason(exc)}")

        sent = await self._send(signed["transaction"], order.request_id)
        held, decimals = await self._settled(mint, lambda now: now > held_before, sent)
        if held is None:
            return _failed(OrderSide.BUY, size_usd, "sent, result unknown", unknown=True)
        if held <= held_before:
            return _failed(OrderSide.BUY, size_usd, f"did not land: {sent.error}")
        spent = sent.input_amount if sent.success else sol_before - await self.lamports()
        return _filled(OrderSide.BUY, spent, price, held - held_before, decimals, signed)

    async def sell(self, mint: str, fraction: Decimal) -> ExecutionResult:
        zero = Decimal(0)
        try:
            price = await self.sol_usd()
            held_before, decimals = await self.token_balance(mint)
            amount = held_before if fraction >= 1 else int(held_before * fraction)
            if amount <= 0:
                return _failed(OrderSide.SELL, zero, "the wallet holds none of this token")
            sol_before = await self.lamports()
            order = await self.jupiter.order(
                mint, SOL_MINT, amount, self.wallet, self.sell_slippage_bps
            )
            if order is None:
                return _failed(OrderSide.SELL, zero, "no route to sell")
            signed = await self.signer.call(
                "sell",
                transaction=order.transaction,
                mint=mint,
                tokens=amount,
                min_lamports=order.min_out,
            )
        except Exception as exc:
            return _failed(OrderSide.SELL, zero, f"not sent: {_reason(exc)}")

        sent = await self._send(signed["transaction"], order.request_id)
        held, _ = await self._settled(mint, lambda now: now < held_before, sent)
        if held is None:
            return _failed(OrderSide.SELL, zero, "sent, result unknown", unknown=True)
        if held >= held_before:
            return _failed(OrderSide.SELL, zero, f"did not land: {sent.error}")
        received = sent.output_amount if sent.success else await self.lamports() - sol_before
        return _filled(OrderSide.SELL, received, price, held_before - held, decimals, signed)

    async def _send(self, transaction: str, request_id: str):
        try:
            return await self.jupiter.execute(transaction, request_id)
        except JupiterError as exc:
            return _Unanswered(error=str(exc))

    async def _settled(self, mint: str, changed, sent) -> tuple[int | None, int]:
        """
        The balance once the swap's effect shows, or after waiting as long as the transaction could
        still land. None if the balance could never be read.
        """
        deadline = time.monotonic() + self.confirm_seconds
        held, decimals = None, 0
        while True:
            try:
                held, decimals = await self.token_balance(mint)
                if changed(held):
                    return held, decimals
            except Exception as exc:
                logger.warning("Could not read the balance of %s: %s", mint, type(exc).__name__)
                held = None
            if time.monotonic() >= deadline:
                return held, decimals
            await asyncio.sleep(self.poll_seconds)


class _Unanswered:
    success = False
    input_amount = output_amount = 0

    def __init__(self, error: str) -> None:
        self.error = error


def _reason(exc: Exception) -> str:
    # Only our own errors are worth quoting; others may carry provider URLs with keys.
    return str(exc) if isinstance(exc, JupiterError | SignerError) else type(exc).__name__


def _failed(
    side: OrderSide, size_usd: Decimal, reason: str, unknown: bool = False
) -> ExecutionResult:
    return ExecutionResult(
        success=False,
        side=side,
        requested_size_usd=size_usd,
        requested_price=Decimal(0),
        failure_reason=reason,
        outcome_unknown=unknown,
    )


def _filled(
    side: OrderSide, lamports: int, sol_usd: Decimal, units: int, decimals: int, signed: dict
) -> ExecutionResult:
    value = (Decimal(lamports) / LAMPORTS_PER_SOL * sol_usd).quantize(Decimal("0.000001"))
    quantity = Decimal(units) / (Decimal(10) ** decimals)
    price = value / quantity
    # Network and swap fees are already inside what was paid or received.
    return ExecutionResult(
        success=True,
        side=side,
        requested_size_usd=value,
        executed_size_usd=value,
        executed_quantity=quantity,
        requested_price=price,
        executed_price=price,
        assumptions_logged={"signature": signed.get("signature")},
    )
