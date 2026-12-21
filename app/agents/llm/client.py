import logging
from typing import TypeVar

from pydantic import BaseModel

from app.agents.llm.models import LLMConfig, LLMResponse
from app.agents.llm.providers import (
    BaseLLMProvider,
    DisabledLLMProvider,
    MockLLMProvider,
    OpenAILikeProvider,
)

logger = logging.getLogger("meco.agents.llm.client")

T = TypeVar("T", bound=BaseModel)


class LLMClient:
    """
    Provider-independent facade for LLM calls. A missing or failing model yields no output:
    invented findings must never reach a trading decision.
    """

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or LLMConfig()
        self._provider_instance = self._build_provider(self.config)

    def _build_provider(self, config: LLMConfig) -> BaseLLMProvider:
        provider = (config.provider or "none").lower()
        if provider == "mock":  # deterministic canned output, for tests only
            return MockLLMProvider(config)
        if provider in ("none", "disabled") or not config.api_key:
            return DisabledLLMProvider(config)
        return OpenAILikeProvider(config)

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[T],
        prompt_version: str,
        model_override: str | None = None,
    ) -> LLMResponse[T]:
        try:
            return await self._provider_instance.generate_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_schema=response_schema,
                prompt_version=prompt_version,
                model_override=model_override,
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("LLM call failed: %s", type(exc).__name__)
            return LLMResponse[T](
                error=type(exc).__name__,
                provider=self.config.provider,
                prompt_version=prompt_version,
            )
