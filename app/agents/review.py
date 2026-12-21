"""
Slow path: a second opinion on a trade the rules have already approved.

Analyst sub-agents each read one slice of the evidence, a critic argues against the trade, and the
orchestrator rules. A ruling can only block or reduce a trade. If the models cannot answer there is
no opinion and the rules stand: findings are never invented.
"""
import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.llm.client import LLMClient
from app.agents.llm.prompts import SYSTEM_INSTRUCTIONS_BASE
from app.agents.llm.sanitizer import wrap_untrusted_data
from app.decision.models import TokenDecisionInput, TokenDecisionResult

logger = logging.getLogger("meco.agents.review")

PROMPT_VERSION = "review_v1"
MAX_EVIDENCE_CHARS = 4000

ANALYSTS = {
    "market": "Judge price action, liquidity and order flow. Is this entry late or easy to dump on?",
    "insiders": "Judge holder concentration, the deployer's record and token authorities.",
    "social": "Judge the call messages and social signals. Is the attention real or manufactured?",
}
CRITIC = (
    "You are the critic. Argue as strongly as the evidence allows that this trade will lose money. "
    "Point out what the analysts missed or accepted too easily."
)
ORCHESTRATOR = (
    "You are the orchestrator. Weigh the analysts and the critic, then rule: 'proceed', 'shrink' "
    "(set size_fraction, the share of the planned size to keep) or 'veto'. Most launches lose money, "
    "so shrink or veto when the concerns are specific and supported by evidence."
)


class Opinion(BaseModel):
    summary: str
    concerns: list[str] = Field(default_factory=list)


class Ruling(BaseModel):
    action: Literal["proceed", "shrink", "veto"]
    size_fraction: float = Field(default=0.5, ge=0.0, le=1.0)
    reason: str = ""


@dataclass(frozen=True)
class TradeReview:
    action: str
    size_fraction: float  # share of the planned size to keep: 1 proceed, 0 veto
    reason: str
    opinions: dict = field(default_factory=dict)
    model: str = ""
    tokens_used: int = 0


def evidence_slices(data: TokenDecisionInput) -> dict[str, dict]:
    """What each analyst sees. An analyst with nothing to read is not dispatched."""
    calls = [e["metadata"] for e in data.discovery_history if e.get("source") == "telegram"]
    slices = {
        "market": {
            "pool": data.liquidity_pool,
            "recent_prices": data.market_observations[-5:],
        },
        "insiders": {
            "holders": data.holder_distribution,
            "deployer": data.deployer_intelligence,
            "security": data.security_findings,
        },
        "social": {"social": data.social_intelligence, "calls": calls[-5:]},
    }
    return {name: part for name, part in slices.items() if any(part.values())}


def _block(label: str, content: object) -> str:
    text = json.dumps(content, default=str)[:MAX_EVIDENCE_CHARS]
    return wrap_untrusted_data(text, source_label=label)


class TradeReviewer:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def _ask(self, role: str, prompt: str, schema: type, model: str | None):
        return await self.llm.generate_structured(
            system_prompt=f"{SYSTEM_INSTRUCTIONS_BASE}\n{role}",
            user_prompt=prompt,
            response_schema=schema,
            prompt_version=PROMPT_VERSION,
            model_override=model,
        )

    async def review(
        self, decision: TokenDecisionResult, data: TokenDecisionInput
    ) -> TradeReview | None:
        config = self.llm.config
        slices = evidence_slices(data)
        answers = await asyncio.gather(
            *(
                self._ask(ANALYSTS[name], _block(name, part), Opinion, config.fast_model)
                for name, part in slices.items()
            )
        )
        opinions = {
            name: answer.parsed.model_dump()
            for name, answer in zip(slices, answers, strict=True)
            if answer.parsed
        }
        if not opinions:
            return None

        case = (
            f"The rules approved a trade with confidence {decision.confidence:.2f}.\n"
            f"{_block('evidence', slices)}\n{_block('analysts', opinions)}"
        )
        critic = await self._ask(CRITIC, case, Opinion, config.strong_model)
        if critic.parsed:
            opinions["critic"] = critic.parsed.model_dump()
            case += f"\n{_block('critic', opinions['critic'])}"
        verdict = await self._ask(ORCHESTRATOR, case, Ruling, config.strong_model)
        if not verdict.parsed:
            logger.warning("No ruling from the orchestrator: %s", verdict.error)
            return None

        ruling = verdict.parsed
        fraction = {"proceed": 1.0, "veto": 0.0}.get(ruling.action, ruling.size_fraction)
        action = "proceed" if fraction >= 1.0 else "veto" if fraction <= 0.0 else "shrink"
        return TradeReview(
            action=action,
            size_fraction=fraction,
            reason=ruling.reason[:500],
            opinions=opinions,
            model=verdict.model,
            tokens_used=sum(r.usage.total_tokens for r in (*answers, critic, verdict)),
        )
