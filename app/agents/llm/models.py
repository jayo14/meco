import os
from datetime import datetime, timezone
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class LLMUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0


class LLMConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: str = Field(default_factory=lambda: os.getenv("MECO_LLM_PROVIDER") or "none")
    model: str = Field(default_factory=lambda: os.getenv("MECO_LLM_MODEL", "gpt-4o-mini"))
    # Per role: a quick model for the analysts, a stronger one for the critic and orchestrator.
    fast_model: str | None = Field(default_factory=lambda: os.getenv("MECO_LLM_MODEL_FAST") or None)
    strong_model: str | None = Field(
        default_factory=lambda: os.getenv("MECO_LLM_MODEL_STRONG") or None
    )
    requests_per_minute: float = Field(
        default_factory=lambda: float(os.getenv("MECO_LLM_RPM") or 20)
    )
    daily_call_limit: int = Field(
        default_factory=lambda: int(os.getenv("MECO_LLM_DAILY_CALLS") or 1000)
    )
    daily_token_limit: int = Field(
        default_factory=lambda: int(os.getenv("MECO_LLM_DAILY_TOKENS") or 1_000_000)
    )
    api_key: str | None = Field(default_factory=lambda: os.getenv("MECO_LLM_API_KEY"))
    api_base: str | None = Field(default_factory=lambda: os.getenv("MECO_LLM_API_BASE"))
    timeout_seconds: float = 45.0
    max_retries: int = 2
    temperature: float = 0.1
    max_tokens: int = 2000
    track_cost: bool = True


class LLMResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="ignore")

    parsed: T | None = None
    raw_text: str = ""
    usage: LLMUsage = Field(default_factory=LLMUsage)
    model: str = ""
    provider: str = ""
    prompt_version: str = ""
    duration_ms: int = 0
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
