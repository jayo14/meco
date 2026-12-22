"""
The trading wallet: add money, take it out, and the hard limits the signer enforces.

The signer owns every rule here. These routes only translate SOL to lamports and pass it on.
"""
from decimal import Decimal

import base58
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from solders.hash import Hash
from solders.message import Message
from solders.pubkey import Pubkey
from solders.system_program import TransferParams, transfer
from solders.transaction import Transaction
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.auth import owner_wallet
from app.api.state import system_state
from app.config.settings import get_settings
from app.control.audit import audit
from app.database.session import get_db
from app.market.jupiter import LAMPORTS_PER_SOL
from app.security.auth import verify_operator_access
from app.solana.rpc import rpc_client
from app.wallet.signer import SignerClient, SignerError

router = APIRouter(prefix="/wallet", tags=["Trading wallet"])

_LAMPORT_FIELDS = ("max_per_trade", "max_daily_spend", "max_daily_loss", "fee_reserve")


class Amount(BaseModel):
    sol: Decimal = Field(gt=0, le=10_000, decimal_places=9)

    @property
    def lamports(self) -> int:
        return int(self.sol * LAMPORTS_PER_SOL)


class WalletLimits(BaseModel):
    """The signer's limits, in SOL."""

    max_per_trade: Decimal = Field(gt=0, le=1000)
    max_daily_spend: Decimal = Field(gt=0, le=10_000)
    max_daily_loss: Decimal = Field(gt=0, le=10_000)
    max_open_positions: int = Field(ge=1, le=50)
    fee_reserve: Decimal = Field(ge=Decimal("0.01"), le=10)

    def for_signer(self) -> dict:
        values = self.model_dump()
        for name in _LAMPORT_FIELDS:
            values[name] = int(values[name] * LAMPORTS_PER_SOL)
        return values


class SignedLimits(BaseModel):
    limits: WalletLimits
    signature: str | None = Field(default=None, max_length=128)


def get_signer() -> SignerClient:
    path = get_settings().signer_socket
    if not path:
        raise HTTPException(status_code=409, detail="No signer is set up on this server.")
    return SignerClient(path)


async def _ask(signer: SignerClient, cmd: str, **fields) -> dict:
    try:
        return await signer.call(cmd, **fields)
    except SignerError as exc:
        raise HTTPException(status_code=409, detail=f"The signer refused: {exc}") from exc


def _sol(lamports: int) -> float:
    return lamports / LAMPORTS_PER_SOL


@router.get("")
async def wallet() -> dict:
    live = system_state.paper_engine.live
    if not get_settings().signer_socket:
        return {"available": False, "live": live}
    status = await _ask(get_signer(), "status")
    limits = dict(status["limits"])
    for name in _LAMPORT_FIELDS:
        limits[name] = _sol(limits[name])
    return {
        "available": True,
        "live": live,
        "address": status["address"],
        "ready": status["owner"] is not None,
        "balance_sol": _sol(status["balance"]),
        "spent_today_sol": _sol(status["spent_today"]),
        "lost_today_sol": _sol(status["lost_today"]),
        "open_positions": status["open_positions"],
        "limits": limits,
    }


@router.post("/setup")
async def setup(
    caller: str = Depends(verify_operator_access),
    db: AsyncSession = Depends(get_db),
    signer: SignerClient = Depends(get_signer),
) -> dict:
    """Tie the trading wallet to the owner: from now on it pays out to that address only."""
    owner = await owner_wallet(db)
    if owner is None:
        raise HTTPException(status_code=409, detail="Sign in with your wallet first.")
    await _ask(signer, "set_owner", owner=owner)
    await audit(db, caller, "wallet_set_up", {"owner": owner})
    return await wallet()


@router.post("/deposit")
async def deposit(
    body: Amount,
    db: AsyncSession = Depends(get_db),
    signer: SignerClient = Depends(get_signer),
) -> dict:
    """A transfer from the owner to the trading wallet, for Phantom to approve."""
    owner = await owner_wallet(db)
    status = await _ask(signer, "status")
    if owner is None or status["owner"] != owner:
        raise HTTPException(status_code=409, detail="Set up the trading wallet first.")
    source = Pubkey.from_string(owner)
    instruction = transfer(
        TransferParams(
            from_pubkey=source,
            to_pubkey=Pubkey.from_string(status["address"]),
            lamports=body.lamports,
        )
    )
    blockhash: Hash = (await rpc_client().get_latest_blockhash()).value.blockhash
    message = Message.new_with_blockhash([instruction], source, blockhash)
    unsigned = bytes(Transaction.new_unsigned(message))
    return {"transaction": base58.b58encode(unsigned).decode()}


@router.post("/withdraw")
async def withdraw(
    body: Amount,
    caller: str = Depends(verify_operator_access),
    db: AsyncSession = Depends(get_db),
    signer: SignerClient = Depends(get_signer),
) -> dict:
    result = await _ask(signer, "withdraw", lamports=body.lamports)
    await audit(db, caller, "withdrew", {"sol": str(body.sol), **result})
    return result


@router.post("/limits/message")
async def limits_message(
    limits: WalletLimits, signer: SignerClient = Depends(get_signer)
) -> dict:
    return await _ask(signer, "limits_message", limits=limits.for_signer())


@router.put("/limits")
async def set_limits(
    body: SignedLimits,
    caller: str = Depends(verify_operator_access),
    db: AsyncSession = Depends(get_db),
    signer: SignerClient = Depends(get_signer),
) -> dict:
    await _ask(signer, "set_limits", limits=body.limits.for_signer(), signature=body.signature)
    await audit(db, caller, "wallet_limits_changed", body.limits.model_dump(mode="json"))
    return await wallet()
