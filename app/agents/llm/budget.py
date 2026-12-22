"""Daily call and token ceiling, so a busy day cannot run up a bill or drain a free tier."""
from datetime import date, datetime, timezone


class DailyBudget:
    """Counts reset at midnight UTC and on restart. A limit of 0 means unlimited."""

    def __init__(self, max_calls: int = 0, max_tokens: int = 0) -> None:
        self.max_calls = max_calls
        self.max_tokens = max_tokens
        self.calls = 0
        self.tokens = 0
        self._day: date | None = None

    def _roll_over(self) -> None:
        today = datetime.now(timezone.utc).date()
        if today != self._day:
            self._day, self.calls, self.tokens = today, 0, 0

    def try_spend_call(self) -> bool:
        self._roll_over()
        over_calls = self.max_calls and self.calls >= self.max_calls
        over_tokens = self.max_tokens and self.tokens >= self.max_tokens
        if over_calls or over_tokens:
            return False
        self.calls += 1
        return True

    def add_tokens(self, tokens: int) -> None:
        self._roll_over()
        self.tokens += tokens
