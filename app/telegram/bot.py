"""
The Miko group bot: reads contract addresses from the linked group, reports trades and takes
/status and /stop from the owner. It can never start trading or change a limit.

Telegram does not deliver other bots' messages to a bot; use the channel reader for those.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx

from app.api.state import MecoSystemState
from app.control.store import save_controls
from app.control.telegram_settings import BotLink, load_bot_link, redeem_link_code
from app.telegram.ingest import ingest_message

logger = logging.getLogger("meco.telegram.bot")

API = "https://api.telegram.org"
# After downtime Telegram redelivers old messages; calls this old are not worth acting on.
MAX_CALL_AGE = timedelta(minutes=5)


async def call_api(token: str, method: str, transport=None, **params):
    """One Bot API call. Errors never carry the URL, because the URL holds the token."""
    try:
        async with httpx.AsyncClient(timeout=40, transport=transport) as client:
            reply = await client.post(f"{API}/bot{token}/{method}", json=params)
        body = reply.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise TelegramError(type(exc).__name__) from None
    if not body.get("ok"):
        raise TelegramError(str(body.get("description", reply.status_code)))
    return body["result"]


class TelegramError(Exception):
    pass


class TelegramBot:
    def __init__(
        self,
        state: MecoSystemState,
        session_factory,
        secret: str,
        *,
        transport=None,
        ingest=ingest_message,
    ) -> None:
        self.state = state
        self.session_factory = session_factory
        self.secret = secret
        self.transport = transport
        self.ingest = ingest
        self._outbox: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._offset = 0
        self._token = ""
        self._day = datetime.now(timezone.utc).date()

    def notify(self, text: str) -> None:
        """Queue a message for the group. Never blocks or fails a trade."""
        if not self._outbox.full():
            self._outbox.put_nowait(text)

    async def run(self) -> None:
        await asyncio.gather(self._poll_forever(), self._send_forever())

    async def _link(self) -> BotLink | None:
        async with self.session_factory() as session:
            return await load_bot_link(session, self.secret)

    async def _poll_forever(self) -> None:
        while True:
            try:
                link = await self._link()
                if link is None:
                    await asyncio.sleep(5)
                    continue
                await self.poll_once(link)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Telegram polling failed: %s", exc)
                await asyncio.sleep(10)

    async def _send_forever(self) -> None:
        while True:
            self._report_new_day()
            try:
                text = await asyncio.wait_for(self._outbox.get(), timeout=60)
            except TimeoutError:
                continue
            try:
                link = await self._link()
                if link and link.chat_id:
                    await self._send(link, link.chat_id, text)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Telegram message not sent: %s", exc)

    def _report_new_day(self) -> None:
        today = datetime.now(timezone.utc).date()
        if today == self._day:
            return
        account = self.state.paper_engine.account
        result = account.daily_realised_pnl.get(self._day.isoformat(), 0)
        self.notify(f"Practice results for {self._day}: ${result} realised.")
        self._day = today

    async def _send(self, link: BotLink, chat_id: int, text: str) -> None:
        await call_api(link.token, "sendMessage", self.transport, chat_id=chat_id, text=text)

    async def poll_once(self, link: BotLink) -> None:
        if link.token != self._token:
            self._token, self._offset = link.token, 0
        updates = await call_api(
            link.token,
            "getUpdates",
            self.transport,
            offset=self._offset,
            timeout=25,
            allowed_updates=["message", "channel_post"],
        )
        for update in updates:
            self._offset = update["update_id"] + 1
            message = update.get("message") or update.get("channel_post")
            if message and message.get("text"):
                await self.handle(await self._link() or link, message)

    async def handle(self, link: BotLink, message: dict) -> None:
        chat_id = message["chat"]["id"]
        user_id = (message.get("from") or {}).get("id")
        text = message["text"].strip()
        command, _, argument = text.partition(" ")
        command = command.split("@")[0].lower()

        if command == "/link" and user_id:
            async with self.session_factory() as session:
                linked = await redeem_link_code(session, argument.strip(), chat_id, user_id)
            if linked:
                await self._send(link, chat_id, "Linked. Miko will read calls and report here.")
            return
        if chat_id != link.chat_id:
            return
        if command in ("/status", "/stop"):
            if user_id != link.user_id:
                return
            if command == "/stop":
                await self._stop()
            await self._send(link, chat_id, self.status_text())
            return

        sent = datetime.fromtimestamp(message["date"], tz=timezone.utc)
        if datetime.now(timezone.utc) - sent > MAX_CALL_AGE:
            return
        await self.ingest(
            chat_id=chat_id,
            message_id=message["message_id"],
            text=text,
            date=sent,
            source_name=message["chat"].get("title"),
            source_username=message["chat"].get("username"),
        )

    async def _stop(self) -> None:
        self.state.paper_engine.trigger_emergency_stop("Stopped from Telegram.")
        async with self.session_factory() as session:
            await save_controls(session, self.state.export_controls())
        self.state.log_event("CRITICAL", "Trading stopped from Telegram.")

    def status_text(self) -> str:
        engine = self.state.paper_engine
        stopped = engine.risk_gateway.is_emergency_stop_active
        paused = self.state.is_paper_trading_paused
        snapshot = engine.get_portfolio_snapshot()
        return (
            f"Miko is {'STOPPED' if stopped else 'paused' if paused else 'running'} (practice).\n"
            f"Open trades: {len(engine.position_manager.open_positions)}\n"
            f"Balance: ${snapshot.net_equity}\n"
            f"Realised so far: ${snapshot.realised_pnl}"
        )
