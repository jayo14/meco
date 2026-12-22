"""
Unified Application Runner & Daemon Supervisor for Meco (Phase 9).
Provides a resilient, single-process or multi-subsystem daemon entrypoint for Ubuntu systemd.
Coordinates:
- Database connection verification & auto-reconnect.
- Pending observation task recovery.
- Token discovery and enrichment orchestrator.
- FastAPI Dashboard & Control Centre server.
- Graceful shutdown on SIGTERM / SIGINT with task draining.
"""
import asyncio
import logging
import signal
import sys
from typing import Any

import uvicorn

from app.agents.review import TradeReviewer
from app.config.settings import get_settings
from app.control.llm_settings import build_llm_client
from app.database.session import SessionLocal
from app.discovery.engine import DiscoveryEngine
from app.discovery.models import NormalizedDiscoveryEvent
from app.discovery.pumpportal import PumpPortalDiscoveryAdapter
from app.discovery.solana_rpc import SolanaRpcDiscoveryAdapter
from app.intelligence.orchestrator import TokenIntelligenceOrchestrator
from app.learning.service import Learner
from app.market.jupiter import JupiterClient
from app.market.observer import recover_pending_observations
from app.security.redaction import setup_secure_logging
from app.telegram.bot import TelegramBot
from app.trading.live_setup import build_venue
from app.trading.route_check import RoundTripCheck

logging.basicConfig(
    format="[%(levelname)s %(asctime)s] %(name)s: %(message)s",
    level=logging.INFO,
)
setup_secure_logging()
logger = logging.getLogger("meco.runner")


async def run_supervisor(
    run_discovery: bool = True,
    run_api: bool = True,
    run_pipeline: bool | None = None,
) -> None:
    """Supervised runner for the Meco daemon: discovery -> enrichment -> agents -> decisions -> paper trading + API."""
    from app.api.app import app as fastapi_app
    from app.api.state import system_state
    from app.pipeline.service import (
        PipelineConfig,
        TradingPipeline,
        ensure_enrichment_scheduled,
    )

    settings = get_settings()
    if run_pipeline is None:
        run_pipeline = run_discovery and settings.enable_pipeline
    logger.info("Initializing Meco daemon (discovery=%s, pipeline=%s, api=%s)...", run_discovery, run_pipeline, run_api)

    # 1. Recover any unrecorded observation checkpoints from prior restart
    try:
        recovered = await recover_pending_observations(SessionLocal, lookback_hours=25)
        if recovered > 0:
            logger.info("Durable checkpoint recovery: %d unrecorded observations resumed/cataloged.", recovered)
    except Exception as e:
        logger.warning("Checkpoint recovery warning: %s", e)

    discovery_engine: DiscoveryEngine | None = None
    orchestrator: TokenIntelligenceOrchestrator | None = None
    pipeline: TradingPipeline | None = None
    server_task: asyncio.Task | None = None
    sweep_task: asyncio.Task | None = None
    bot_task: asyncio.Task | None = None
    api_server: uvicorn.Server | None = None

    stop_event = asyncio.Event()

    def handle_signal():
        logger.info("Termination signal received (SIGINT/SIGTERM). Initiating graceful shutdown...")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, handle_signal)
        except NotImplementedError:
            pass

    # Restore stop/pause flags and limits before anything can trade. A failure aborts startup.
    async with SessionLocal() as session:
        await system_state.restore(session)

    try:
        # 2. Discovery + enrichment
        if run_discovery:
            discovery_engine = DiscoveryEngine(is_paused=lambda: system_state.is_discovery_paused)
            orchestrator = TokenIntelligenceOrchestrator(
                SessionLocal, is_paused=lambda: system_state.is_enrichment_paused
            )
            system_state.discovery_engine = discovery_engine
            system_state.enrichment_orchestrator = orchestrator

            async def on_token_discovered(token: Any, event: NormalizedDiscoveryEvent, is_new: bool) -> None:
                if is_new and orchestrator:
                    try:
                        await orchestrator.schedule_initial_enrichment(token.id, token.mint_address)
                    except Exception as err:
                        logger.warning("Failed scheduling initial enrichment for %s: %s", token.mint_address, err)

            if settings.enable_pumpportal_discovery:
                discovery_engine.register_adapter(
                    PumpPortalDiscoveryAdapter(
                        ws_url=settings.pumpportal_ws_url,
                        heartbeat_interval=settings.discovery_ws_heartbeat_interval,
                        reconnect_min_delay=settings.discovery_reconnect_min_delay,
                        reconnect_max_delay=settings.discovery_reconnect_max_delay,
                    )
                )
            if settings.enable_solana_rpc_discovery:
                discovery_engine.register_adapter(
                    SolanaRpcDiscoveryAdapter(
                        ws_url=settings.resolved_solana_ws_url,
                        commitment="confirmed",
                        heartbeat_interval=settings.discovery_ws_heartbeat_interval,
                        reconnect_min_delay=settings.discovery_reconnect_min_delay,
                        reconnect_max_delay=settings.discovery_reconnect_max_delay,
                    )
                )

            discovery_engine.subscribe_token_discovered(on_token_discovered)
            await orchestrator.start()
            await discovery_engine.start()
            logger.info("Discovery and enrichment engines operational.")

            async def sweep_unenriched() -> None:
                # Tokens registered by other processes (e.g. the Telegram listener) get no callback here.
                while True:
                    try:
                        n = await ensure_enrichment_scheduled(SessionLocal, orchestrator)
                        if n:
                            logger.info("Scheduled enrichment for %d externally-registered tokens.", n)
                    except asyncio.CancelledError:
                        raise
                    except Exception as err:
                        logger.warning("Enrichment sweep failed: %s", err)
                    await asyncio.sleep(60.0)

            sweep_task = asyncio.create_task(sweep_unenriched())

        # 3. Investigation -> decision -> paper trading pipeline
        if run_pipeline:
            async with SessionLocal() as session:
                llm = await build_llm_client(session, (settings.api_auth_token or "").strip())
                jupiter = JupiterClient(settings.jupiter_api_key)  # one rate limit for both uses
                venue = await build_venue(session, settings, jupiter)
            pipeline = TradingPipeline(
                SessionLocal,
                system_state.paper_engine,
                state=system_state,
                decision_engine=system_state.decision_engine,
                config=PipelineConfig(
                    decision_interval=settings.pipeline_decision_interval,
                    monitor_interval=settings.pipeline_monitor_interval,
                    batch_size=settings.pipeline_batch_size,
                    max_token_age_seconds=settings.pipeline_max_token_age_seconds,
                    enable_trading=settings.enable_paper_trading,
                ),
                reviewer=TradeReviewer(llm),
                venue=venue,
                learner=Learner(SessionLocal),
                route_check=(
                    RoundTripCheck(
                        jupiter,
                        probe_sol=settings.sell_check_probe_sol,
                        max_loss_pct=settings.max_round_trip_loss_pct,
                    )
                    if settings.enable_sell_check
                    else None
                ),
            )
            system_state.pipeline = pipeline
            secret = (settings.api_auth_token or "").strip()
            if secret:
                # Idles until a bot token is saved in the web client.
                bot = TelegramBot(system_state, SessionLocal, secret)
                pipeline.notify = bot.notify
                bot_task = asyncio.create_task(bot.run())
            await pipeline.start()

        # The API always reports persisted ledger state, even when the pipeline itself is not running.
        if not run_pipeline:
            from app.trading.persistence import PersistenceManager

            try:
                async with SessionLocal() as session:
                    await PersistenceManager.recover_engine_state(session, system_state.paper_engine)
            except Exception as err:
                logger.warning("Could not restore paper-trading state for the API: %s", err)

        # 4. Dashboard / control API (same process, so it shares the live engine state)
        if run_api:
            config = uvicorn.Config(
                fastapi_app,
                host=settings.api_host,
                port=settings.api_port,
                log_level=settings.log_level.lower(),
                access_log=False,
            )
            api_server = uvicorn.Server(config)
            api_server.install_signal_handlers = lambda: None  # our handler owns SIGINT/SIGTERM
            server_task = asyncio.create_task(api_server.serve())
            logger.info("API & Control Centre listening on http://%s:%d", settings.api_host, settings.api_port)

        # 5. Supervision loop
        while not stop_event.is_set():
            await asyncio.sleep(1.0)
            if server_task and server_task.done():
                logger.error("API server task exited unexpectedly (%s). Shutting down.", server_task.exception())
                break
    except asyncio.CancelledError:
        pass
    finally:
        logger.info("Beginning graceful shutdown sequence...")
        if api_server:
            api_server.should_exit = True
            if server_task:
                try:
                    await asyncio.wait_for(server_task, timeout=15.0)
                except Exception:
                    server_task.cancel()
            logger.info("API server stopped.")
        if sweep_task:
            sweep_task.cancel()
        if bot_task:
            bot_task.cancel()
        if pipeline:
            await pipeline.stop()
        if discovery_engine:
            await discovery_engine.stop()
            logger.info("Discovery engine stopped.")
        if orchestrator:
            await orchestrator.stop()
        logger.info("All Meco subsystems gracefully shut down.")


def main():
    """Command-line entrypoint for systemd or local execution."""
    run_discovery = "--no-discovery" not in sys.argv
    run_api = "--no-api" not in sys.argv
    run_pipeline = False if "--no-pipeline" in sys.argv else None
    try:
        asyncio.run(run_supervisor(run_discovery=run_discovery, run_api=run_api, run_pipeline=run_pipeline))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
