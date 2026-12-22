"""
Pre-entry check that a token can be bought and then sold back at a tolerable loss.

It checks routes and price, not the chain: freeze authority and transfer hooks are covered by the
security audit. Any doubt, including Jupiter being unreachable, rejects the entry.
"""
from dataclasses import dataclass

from app.market.jupiter import LAMPORTS_PER_SOL, SOL_MINT, JupiterClient, JupiterError


@dataclass(frozen=True)
class RouteVerdict:
    ok: bool
    reason: str


class RoundTripCheck:
    def __init__(
        self,
        jupiter: JupiterClient,
        *,
        probe_sol: float = 0.05,
        max_loss_pct: float = 15.0,
    ) -> None:
        self.jupiter = jupiter
        self.probe_lamports = int(probe_sol * LAMPORTS_PER_SOL)
        self.max_loss_pct = max_loss_pct

    async def __call__(self, mint: str) -> RouteVerdict:
        try:
            buy = await self.jupiter.quote(SOL_MINT, mint, self.probe_lamports)
            if buy is None:
                return RouteVerdict(False, "no route to buy")
            sell = await self.jupiter.quote(mint, SOL_MINT, buy.out_amount)
            if sell is None:
                return RouteVerdict(False, "no route to sell")
        except JupiterError as exc:
            return RouteVerdict(False, f"route could not be checked ({exc})")

        loss_pct = (1 - sell.out_amount / self.probe_lamports) * 100
        if loss_pct > self.max_loss_pct:
            return RouteVerdict(False, f"buying then selling loses {loss_pct:.0f}%")
        return RouteVerdict(True, f"round trip costs {loss_pct:.1f}%")
