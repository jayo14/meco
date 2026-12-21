import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from solana.rpc.async_api import AsyncClient
from solders.pubkey import Pubkey
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Token, TokenHolderSnapshot
from app.solana.rpc import rpc_client as open_rpc

logger = logging.getLogger("meco.intelligence.holders")


@dataclass
class HolderEntry:
    address: str
    amount: int
    decimals: int
    ui_amount: float
    pct_of_supply: float
    is_known_pool_or_curve: bool = False
    confidence: float = 1.0
    evidence: str = "rpc_token_largest_accounts_by_owner"


async def fetch_token_largest_accounts(
    mint_address: str,
    rpc_client: AsyncClient,
    total_supply: int | None = None,
) -> list[HolderEntry]:
    """
    The largest holders of a mint, one entry per owning wallet, largest first.

    RPC returns token accounts, so their owners are looked up. An owner that is not on the ed25519
    curve is a program address (bonding curve, AMM vault, locker), not a person's wallet.
    Returns [] when anything cannot be read: unknown is better than wrong.
    """
    try:
        mint = Pubkey.from_string(mint_address)
        largest = (await rpc_client.get_token_largest_accounts(mint)).value
        if not largest:
            return []
        supply = total_supply or int((await rpc_client.get_token_supply(mint)).value.amount)
        if supply <= 0:
            return []
        accounts = (await rpc_client.get_multiple_accounts([a.address for a in largest])).value

        amounts: dict[Pubkey, int] = {}
        for balance, account in zip(largest, accounts, strict=True):
            if account is None:
                continue
            # SPL token account layout: mint (32 bytes), then owner (32 bytes).
            owner = Pubkey.from_bytes(bytes(account.data)[32:64])
            amounts[owner] = amounts.get(owner, 0) + int(balance.amount.amount)

        decimals = largest[0].amount.decimals
        entries = [
            HolderEntry(
                address=str(owner),
                amount=amount,
                decimals=decimals,
                ui_amount=amount / 10**decimals,
                pct_of_supply=round(min(100.0, amount / supply * 100.0), 2),
                is_known_pool_or_curve=not owner.is_on_curve(),
            )
            for owner, amount in amounts.items()
        ]
        entries.sort(key=lambda h: h.amount, reverse=True)
        return entries
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed fetching largest accounts for %s: %s", mint_address, type(exc).__name__)
        return []


async def capture_token_holder_snapshot(
    session: AsyncSession,
    *,
    token: Token,
    rpc_client: AsyncClient | None = None,
    deployer_address: str | None = None,
    entries_override: list[HolderEntry] | None = None,
) -> TokenHolderSnapshot:
    """
    Capture a point-in-time snapshot of the token's top holder concentration
    and deployer balances. Persists TokenHolderSnapshot.
    """
    entries = entries_override
    if entries is None:
        if rpc_client is not None:
            entries = await fetch_token_largest_accounts(token.mint_address, rpc_client, token.total_supply)
        else:
            async with open_rpc() as client:
                entries = await fetch_token_largest_accounts(token.mint_address, client, token.total_supply)

    # Concentration counts wallets only: pool and curve reserves are not anyone's holding.
    wallets = [h for h in entries if not h.is_known_pool_or_curve]
    top10_pct = round(sum(h.pct_of_supply for h in wallets[:10]), 2) if entries else None
    top20_pct = round(sum(h.pct_of_supply for h in wallets[:20]), 2) if entries else None

    deployer_address = deployer_address or token.deployer_address
    deployer_pct = next(
        (h.pct_of_supply for h in entries if h.address == deployer_address), None
    )

    now = datetime.now(timezone.utc)
    serialized_holders = [
        {
            "address": h.address,
            "amount": h.amount,
            "decimals": h.decimals,
            "ui_amount": h.ui_amount,
            "pct_of_supply": h.pct_of_supply,
            "is_known_pool": h.is_known_pool_or_curve,
            "confidence": h.confidence,
            "evidence": h.evidence,
        }
        for h in entries
    ]

    snapshot = TokenHolderSnapshot(
        token_id=token.id,
        mint_address=token.mint_address,
        total_holders_count=len(wallets) if entries else None,
        top10_concentration_pct=top10_pct,
        top20_concentration_pct=top20_pct,
        deployer_address=deployer_address,
        deployer_holding_pct=deployer_pct,
        top_holders=serialized_holders,
        observed_at=now,
        created_at=now,
    )
    session.add(snapshot)

    token.updated_at = now

    await session.flush()
    await session.refresh(snapshot)

    logger.info(
        "HOLDER SNAPSHOT CAPTURED | mint=%s | top_accounts=%s | top10_pct=%s%% | top20_pct=%s%%",
        token.mint_address,
        len(entries),
        top10_pct,
        top20_pct,
    )
    return snapshot
