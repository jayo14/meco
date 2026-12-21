"""
Research & Performance API.

All numbers are computed from the persisted forward paper-trading record (closed simulated
positions and portfolio snapshots). Nothing is canned. With no closed trades the response says so;
with too few trades it carries an explicit "not statistically meaningful" warning.
"""
import math
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.state import system_state
from app.database.models import PaperPositionRecord, PortfolioSnapshotRecord, Token
from app.database.session import get_db
from app.research.source_scores import score_sources

router = APIRouter(prefix="/research", tags=["Research & Performance"])

MIN_MEANINGFUL_TRADES = 30

BASELINE_FINDING = (
    "Historical study of the Telegram call channel (311 clean signals, Oct 2026) found NO executable "
    "edge: negative expected value in-sample and out-of-sample after realistic friction. Live trading is "
    "not enabled. Treat forward paper results below as the only evidence that can change that."
)


def _stats(rows: list[dict]) -> dict:
    n = len(rows)
    nets = [r["net"] for r in rows]
    wins = [x for x in nets if x > 0]
    gross_loss = abs(sum(x for x in nets if x <= 0))
    return {
        "trades": n,
        "win_rate": (100.0 * len(wins) / n) if n else None,
        # Undefined (None) when there are no losing trades: never fake infinity or zero.
        "profit_factor": (sum(wins) / gross_loss) if gross_loss > 0 else None,
        "net_pnl": round(sum(nets), 2),
    }


def _slice(rows: list[dict], key: str, label: str, order: list[str] | None = None) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r)
    return [{label: name, **_stats(groups[name])} for name in (order or sorted(groups)) if name in groups]


def _liq_band(v: float | None) -> str:
    if v is None:
        return "unknown"
    return "<$10k" if v < 10_000 else "$10k-$50k" if v < 50_000 else "$50k-$200k" if v < 200_000 else ">$200k"


def _age_band(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    return "<5m" if seconds < 300 else "5m-30m" if seconds < 1800 else "30m-2h" if seconds < 7200 else ">2h"


@router.get("/performance")
async def get_performance_overview(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(PaperPositionRecord, Token.first_discovery_source, Token.first_discovered_at)
            .outerjoin(Token, Token.id == PaperPositionRecord.token_id)
            .where(PaperPositionRecord.status == "closed")
            .order_by(PaperPositionRecord.closed_at.asc())
        )
    ).all()

    trades: list[dict] = []
    for rec, source, discovered_at in rows:
        net = float(rec.realised_pnl_usd) - float(rec.total_fees_paid_usd)
        raw_liq = (rec.exit_conditions or {}).get("_initial_pool_liquidity_usd")
        age = (rec.entry_time - discovered_at).total_seconds() if discovered_at else None
        trades.append(
            {
                "net": net,
                "hold": ((rec.closed_at or rec.entry_time) - rec.entry_time).total_seconds(),
                "band": _liq_band(float(raw_liq) if raw_liq is not None else None),
                "source": source or "unknown",
                "age": _age_band(age),
                "strategy": rec.strategy_id,
                "exit_reason": rec.exit_reason or "unknown",
                "opened": rec.entry_time,
                "closed": rec.closed_at,
            }
        )

    snaps = (
        await db.execute(select(PortfolioSnapshotRecord).order_by(PortfolioSnapshotRecord.timestamp.asc()))
    ).scalars().all()
    # Thin to at most ~300 points for charting, always keeping the last one.
    step = max(1, len(snaps) // 300)
    sampled = snaps[::step] + ([snaps[-1]] if snaps and (len(snaps) - 1) % step else [])
    equity_curve = [
        {"timestamp": s.timestamp.isoformat(), "equity": s.net_equity, "drawdown_pct": s.current_drawdown_pct}
        for s in sampled
    ]
    max_dd = max((s.current_drawdown_pct for s in snaps), default=0.0)

    n = len(trades)
    st = _stats(trades) if n else {"win_rate": None, "profit_factor": None, "net_pnl": 0.0}
    nets = [t["net"] for t in trades]
    mean = (sum(nets) / n) if n else None
    # Trade-level Sharpe-like ratio only when there is enough data to mean anything.
    sharpe = None
    if n >= MIN_MEANINGFUL_TRADES:
        sd = math.sqrt(sum((x - mean) ** 2 for x in nets) / (n - 1))
        sharpe = round(mean / sd, 3) if sd > 0 else None
    fees = sum(float(r[0].total_fees_paid_usd) for r in rows)
    span_days = (
        max((trades[-1]["closed"] - trades[0]["opened"]).total_seconds() / 86400.0, 1e-9) if n else None
    )

    gw = system_state.champion_gateway
    champion = {
        "active_champion_id": gw.active_champion_id,
        "active_champion_version": gw.active_champion_version,
        "promotion_count": len(gw.promotion_history),
        "promotion_history": [
            {"promotion_id": p.promotion_id, "candidate_id": p.candidate_id, "status": p.status.value,
             "approved_by": p.approved_by, "timestamp": p.timestamp}
            for p in gw.promotion_history
        ],
    }

    by_liq = _slice(trades, "band", "band", ["<$10k", "$10k-$50k", "$50k-$200k", ">$200k", "unknown"])
    by_age = _slice(trades, "age", "band", ["<5m", "5m-30m", "30m-2h", ">2h", "unknown"])
    by_src = _slice(trades, "source", "source")
    by_strategy = _slice(trades, "strategy", "strategy")

    warning = None
    if n == 0:
        warning = "No closed paper trades yet. Performance metrics will appear once positions have been closed."
    elif n < MIN_MEANINGFUL_TRADES:
        warning = (f"Only {n} closed trades (< {MIN_MEANINGFUL_TRADES}). These results are NOT statistically "
                   "meaningful and must not be used to judge the strategy.")

    return {
        "data_status": "no_closed_trades" if n == 0 else ("insufficient_sample" if n < MIN_MEANINGFUL_TRADES else "ok"),
        "sample_warning": warning,
        "baseline_research_finding": BASELINE_FINDING,
        "evaluation_period": (
            f"{trades[0]['opened'].date()} to {trades[-1]['closed'].date()}" if n else "No closed trades yet"
        ),
        "sample_size_trades": n,
        "sample_size_tokens": len({r[0].mint_address for r in rows}),
        "win_rate": st["win_rate"],
        "win_rate_pct": st["win_rate"],
        "profit_factor": st["profit_factor"],
        "expectancy_usd": round(mean, 4) if mean is not None else None,
        "net_profit_usd": round(sum(nets), 2),
        "total_fees_paid_usd": round(fees, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "sharpe_ratio": sharpe,
        "sortino_ratio": None,
        "average_holding_duration_seconds": (sum(t["hold"] for t in trades) / n) if n else None,
        "trades_per_day": (n / span_days) if n and span_days else None,
        "capital_utilization_pct": None,
        "equity_curve": equity_curve,
        "attribution": {
            "by_liquidity_band": by_liq,
            "by_token_age": by_age,
            "by_discovery_source": by_src,
            "by_strategy": by_strategy,
        },
        "attribution_by_liquidity": by_liq,
        "attribution_by_token_age": by_age,
        "by_exit_reason": dict(sorted(
            ((k, sum(1 for t in trades if t["exit_reason"] == k)) for k in {t["exit_reason"] for t in trades}),
            key=lambda kv: -kv[1],
        )),
        "champion_status": champion,
        "champion_challenger": champion,
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/sources")
async def get_source_scores(db: AsyncSession = Depends(get_db)) -> list[dict]:
    """Per-channel results of the calls Meco has recorded in the last 30 days."""
    return [score.to_dict() for score in await score_sources(db)]
