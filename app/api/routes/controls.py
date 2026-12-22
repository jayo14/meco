"""
Operator Controls & Safety Command Gateway.

Every action here changes real behaviour:
  * pause/resume flags are read by the discovery engine, enrichment worker and trading pipeline;
  * emergency stop latches the pre-trade risk gateway (no new paper entries);
  * manual close goes through the execution simulator and settles the ledger + database.

Consequential actions require `confirmation: true`.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import OperatorControlCommand
from app.api.state import system_state
from app.control.audit import audit
from app.control.store import save_controls
from app.database.session import get_db
from app.security.auth import verify_operator_access

router = APIRouter(prefix="/controls", tags=["Operator Controls"])

_FLAGS = {
    "pause_discovery": ("is_discovery_paused", True, "Token discovery ingestion paused."),
    "resume_discovery": ("is_discovery_paused", False, "Token discovery ingestion resumed."),
    "pause_enrichment": ("is_enrichment_paused", True, "Enrichment and agent decisions paused."),
    "resume_enrichment": ("is_enrichment_paused", False, "Enrichment and agent decisions resumed."),
    "pause_trading": ("is_paper_trading_paused", True, "New paper entries paused (exits still managed)."),
    "resume_trading": ("is_paper_trading_paused", False, "New paper entries resumed."),
}


@router.get("/state")
async def get_control_state():
    """Current operator-control state, so the UI always reflects the server (never local guesses)."""
    return {
        "is_discovery_paused": system_state.is_discovery_paused,
        "is_enrichment_paused": system_state.is_enrichment_paused,
        "is_paper_trading_paused": system_state.is_paper_trading_paused,
        "emergency_stop_active": system_state.paper_engine.risk_gateway.is_emergency_stop_active,
        "strategies": dict(system_state.active_strategies),
    }


@router.post("/execute")
async def execute_operator_command(
    cmd: OperatorControlCommand,
    db: AsyncSession = Depends(get_db),
    caller: str = Depends(verify_operator_access),
):
    result = await _apply_command(cmd)
    await audit(db, caller, "control", {"command": cmd.action, "target": cmd.target_id})
    await save_controls(db, system_state.export_controls())
    return result


async def _apply_command(cmd: OperatorControlCommand) -> dict:
    action = cmd.action.lower()
    now = datetime.now(timezone.utc)
    engine = system_state.paper_engine

    if action == "emergency_stop":
        if not cmd.confirmation:
            raise HTTPException(status_code=400, detail="Confirmation required for emergency stop.")
        reason = cmd.operator_notes or "Operator engaged manual Emergency Stop via Dashboard."
        engine.trigger_emergency_stop(reason)
        system_state.log_event("CRITICAL", f"EMERGENCY STOP engaged by operator: {reason}")
        return {"success": True, "action": action, "status": "emergency_stop_active",
                "message": "All new paper entries halted immediately across all strategies.",
                "timestamp": now.isoformat()}

    if action in ("reset_emergency_stop", "resume_operations"):
        if not cmd.confirmation:
            raise HTTPException(status_code=400, detail="Confirmation required to reset emergency stop.")
        engine.reset_emergency_stop()
        system_state.log_event("WARNING", "Emergency Stop reset by operator.")
        return {"success": True, "action": action, "status": "operational",
                "message": "Emergency stop cleared. Trading gateway active.", "timestamp": now.isoformat()}

    if action in _FLAGS:
        attr, value, message = _FLAGS[action]
        setattr(system_state, attr, value)
        system_state.log_event("INFO", message)
        return {"success": True, "action": action, attr: value, "message": message}

    if action == "toggle_strategy":
        strat_id = cmd.target_id
        if not strat_id or strat_id not in system_state.active_strategies:
            raise HTTPException(status_code=404, detail=f"Strategy '{strat_id}' not found.")
        new_state = bool((cmd.parameters or {}).get("enabled", not system_state.active_strategies[strat_id]))
        system_state.active_strategies[strat_id] = new_state
        system_state.log_event("INFO", f"Strategy '{strat_id}' {'ENABLED' if new_state else 'DISABLED'}.")
        return {"success": True, "strategy_id": strat_id, "enabled": new_state}

    if action == "close_position":
        pos_id = cmd.target_id
        if not pos_id:
            raise HTTPException(status_code=400, detail="Position ID required.")
        if not cmd.confirmation:
            raise HTTPException(status_code=400, detail="Confirmation required to manually close position.")
        if pos_id not in engine.position_manager.open_positions:
            raise HTTPException(status_code=404, detail=f"Position '{pos_id}' not found or already closed.")

        pipeline = system_state.pipeline
        if pipeline is not None:
            result = await pipeline.close_position_now(pos_id)
        else:  # API running standalone: settle in-memory ledger only (no market fetch / persistence)
            pos = engine.position_manager.open_positions[pos_id]
            result = engine.sell_position(pos_id, pos.current_mark_price)
        if result is None:
            if pos_id in engine.position_manager.open_positions:
                raise HTTPException(status_code=502, detail="The sale did not go through. Try again.")
            raise HTTPException(status_code=404, detail=f"Position '{pos_id}' not found or already closed.")
        closed, order = result
        system_state.log_event(
            "INFO", f"Manual exit of {pos_id[:8]}… at ${order.executed_price} (fees ${order.total_fees_usd})."
        )
        return {
            "success": True, "action": action, "position_id": pos_id,
            "exit_price": float(order.executed_price),
            "fees_paid_usd": float(order.total_fees_usd),
            "realised_pnl_usd": float(closed.realised_pnl_usd),
            "closed_at": now.isoformat(),
        }

    if action == "sell_all":
        if not cmd.confirmation:
            raise HTTPException(status_code=400, detail="Confirmation required to sell everything.")
        sell = system_state.pipeline.close_position_now if system_state.pipeline else None
        sold = 0
        for pos in list(engine.position_manager.open_positions.values()):
            if sell:
                result = await sell(pos.position_id)
            else:
                result = engine.sell_position(pos.position_id, pos.current_mark_price)
            sold += result is not None
        system_state.log_event("WARNING", f"Sold {sold} open positions at the owner's request.")
        return {"success": True, "action": action, "sold": sold}

    if action == "trigger_investigation":
        pipeline = system_state.pipeline
        if pipeline is None or not cmd.target_id:
            raise HTTPException(status_code=400, detail="Pipeline not running or target mint missing.")
        decision = await pipeline.investigate_now(cmd.target_id)
        if decision is None:
            raise HTTPException(status_code=404, detail="Token not discovered by Meco.")
        return {"success": True, "action": action, "outcome": decision.outcome.value,
                "decision_id": decision.decision_id}

    raise HTTPException(status_code=400, detail=f"Unknown or unsupported operator action: '{action}'.")
