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


async def check_models(client: LLMClient) -> list[dict]:
    config = client.config
    models = {config.fast_model or config.model, config.strong_model or config.model}
    results = []
    for model in sorted(models):
        reply = await client.generate_structured(
            "Reply with JSON only.", 'Set answer to "ok".', _Ping, "check", model_override=model
        )
        results.append(
            {
                "model": model,
                "ok": reply.parsed is not None,
                "seconds": round(reply.duration_ms / 1000, 1),
                # Only the error type: the message can quote the provider's address or key.
                "error": (reply.error or "").split(":")[0] or None,
            }
        )
    return results


async def main() -> int:
    client = LLMClient()
    if not client.enabled:
        print("No model configured: set MECO_LLM_PROVIDER=openai and MECO_LLM_API_KEY.")
        return 1
    results = await check_models(client)
    for r in results:
        detail = f"({r['seconds']}s)" if r["ok"] else r["error"]
        print(f"{'OK  ' if r['ok'] else 'FAIL'}  {r['model']}  {detail}")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
