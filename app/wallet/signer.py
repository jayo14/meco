"""Talks to the signer process over its private socket. The key never enters this process."""
import asyncio
import json


class SignerError(Exception):
    """The signer refused, or could not be reached. Nothing was signed."""


class SignerClient:
    def __init__(self, socket_path: str, timeout: float = 30.0) -> None:
        self.socket_path = socket_path
        self.timeout = timeout

    async def call(self, cmd: str, **fields) -> dict:
        try:
            async with asyncio.timeout(self.timeout):
                reader, writer = await asyncio.open_unix_connection(self.socket_path)
                try:
                    writer.write(json.dumps({"cmd": cmd, **fields}).encode() + b"\n")
                    await writer.drain()
                    reply = json.loads(await reader.readline())
                finally:
                    writer.close()
        except (OSError, TimeoutError, ValueError) as exc:
            raise SignerError(f"the signer did not answer ({type(exc).__name__})") from exc
        if not reply.get("ok"):
            raise SignerError(str(reply.get("error", "refused")))
        return reply.get("result") or {}
