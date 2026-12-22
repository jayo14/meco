from types import SimpleNamespace

from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.rpc.responses import GetTokenLargestAccountsResp

from app.intelligence.holders import fetch_token_largest_accounts

MINT = "So11111111111111111111111111111111111111112"


class _FakeRpc:
    def __init__(self, holdings: list[tuple[Pubkey, int]], supply: int) -> None:
        self.holdings, self.supply = holdings, supply

    async def get_token_largest_accounts(self, mint):
        rows = ",".join(
            f'{{"address":"{Keypair().pubkey()}","amount":"{amount}","decimals":6,'
            f'"uiAmount":null,"uiAmountString":"0"}}'
            for _, amount in self.holdings
        )
        return GetTokenLargestAccountsResp.from_json(
            f'{{"jsonrpc":"2.0","id":1,"result":{{"context":{{"slot":1}},"value":[{rows}]}}}}'
        )

    async def get_token_supply(self, mint):
        return SimpleNamespace(value=SimpleNamespace(amount=str(self.supply)))

    async def get_multiple_accounts(self, addresses):
        data = [bytes(32) + bytes(owner) + bytes(101) for owner, _ in self.holdings]
        return SimpleNamespace(value=[SimpleNamespace(data=d) for d in data])


async def test_groups_by_wallet_and_marks_program_owned_reserves():
    wallet = Keypair().pubkey()
    curve, _bump = Pubkey.find_program_address([b"bonding-curve"], Keypair().pubkey())
    rpc = _FakeRpc([(curve, 600), (wallet, 100), (wallet, 50)], supply=1000)

    holders = await fetch_token_largest_accounts(MINT, rpc)

    assert [(h.address, h.pct_of_supply, h.is_known_pool_or_curve) for h in holders] == [
        (str(curve), 60.0, True),
        (str(wallet), 15.0, False),
    ]


async def test_unreadable_accounts_give_no_holders():
    class _Broken(_FakeRpc):
        async def get_multiple_accounts(self, addresses):
            raise RuntimeError("rpc down")

    assert await fetch_token_largest_accounts(MINT, _Broken([(Keypair().pubkey(), 1)], 10)) == []
