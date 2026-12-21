"""System health: live probes and real subsystem state, never canned values."""
import time
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import SystemHealthResponse
from app.api.state import system_state
from app.config.settings import get_settings
from app.database.models import EnrichmentTask, Signal
from app.database.session import get_db
from app.security.redaction import redact_sensitive_string

router = APIRouter(prefix="/health", tags=["System Health"])

_rpc_cache: dict = {"at": 0.0, "ok": False, "latency_ms": 0.0, "error": None}
_RPC_TTL = 30.0


async def probe_rpc() -> dict:
    """Real Solana RPC probe (getSlot), cached so the dashboard poll can't hammer the endpoint."""
    now = time.monotonic()
    if now - _rpc_cache["at"] < _RPC_TTL and _rpc_cache["at"] > 0:
        return _rpc_cache
    url = get_settings().solana_rpc_url
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "getSlot"})
            resp.raise_for_status()
            ok = "result" in resp.json()
            err = None if ok else "RPC returned no result"
    except Exception as exc:  # noqa: BLE001
        # Exception text can contain the RPC URL and its API key.
        ok, err = False, type(exc).__name__
    _rpc_cache.update(
        at=now, ok=ok, latency_ms=round((time.perf_counter() - started) * 1000.0, 1), error=err
    )
    return _rpc_cache


@router.get("", response_model=SystemHealthResponse)
async def get_system_health(db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    gate = system_state.paper_engine.risk_gateway
    emergency_on = gate.is_emergency_stop_active

    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False

    sources: list[dict] = []
    engine = system_state.discovery_engine
    if engine is not None:
        for name, h in engine.get_all_health().items():
            status = "paused" if system_state.is_discovery_paused else h.status.value
            sources.append(
                {
                    "source_name": name,
                    "type": "websocket",
                    "status": status,
                    "last_event_time": h.last_event_at.isoformat() if h.last_event_at else None,
                    "latency_ms": h.last_source_latency_ms,
                    "events_received": h.events_received,
                    "new_tokens": h.new_tokens_count,
                    "reconnects": h.reconnect_count,
                    "last_error": redact_sensitive_string(h.last_error) if h.last_error else None,
                }
            )
    else:
        sources.append(
            {"source_name": "discovery", "type": "n/a", "status": "not_running",
             "last_event_time": None, "latency_ms": None}
        )

    backlog = 0
    if db_ok:
        # The Telegram listener is a separate process: its liveness is the newest stored signal.
        last_signal = (await db.execute(select(func.max(Signal.received_at)))).scalar()
        sources.append(
            {
                "source_name": "telegram_signals",
                "type": "mtproto",
                "status": "active" if last_signal and (now - last_signal).total_seconds() < 3600 else "idle",
                "last_event_time": last_signal.isoformat() if last_signal else None,
                "latency_ms": None,
            }
        )
        backlog = int(
            (
                await db.execute(
                    select(func.count(EnrichmentTask.id)).where(EnrichmentTask.status == "pending")
                )
            ).scalar()
            or 0
        )

    rpc = await probe_rpc()
    pipeline = system_state.pipeline
    pipeline_errors = []
    if pipeline is not None and pipeline.stats.last_error:
        pipeline_errors.append(
            {"timestamp": pipeline.stats.last_error_at.isoformat(), "level": "ERROR",
             "message": redact_sensitive_string(pipeline.stats.last_error)}
        )

    bad_sources = [s for s in sources if s["status"] in ("disconnected", "error", "not_running")]
    if emergency_on or not db_ok:
        overall = "critical"
    elif (
        system_state.is_discovery_paused
        or system_state.is_paper_trading_paused
        or system_state.is_enrichment_paused
        or not rpc["ok"]
        or bad_sources
    ):
        overall = "degraded"
    else:
        overall = "healthy"

    if pipeline is None:
        agent_status = "not_running"
    else:
        agent_status = "paused" if system_state.is_enrichment_paused else "running"

    return SystemHealthResponse(
        overall_status=overall,
        database_connected=db_ok,
        rpc_connected=bool(rpc["ok"]),
        rpc_latency_ms=float(rpc["latency_ms"]),
        discovery_sources=sources,
        background_backlog_count=backlog,
        agent_engine_status=agent_status,
        paper_engine_status="halted" if emergency_on else ("paused" if system_state.is_paper_trading_paused else "active"),
        emergency_stop_engaged=emergency_on,
        recent_errors=(pipeline_errors + system_state.recent_system_logs)[:10],
        as_of=now,
    )
