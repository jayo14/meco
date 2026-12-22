"""
Central application state for the Meco dashboard API.

Holds the single in-process paper-trading engine and handles to the live subsystems (discovery
engine, enrichment orchestrator, trading pipeline) that the runner attaches at startup. The API
reads *real* state from these and from the database; nothing here is seeded or simulated.
"""
import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.control.limits import Limits, apply_limits
from app.control.store import LIMITS, load_controls, load_state
from app.decision.engine import DecisionEngine
from app.research.experimentation import ExperimentRegistry
from app.research.promotion import ChampionChallengerGateway
from app.trading.engine import PaperTradingEngine

logger = logging.getLogger("meco.api.state")


class MecoSystemState:
    """Singleton holding active instances of Meco's operational engines."""

    def __init__(self) -> None:
        settings = get_settings()

        # Operator flags (honoured by discovery, enrichment and the trading pipeline)
        self.is_discovery_paused: bool = False
        self.is_enrichment_paused: bool = False
        self.is_paper_trading_paused: bool = False

        # Engines
        self.paper_engine = PaperTradingEngine(
            starting_capital_usd=Decimal(str(settings.paper_starting_capital_usd)),
        )
        self.decision_engine = DecisionEngine()
        self.research_registry = ExperimentRegistry()
        self.champion_gateway = ChampionChallengerGateway()

        # Strategies come from the real registry; the operator can disable individual ones.
        self.active_strategies: dict[str, bool] = {
            s.strategy_id: True for s in self.paper_engine.strategy_registry.all_strategies()
        }

        # Live subsystem handles, attached by app.runner (None when the API runs standalone).
        self.discovery_engine: Any | None = None
        self.enrichment_orchestrator: Any | None = None
        self.pipeline: Any | None = None
        self.started_at: datetime = datetime.now(timezone.utc)

        self.recent_system_logs: list[dict[str, Any]] = []

    _PAUSE_FLAGS = ("is_discovery_paused", "is_enrichment_paused", "is_paper_trading_paused")

    def export_controls(self) -> dict[str, Any]:
        gateway = self.paper_engine.risk_gateway
        return {
            **{flag: getattr(self, flag) for flag in self._PAUSE_FLAGS},
            "emergency_stop": gateway.is_emergency_stop_active,
            "strategies": dict(self.active_strategies),
        }

    def apply_controls(self, controls: dict[str, Any]) -> None:
        for flag in self._PAUSE_FLAGS:
            setattr(self, flag, bool(controls.get(flag, False)))
        for strategy_id, enabled in controls.get("strategies", {}).items():
            if strategy_id in self.active_strategies:
                self.active_strategies[strategy_id] = bool(enabled)
        if controls.get("emergency_stop"):
            self.paper_engine.trigger_emergency_stop("Emergency stop restored after restart.")

    async def restore(self, session: AsyncSession) -> None:
        """Re-apply the owner's saved flags and limits. Must run before anything can trade."""
        controls = await load_controls(session)
        if controls:
            self.apply_controls(controls)
        limits = await load_state(session, LIMITS)
        if limits:
            apply_limits(self.paper_engine.risk_gateway.config, Limits(**limits))

    def log_event(self, level: str, message: str, context: dict[str, Any] | None = None) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "message": message,
            "context": context or {},
        }
        self.recent_system_logs.insert(0, record)
        if len(self.recent_system_logs) > 200:
            self.recent_system_logs.pop()


# Global Singleton Instance
system_state = MecoSystemState()
