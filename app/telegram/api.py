"""Telegram Bot API calls."""
import httpx

API = "https://api.telegram.org"


class TelegramError(Exception):
    pass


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
