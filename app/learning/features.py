"""What was known when a coin was judged, as numbers. Unknown stays unknown (None)."""
from typing import Any

from app.decision.models import TokenDecisionInput, TokenDecisionResult

_SOURCES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("liquidity_pool", (
        "liquidity_usd", "volume_5m", "volume_1h", "buys_5m", "sells_5m",
        "price_change_5m", "price_change_1h",
    )),
    ("holder_distribution", (
        "top_10_percentage", "unique_holders_count", "deployer_holding_pct",
        "max_single_holder_pct",
    )),
    ("security_findings", (
        "has_mint_authority", "has_freeze_authority", "transfer_fee_bps",
        "lp_burned_percentage",
    )),
)


def _number(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def extract(token_input: TokenDecisionInput, decision: TokenDecisionResult) -> dict[str, float | None]:
    features = {
        name: _number((getattr(token_input, section) or {}).get(name))
        for section, names in _SOURCES
        for name in names
    }
    features["discovery_events"] = float(len(token_input.discovery_history))
    features["confidence"] = float(decision.confidence)
    for name, value in decision.dimension_scores.model_dump().items():
        if isinstance(value, (int, float)):
            features[f"score_{name}"] = float(value)
    return features
