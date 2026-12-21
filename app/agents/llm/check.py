"""
Check that the configured models answer in the shape Meco needs.

    python -m app.agents.llm.check
"""
import asyncio

from pydantic import BaseModel

import app.config.settings  # noqa: F401  (loads .env)
from app.agents.llm.client import LLMClient


class _Ping(BaseModel):
    answer: str


async def main() -> int:
    client = LLMClient()
    if not client.enabled:
        print("No model configured: set MECO_LLM_PROVIDER=openai and MECO_LLM_API_KEY.")
        return 1
    config = client.config
    models = {config.fast_model or config.model, config.strong_model or config.model}
    failures = 0
    for model in sorted(models):
        reply = await client.generate_structured(
            "Reply with JSON only.", 'Set answer to "ok".', _Ping, "check", model_override=model
        )
        if reply.parsed:
            print(f"OK    {model}  ({reply.duration_ms / 1000:.1f}s)")
        else:
            failures += 1
            print(f"FAIL  {model}  {reply.error}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
