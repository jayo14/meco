import asyncio
import logging

from telethon import TelegramClient, events

from app.config.settings import get_settings
from app.market.observer import recover_pending_observations
from app.security.redaction import setup_secure_logging
from app.telegram.ingest import ingest_message

logging.basicConfig(
    format="[%(levelname)s %(asctime)s] %(name)s: %(message)s",
    level=logging.INFO,
)
setup_secure_logging()

logger = logging.getLogger("meco.telegram")

settings = get_settings()

if not settings.telegram_api_id or not settings.telegram_api_hash:
    raise SystemExit(
        "TELEGRAM_API_ID and TELEGRAM_API_HASH must be set (see .env.example) "
        "to run the Telegram listener."
    )

client = TelegramClient(
    settings.telegram_session_name,
    settings.telegram_api_id,
    settings.telegram_api_hash,
)


@client.on(events.NewMessage)
async def handle_new_message(event: events.NewMessage.Event) -> None:
    try:
        await process_new_message(event)

    except Exception:
        logger.exception(
            "UNHANDLED MESSAGE PROCESSING ERROR | chat_id=%s | message_id=%s",
            event.chat_id,
            getattr(event.message, "id", None),
        )


async def process_new_message(
    event: events.NewMessage.Event,
) -> None:
    message = event.message

    if not message.text:
        return

    if event.chat_id not in settings.telegram_channel_ids:
        logger.info(
            "IGNORED MESSAGE | chat_id=%s | message_id=%s",
            event.chat_id,
            message.id,
        )
        return

    chat = await event.get_chat()
    await ingest_message(
        chat_id=event.chat_id,
        message_id=message.id,
        text=message.text,
        date=message.date,
        source_name=getattr(chat, "title", None),
        source_username=getattr(chat, "username", None),
        views=getattr(message, "views", 0) or 0,
        forwards=getattr(message, "forwards", 0) or 0,
    )


async def main() -> None:
    logger.info("Starting Meco Telegram listener...")

    backoff = 2
    while True:
        try:
            if not client.is_connected():
                await client.start()

            me = await client.get_me()
            backoff = 2  # reset backoff on successful connect

            logger.info(
                "Authenticated as: %s",
                getattr(me, "username", None) or getattr(me, "first_name", "Unknown"),
            )
            try:
                recovered = await recover_pending_observations()
                if recovered > 0:
                    logger.info("Durable checkpoint recovery: %s pending observations queued", recovered)
            except Exception as e:
                logger.warning("Observation checkpoint recovery failed: %s", e)

            logger.info("Listening for Telegram messages...")

            await client.run_until_disconnected()
            logger.warning("Telegram client disconnected. Attempting reconnect...")

        except asyncio.CancelledError:
            logger.info("Shutdown signal received. Stopping Meco listener cleanly...")
            break
        except Exception:
            logger.exception(
                "Connection error occurred. Retrying in %ss...", backoff
            )
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


if __name__ == "__main__":
    asyncio.run(main())
