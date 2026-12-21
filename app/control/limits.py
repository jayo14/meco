"""The owner's spending limits, enforced by the pre-trade risk gateway."""
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.trading.risk_gateway import RiskGatewayConfig


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_per_trade_usd: Decimal = Field(default=Decimal("500"), gt=0, le=1_000_000)
    max_daily_spend_usd: Decimal = Field(default=Decimal("2500"), gt=0, le=10_000_000)
    max_daily_loss_usd: Decimal = Field(default=Decimal("800"), gt=0, le=1_000_000)
    max_open_positions: int = Field(default=5, ge=1, le=50)


def apply_limits(config: RiskGatewayConfig, limits: Limits) -> None:
    config.max_position_size_usd = limits.max_per_trade_usd
    config.max_daily_spend_usd = limits.max_daily_spend_usd
    config.max_daily_loss_usd = limits.max_daily_loss_usd
    config.max_concurrent_positions = limits.max_open_positions


def current_limits(config: RiskGatewayConfig) -> Limits:
    return Limits(
        max_per_trade_usd=config.max_position_size_usd,
        max_daily_spend_usd=config.max_daily_spend_usd,
        max_daily_loss_usd=config.max_daily_loss_usd,
        max_open_positions=config.max_concurrent_positions,
    )


def loosens(old: Limits, new: Limits) -> bool:
    """True if any limit goes up, which needs the owner's signature."""
    return any(getattr(new, name) > getattr(old, name) for name in Limits.model_fields)
