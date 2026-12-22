"""Did a coin, bought when it was judged, make money? Same stop and target the trader uses."""
from app.trading.models import ExitConditions

_exits = ExitConditions()
TARGET_PCT = float(_exits.take_profit.stages[0].target_gain_pct)
STOP_PCT = float(_exits.stop_loss.stop_loss_pct)
HORIZON_SECONDS = 1800
ROUND_TRIP_COST_PCT = 3.0  # fees and slippage both ways
TOTAL_LOSS_PCT = -100.0


def judge(entry_price: float, price: float | None, age_seconds: float) -> float | None:
    """
    The net return in percent once settled, else None. `price` is None when the coin no longer
    has a market; a failed price lookup must not be passed here.
    """
    change = None if price is None else (price / entry_price - 1) * 100
    if change is not None and (change >= TARGET_PCT or change <= -STOP_PCT):
        return change - ROUND_TRIP_COST_PCT
    if age_seconds < HORIZON_SECONDS:
        return None
    return TOTAL_LOSS_PCT if change is None else change - ROUND_TRIP_COST_PCT
