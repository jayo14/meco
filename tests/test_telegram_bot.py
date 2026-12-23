import json
import time
from datetime import timedelta

import httpx
import pytest_asyncio
from sqlalchemy import delete

from app.api.state import MecoSystemState
from app.control.store import CONTROLS, TELEGRAM, load_controls
from app.control.telegram_settings import load_bot_link, new_link_code, save_bot_token
from app.database.models import OperatorStateRecord
from app.database.session import SessionLocal
from app.security.redaction import redact_sensitive_string
from app.telegram.bot import TelegramBot

TOKEN = "123456789:" + "A" * 35
GROUP, OWNER, STRANGER = -100, 7, 8


@pytest_asyncio.fixture
async def bot():
    sent: list[str] = []
    calls: list[dict] = []

    def handler(request):
        sent.append(json.loads(request.content)["text"])
        return httpx.Response(200, json={"ok": True, "result": {}})

    async def ingest(**message):
        calls.append(message)

    bot = TelegramBot(
        MecoSystemState(), SessionLocal, "secret",
        transport=httpx.MockTransport(handler), ingest=ingest,
    )  # fmt: skip
    bot.sent, bot.calls = sent, calls
    async with SessionLocal() as s:
        await save_bot_token(s, TOKEN, "miko_bot", "secret")
    yield bot
    async with SessionLocal() as s:
        await s.execute(
            delete(OperatorStateRecord).where(OperatorStateRecord.key.in_([TELEGRAM, CONTROLS]))
        )
        await s.commit()


async def say(bot, text, user=OWNER, chat=GROUP, age=0):
    async with SessionLocal() as s:
        link = await load_bot_link(s, "secret")
    await bot.handle(
        link,
        {
            "message_id": 1,
            "date": int(time.time()) - age,
            "chat": {"id": chat, "title": "calls"},
            "from": {"id": user},
            "text": text,
        },
    )


async def link_group(bot):
    async with SessionLocal() as s:
        code = await new_link_code(s)
    await say(bot, f"/link {code}")


async def test_nothing_is_read_until_the_group_is_linked(bot):
    await say(bot, "some call")
    await say(bot, "/link wrong")
    assert not bot.calls and not bot.sent
    await link_group(bot)
    await say(bot, "some call")
    await say(bot, "other chat", chat=-999)
    await say(bot, "stale", age=3600)
    assert [c["text"] for c in bot.calls] == ["some call"]


async def test_only_the_owner_can_stop_trading(bot):
    await link_group(bot)
    gateway = bot.state.paper_engine.risk_gateway
    await say(bot, "/stop", user=STRANGER)
    assert not gateway.is_emergency_stop_active
    await say(bot, "/stop@miko_bot")
    assert gateway.is_emergency_stop_active
    assert "STOPPED" in bot.sent[-1]
    async with SessionLocal() as s:
        assert (await load_controls(s))["emergency_stop"]


async def test_a_link_code_works_once(bot):
    async with SessionLocal() as s:
        code = await new_link_code(s)
    await say(bot, f"/link {code}")
    await say(bot, f"/link {code}", user=STRANGER, chat=-5)
    async with SessionLocal() as s:
        link = await load_bot_link(s, "secret")
    assert (link.chat_id, link.user_id) == (GROUP, OWNER)


def test_bot_tokens_are_removed_from_logs():
    line = f"POST https://api.telegram.org/bot{TOKEN}/getUpdates"
    assert TOKEN not in redact_sensitive_string(line)


async def test_reports_say_when_the_money_is_real(bot):
    assert "(practice)" in bot.status_text()
    bot.state.paper_engine.live = True
    assert "(real money)" in bot.status_text()
    bot._day -= timedelta(days=1)
    bot._report_new_day()
    assert bot._outbox.get_nowait().startswith("Real money results for ")
