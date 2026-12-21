"""
Dashboard API acceptance tests against a real PostgreSQL database.

Rows are seeded, the API is called in-process, and the *seeded* values must come back. These tests
exist because the previous API silently substituted fabricated data whenever a query failed.
"""
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.api.app import app
from app.api.state import MecoSystemState, system_state
from app.config.settings import get_settings
from app.control.store import load_controls
from app.database.models import (
    AgentInvestigationResult,
    OperatorStateRecord,
    Signal,
    PaperPositionRecord,
    Token,
    TokenDecisionRecord,
    TokenInvestigation,
    TokenMarketSnapshot,
    TokenSecurityProfile,
)
from app.database.session import SessionLocal

FAKE_MARKERS = ("AlphaMeme", "SonicSolana", "RiskyCat", "Alpha Meme", "pos-demo", "dec-201")


@pytest_asyncio.fixture
async def api(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", "test-token")
    transport = httpx.ASGITransport(app=app)
    headers = {"Authorization": "Bearer test-token"}
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as client:
        yield client
    system_state.is_discovery_paused = False
    system_state.is_enrichment_paused = False
    system_state.is_paper_trading_paused = False
    if system_state.paper_engine.risk_gateway.is_emergency_stop_active:
        system_state.paper_engine.reset_emergency_stop()
    async with SessionLocal() as s:
        await s.execute(delete(OperatorStateRecord))
        await s.commit()


@pytest_asyncio.fixture
async def seeded():
    """One token with market snapshot, security audit, investigation, decision and closed position."""
    now = datetime.now(timezone.utc)
    mint = f"TEST{uuid.uuid4().hex}"[:44]
    inv_id, dec_id, pos_id = (str(uuid.uuid4()) for _ in range(3))
    async with SessionLocal() as s:
        token = Token(
            mint_address=mint, name="Seeded Token", symbol="SEED", decimals=6,
            first_discovered_at=now - timedelta(minutes=30), first_discovery_source="pump_dot_fun",
            lifecycle_state="trading_active", last_enriched_at=now, created_at=now, updated_at=now,
        )
        s.add(token)
        await s.flush()
        s.add_all([
            TokenMarketSnapshot(token_id=token.id, mint_address=mint, primary_dex_id="raydium",
                                price_usd=0.0042, liquidity_usd=61234.5, volume_5m=9876.0,
                                observed_at=now, created_at=now),
            TokenSecurityProfile(token_id=token.id, mint_address=mint, token_program="Tokenkeg", is_mintable=False,
                                 is_freezable=False, risk_score=5.0, updated_at=now),
            TokenInvestigation(id=inv_id, token_id=token.id, mint_address=mint, trigger="test",
                               status="completed", requested_agents=["risk"], completed_agents=["risk"],
                               failed_agents=[], verdict={"verdict": "PASS"}, start_time=now,
                               completion_time=now, created_at=now, updated_at=now),
        ])
        await s.flush()
        s.add(AgentInvestigationResult(id=str(uuid.uuid4()), investigation_id=inv_id, agent_name="risk",
                                       status="completed", confidence=0.9, model_provider="mock",
                                       model_name="heuristic",
                                       findings=[{"title": "Authorities revoked", "statement": "ok"}]))
        s.add(TokenDecisionRecord(
            id=dec_id, token_id=token.id, mint_address=mint, investigation_id=inv_id,
            outcome="watchlist", reasoning_summary="Seeded decision",
            dimension_scores={"opportunity_quality": {"score": 71.5}, "security_risk": {"score": 8.0}},
            hard_risk_violations=[], supporting_evidence=[{"source": "market", "details": {"liq": 61234}}],
            contradictory_evidence=[], risk_factors=[], missing_information=["social"],
            confidence=0.77, decision_timestamp=now, expiration_time=now + timedelta(minutes=30)))
        s.add(PaperPositionRecord(
            id=pos_id, proposal_id=str(uuid.uuid4()), mint_address=mint, token_id=token.id,
            strategy_id="momentum_breakout", status="closed", entry_time=now - timedelta(minutes=20),
            entry_price=0.004, quantity=0.0, capital_committed=0.0, current_mark_price=0.0046,
            unrealised_pnl_usd=0.0, realised_pnl_usd=12.5, total_fees_paid_usd=3.0,
            exit_conditions={"stop_loss": {"stop_loss_pct": 15.0},
                             "take_profit": {"stages": [{"target_gain_pct": 30.0}]},
                             "_initial_pool_liquidity_usd": "61000"},
            peak_price=0.0048, max_favourable_excursion_usd=20.0, max_adverse_excursion_usd=1.0,
            exit_reason="take_profit_full", closed_at=now - timedelta(minutes=5)))
        await s.commit()
    yield mint
    async with SessionLocal() as s:
        await s.execute(delete(PaperPositionRecord).where(PaperPositionRecord.mint_address == mint))
        await s.execute(delete(TokenDecisionRecord).where(TokenDecisionRecord.mint_address == mint))
        tid = (await s.execute(select(Token.id).where(Token.mint_address == mint))).scalar_one()
        await s.execute(delete(AgentInvestigationResult).where(AgentInvestigationResult.investigation_id == inv_id))
        for model in (TokenInvestigation, TokenMarketSnapshot, TokenSecurityProfile):
            await s.execute(delete(model).where(model.token_id == tid))
        await s.execute(delete(Token).where(Token.id == tid))
        await s.commit()


async def test_discovery_returns_seeded_token_with_real_values(api, seeded):
    resp = await api.get("/api/discovery", params={"search": seeded, "limit": 5})
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1  # joins must not duplicate tokens
    t = rows[0]
    assert t["token_mint"] == seeded and t["symbol"] == "SEED"
    assert t["pool_liquidity_usd"] == pytest.approx(61234.5)
    assert t["discovery_source"] == "pump_dot_fun"
    assert t["risk_level"] == "low"
    assert t["opportunity_score"] == pytest.approx(71.5)
    assert t["latest_decision_outcome"] == "watchlist"
    assert t["enrichment_status"] == "enriched"


async def test_discovery_filters_and_never_serves_samples(api, seeded):
    miss = await api.get("/api/discovery", params={"search": seeded, "source": "telegram"})
    assert miss.json() == []
    risk_miss = await api.get("/api/discovery", params={"search": seeded, "risk": "critical"})
    assert risk_miss.json() == []
    body = (await api.get("/api/discovery", params={"limit": 200})).text
    assert not any(m in body for m in FAKE_MARKERS)


async def test_token_dossier_is_real_and_unknown_mint_is_404(api, seeded):
    resp = await api.get(f"/api/tokens/{seeded}")
    assert resp.status_code == 200
    d = resp.json()
    assert d["pool_liquidity_usd"] == pytest.approx(61234.5)
    assert d["mint_authority_revoked"] is True
    assert d["decisions"][0]["outcome"] == "watchlist"
    assert d["decisions"][0]["opportunity_score"] == pytest.approx(71.5)
    assert d["investigations"][0]["verdict"] == "PASS"
    assert d["investigations"][0]["findings"][0]["agent"] == "risk"
    assert d["positions"][0]["status"] == "closed"
    assert (await api.get("/api/tokens/NotARealMint111")).status_code == 404


async def test_decisions_expose_scores_and_evidence(api, seeded):
    rows = (await api.get("/api/decisions", params={"outcome": "watchlist", "limit": 100})).json()
    mine = next(r for r in rows if r["token_mint"] == seeded)
    assert mine["token_symbol"] == "SEED"
    assert mine["opportunity_score"] == pytest.approx(71.5)
    assert mine["confidence_score"] == pytest.approx(0.77)
    assert mine["risk_level"] == "low"
    assert mine["missing_information"] == ["social"]
    assert "market" in mine["supporting_evidence"][0]
    assert mine["is_expired"] is False


async def test_agent_investigations_real_and_trigger_guards(api, seeded):
    rows = (await api.get("/api/agents/investigations", params={"limit": 100})).json()
    mine = next(r for r in rows if r["token_mint"] == seeded)
    assert mine["summary_verdict"] == "PASS" and mine["models_used"] == ["mock/heuristic"]
    assert mine["agent_findings_count"] == 1
    # No pipeline in the test process -> explicit 503, not a pretend "dispatched".
    resp = await api.post("/api/agents/investigate", json={"token_mint": seeded})
    assert resp.status_code == 503


async def test_positions_use_real_exit_levels(api, seeded):
    rows = (await api.get("/api/trading/positions", params={"status": "closed", "limit": 1000})).json()
    mine = next(r for r in rows if r["token_mint"] == seeded)
    assert mine["stop_loss_price"] == pytest.approx(0.004 * 0.85)
    assert mine["take_profit_price"] == pytest.approx(0.004 * 1.30)
    assert mine["realised_pnl_usd"] == 12.5 and mine["is_simulated"] is True
    assert mine["exit_reason"] == "take_profit_full"
    assert not any(m in str(rows) for m in FAKE_MARKERS)


async def test_research_is_computed_not_canned(api, seeded):
    p = (await api.get("/api/research/performance")).json()
    assert p["sample_size_trades"] >= 1
    assert p["sample_warning"]  # fewer than 30 trades must be flagged
    assert p["baseline_research_finding"]
    assert p["sharpe_ratio"] is None  # not meaningful below 30 trades
    # the old canned story must be gone
    assert p["win_rate_pct"] != 62.5 and p["profit_factor"] != 1.78 and p["net_profit_usd"] != 395.0
    assert p["by_exit_reason"].get("take_profit_full", 0) >= 1
    liq = {r["band"] for r in p["attribution"]["by_liquidity_band"]}
    assert "$50k-$200k" in liq  # from the stored entry-time liquidity


async def test_overview_counts_match_database(api, seeded):
    from sqlalchemy import func, select

    async with SessionLocal() as s:
        total = (await s.execute(select(func.count(Token.id)))).scalar()
    o = (await api.get("/api/overview")).json()
    assert o["total_tokens_discovered"] == total
    assert o["portfolio_starting_capital"] == float(system_state.paper_engine.account.starting_capital)
    assert set(o["active_strategies"]) <= {"momentum_breakout", "liquidity_surge"}


async def test_controls_change_real_state(api):
    r = await api.post("/api/controls/execute", json={"action": "pause_discovery"})
    assert r.status_code == 200 and system_state.is_discovery_paused is True
    st = (await api.get("/api/controls/state")).json()
    assert st["is_discovery_paused"] is True
    await api.post("/api/controls/execute", json={"action": "pause_trading"})
    assert system_state.is_paper_trading_paused is True
    # strategy toggle only for real strategies
    assert (await api.post("/api/controls/execute",
                           json={"action": "toggle_strategy", "target_id": "ml_momentum_v1"})).status_code == 404


async def test_emergency_stop_requires_confirmation_and_latches(api):
    assert (await api.post("/api/controls/execute", json={"action": "emergency_stop"})).status_code == 400
    ok = await api.post("/api/controls/execute", json={"action": "emergency_stop", "confirmation": True})
    assert ok.status_code == 200
    assert system_state.paper_engine.risk_gateway.is_emergency_stop_active
    assert (await api.get("/api/overview")).json()["system_status"] == "emergency_halt"


async def test_emergency_stop_and_pauses_survive_a_restart(api):
    await api.post("/api/controls/execute", json={"action": "pause_trading"})
    await api.post("/api/controls/execute", json={"action": "emergency_stop", "confirmation": True})

    restarted = MecoSystemState()
    async with SessionLocal() as s:
        restarted.apply_controls(await load_controls(s))

    assert restarted.paper_engine.risk_gateway.is_emergency_stop_active
    assert restarted.is_paper_trading_paused
    assert not restarted.is_discovery_paused


async def test_health_reports_real_state(api):
    h = (await api.get("/api/health")).json()
    assert h["database_connected"] is True
    names = {s["source_name"] for s in h["discovery_sources"]}
    assert "telegram_signals" in names
    # no pipeline/discovery attached in tests: must say so rather than claim "connected"
    assert any(s["status"] == "not_running" for s in h["discovery_sources"])
    assert h["agent_engine_status"] == "not_running"


async def test_sse_stream_emits_real_portfolio(api):
    resp = await api.get("/api/stream/events", params={"limit": 2})
    assert resp.status_code == 200 and "portfolio_equity" in resp.text


async def test_calls_show_the_contract_and_the_decision(api, seeded):
    mint = seeded
    now = datetime.now(timezone.utc)
    async with SessionLocal() as s:
        s.add(
            Signal(
                chat_id=-100, message_id=uuid.uuid4().int % 10**12, message_text="call",
                message_created_at=now, token_address=mint, source_name="Alpha group",
            )  # fmt: skip
        )
        await s.commit()
    calls = (await api.get("/api/calls", params={"limit": 200})).json()
    async with SessionLocal() as s:
        await s.execute(delete(Signal).where(Signal.token_address == mint))
        await s.commit()
    mine = next(c for c in calls if c["mint_address"] == mint)
    assert mine["source"] == "Alpha group"
    assert mine["decision"]


async def test_sell_all_needs_confirmation(api):
    reply = await api.post("/api/controls/execute", json={"action": "sell_all"})
    assert reply.status_code == 400
    body = {"action": "sell_all", "confirmation": True}
    assert (await api.post("/api/controls/execute", json=body)).json()["success"]
