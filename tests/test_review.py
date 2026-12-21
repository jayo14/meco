from datetime import datetime, timezone
from types import SimpleNamespace

from app.agents.llm.models import LLMConfig, LLMResponse
from app.agents.review import TradeReviewer, evidence_slices
from app.decision.models import TokenDecisionInput

DECISION = SimpleNamespace(confidence=0.8)


def _input(**extra) -> TokenDecisionInput:
    return TokenDecisionInput(
        mint_address="M" * 40,
        as_of=datetime.now(timezone.utc),
        liquidity_pool={"liquidity_usd": 50_000},
        **extra,
    )


class _FakeLLM:
    config = LLMConfig(provider="none", fast_model="small", strong_model="big")

    def __init__(self, ruling: dict | None) -> None:
        self.ruling = ruling
        self.asked: list[str] = []

    async def generate_structured(self, *, response_schema, model_override, user_prompt, **kwargs):
        self.asked.append(model_override)
        payload = self.ruling if response_schema.__name__ == "Ruling" else {"summary": "ok"}
        parsed = response_schema.model_validate(payload) if payload else None
        return LLMResponse(parsed=parsed, model=model_override or "")


def test_only_analysts_with_evidence_are_dispatched():
    assert list(evidence_slices(_input())) == ["market"]


async def test_analysts_use_the_fast_model_and_judges_the_strong_one():
    llm = _FakeLLM({"action": "veto", "reason": "late"})
    review = await TradeReviewer(llm).review(DECISION, _input())
    assert llm.asked == ["small", "big", "big"]
    assert (review.action, review.size_fraction) == ("veto", 0.0)
    assert set(review.opinions) == {"market", "critic"}


async def test_a_ruling_can_never_enlarge_a_trade():
    review = await TradeReviewer(_FakeLLM({"action": "proceed", "size_fraction": 1.0})).review(
        DECISION, _input()
    )
    assert review.size_fraction == 1.0
    silent = TradeReviewer(_FakeLLM(None))
    assert await silent.review(DECISION, _input()) is None


async def test_shrink_without_a_size_halves_the_trade():
    review = await TradeReviewer(_FakeLLM({"action": "shrink"})).review(DECISION, _input())
    assert (review.action, review.size_fraction) == ("shrink", 0.5)
