"""AI provider settings saved from the web client. They take precedence over MECO_LLM_*."""
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm.client import LLMClient
from app.agents.llm.models import LLMConfig
from app.control.store import LLM, load_state, save_state
from app.security.secretbox import decrypt, encrypt


class LLMSettings(BaseModel):
    api_base: str = Field(max_length=300)
    model: str = Field(min_length=1, max_length=128)
    fast_model: str = Field(default="", max_length=128)
    strong_model: str = Field(default="", max_length=128)

    @field_validator("api_base")
    @classmethod
    def _must_be_private_on_the_wire(cls, value: str) -> str:
        url = urlsplit(value.strip().rstrip("/"))
        local = url.hostname in ("localhost", "127.0.0.1")
        if url.scheme != "https" and not (url.scheme == "http" and local):
            raise ValueError("Use an https:// address, so your key is not sent in clear text.")
        return url.geturl()


class NeedsKey(ValueError):
    pass


def _config(settings: LLMSettings, api_key: str) -> LLMConfig:
    return LLMConfig(
        provider="openai",
        api_key=api_key,
        api_base=settings.api_base,
        model=settings.model,
        fast_model=settings.fast_model or None,
        strong_model=settings.strong_model or None,
    )


async def save_llm_settings(
    db: AsyncSession, settings: LLMSettings, api_key: str | None, secret: str
) -> None:
    previous = await load_state(db, LLM)
    if api_key:
        sealed = encrypt(api_key, secret)
    elif previous and previous["api_base"] == settings.api_base:
        sealed = previous["api_key"]
    else:
        # Never send a saved key to a different host.
        raise NeedsKey("Enter the API key for this provider.")
    await save_state(db, LLM, {**settings.model_dump(), "api_key": sealed})


async def load_llm_config(db: AsyncSession, secret: str) -> LLMConfig:
    """The saved settings, or the MECO_LLM_* environment if none are usable."""
    saved = await load_state(db, LLM)
    api_key = decrypt(saved["api_key"], secret) if saved and secret else None
    if not api_key:
        return LLMConfig()
    return _config(LLMSettings(**{k: v for k, v in saved.items() if k != "api_key"}), api_key)


async def build_llm_client(db: AsyncSession, secret: str) -> LLMClient:
    return LLMClient(await load_llm_config(db, secret))
