"""The wallet routes against the real signer binary, with a stand-in chain."""
import base64
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import base58
import pytest
from httpx import ASGITransport, AsyncClient
from solders.hash import Hash
from solders.keypair import Keypair
from solders.transaction import Transaction
from sqlalchemy import delete, select

from app.api.app import app
from app.api.routes import wallet as wallet_routes
from app.config.settings import get_settings
from app.control.store import OWNER, save_state
from app.database.models import AuditLogRecord, OperatorStateRecord
from app.database.session import SessionLocal
from app.wallet.signer import SignerClient

SIGNER = Path(__file__).resolve().parents[1] / "signer" / "target" / "debug" / "miko-signer"
pytestmark = pytest.mark.skipif(not SIGNER.exists(), reason="build the signer: cargo build")

BLOCKHASH = str(Hash.new_unique())


class Chain(BaseHTTPRequestHandler):
    sent: ClassVar[list[bytes]] = []

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["content-length"])))
        method = request["method"]
        if method == "getMultipleAccounts":
            account = {"lamports": 2_000_000_000, "owner": "1" * 32, "data": ["", "base64"]}
            result = {"value": [account for _ in request["params"][0]]}
        elif method == "getLatestBlockhash":
            result = {"value": {"blockhash": BLOCKHASH}}
        else:
            self.sent.append(base64.b64decode(request["params"][0]))
            result = "signature"
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def signer(monkeypatch, tmp_path):
    chain = ThreadingHTTPServer(("127.0.0.1", 0), Chain)
    threading.Thread(target=chain.serve_forever, daemon=True).start()
    # A Unix socket path is limited to about 100 characters.
    socket = Path("/tmp") / f"miko-{uuid.uuid4().hex[:8]}.sock"
    process = subprocess.Popen(
        [str(SIGNER)],
        env={
            "SIGNER_DIR": str(tmp_path),
            "SIGNER_SOCKET": str(socket),
            "SIGNER_PASSPHRASE": "a long enough passphrase",
            "SOLANA_RPC_URL": f"http://127.0.0.1:{chain.server_port}",
            "PATH": os.environ.get("PATH", ""),
            "NO_PROXY": "127.0.0.1",
        },
        stdout=subprocess.DEVNULL,
    )
    for _ in range(100):
        if socket.exists():
            break
        time.sleep(0.05)
    monkeypatch.setattr(get_settings(), "signer_socket", str(socket))
    monkeypatch.setattr(get_settings(), "api_auth_token", "operator-token-for-tests")

    async def blockhash():
        return SimpleNamespace(value=SimpleNamespace(blockhash=Hash.from_string(BLOCKHASH)))

    monkeypatch.setattr(
        wallet_routes, "rpc_client",
        lambda: SimpleNamespace(get_latest_blockhash=blockhash),
    )
    yield Chain
    process.terminate()
    process.wait(timeout=5)
    chain.shutdown()
    socket.unlink(missing_ok=True)
    shutil.rmtree(tmp_path, ignore_errors=True)


async def test_set_up_fund_limit_and_withdraw(signer):
    owner = Keypair()
    async with SessionLocal() as session:
        await session.execute(delete(OperatorStateRecord).where(OperatorStateRecord.key == OWNER))
        await save_state(session, OWNER, {"wallet": str(owner.pubkey())})

    headers = {"X-API-Key": "operator-token-for-tests"}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        assert (await client.post("/api/wallet/deposit", json={"sol": 1})).status_code == 409
        status = (await client.post("/api/wallet/setup")).json()
        assert status["ready"] and status["balance_sol"] == 2.0
        assert status["limits"]["max_per_trade"] == 0.05

        deposit = (await client.post("/api/wallet/deposit", json={"sol": "0.5"})).json()
        transaction = Transaction.from_bytes(base58.b58decode(deposit["transaction"]))
        keys = transaction.message.account_keys
        assert keys[0] == owner.pubkey() and str(keys[1]) == status["address"]

        # Raising a hard limit needs the owner's own signature over the signer's text.
        higher = {**status["limits"], "max_per_trade": 0.2}
        refused = await client.put("/api/wallet/limits", json={"limits": higher})
        assert refused.status_code == 409
        message = (await client.post("/api/wallet/limits/message", json=higher)).json()["message"]
        signature = base64.b64encode(bytes(owner.sign_message(message.encode()))).decode()
        raised = await client.put(
            "/api/wallet/limits", json={"limits": higher, "signature": signature}
        )
        assert raised.json()["limits"]["max_per_trade"] == 0.2

        assert (await client.post("/api/wallet/withdraw", json={"sol": 5})).status_code == 409
        assert (await client.post("/api/wallet/withdraw", json={"sol": 1})).status_code == 200

    # The signed withdrawal pays the owner, and nobody else.
    withdrawal = Transaction.from_bytes(signer.sent[-1])
    withdrawal.verify()
    assert withdrawal.message.account_keys[1] == owner.pubkey()

    async with SessionLocal() as session:
        actions = (
            await session.execute(select(AuditLogRecord.action).order_by(AuditLogRecord.id.desc()))
        ).scalars().all()
        await session.execute(delete(OperatorStateRecord).where(OperatorStateRecord.key == OWNER))
        await session.commit()
    assert actions[:3] == ["withdrew", "wallet_limits_changed", "wallet_set_up"]


def test_the_signer_stops_without_a_passphrase(tmp_path):
    result = subprocess.run(
        [str(SIGNER)],
        env={"SIGNER_DIR": str(tmp_path), "SIGNER_SOCKET": str(tmp_path / "s"),
             "SOLANA_RPC_URL": "http://127.0.0.1:1"},
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 1 and "SIGNER_PASSPHRASE" in result.stderr


async def test_the_signer_remembers_a_stop(signer):
    client = SignerClient(get_settings().signer_socket)
    await client.call("set_owner", owner=str(Keypair().pubkey()))
    await client.call("stop")
    assert (await client.call("status"))["stopped"]
    await client.call("resume")
    assert not (await client.call("status"))["stopped"]
