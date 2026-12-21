import httpx
import pytest
from pydantic import BaseModel

from app.agents.llm.client import LLMClient
from app.agents.llm.models import LLMConfig
from app.agents.llm.providers import extract_json_object


class _Answer(BaseModel):
    value: int


def test_reads_json_from_a_reasoning_models_reply():
    reply = '<think>maybe {"value": 0}</think>Here you go:\n```json\n{"value": 7}\n```'
    assert extract_json_object(reply) == {"value": 7}


def _client(monkeypatch, handler, **config) -> LLMClient:
    real = httpx.AsyncClient
    monkeypatch.setattr(
        "app.agents.llm.providers.httpx.AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    )
    settings = {"provider": "openai", "api_key": "k", "requests_per_minute": 0, "max_retries": 0}
    return LLMClient(LLMConfig(**{**settings, **config}))


async def _ask(client: LLMClient):
    return await client.generate_structured("s", "u", _Answer, "v1")


def _ok(request) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": '{"value": 1}'}}]})


async def test_drops_json_mode_when_the_host_rejects_it(monkeypatch):
    def handler(request):
        if b"response_format" in request.content:
            return httpx.Response(400)
        return _ok(request)

    assert (await _ask(_client(monkeypatch, handler))).parsed.value == 1


@pytest.mark.parametrize("limit", [1, 2])
async def test_stops_at_the_daily_call_limit(monkeypatch, limit):
    client = _client(monkeypatch, _ok, daily_call_limit=limit)
    for _ in range(limit):
        assert (await _ask(client)).parsed
    refused = await _ask(client)
    assert refused.parsed is None
    assert refused.error == "Daily model limit reached"
