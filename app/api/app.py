"""
FastAPI Application Entrypoint for Meco Dashboard & Control Centre (Phase 8/9).
Production-hardened with secure logging, CORS validation, and operator authentication.
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes.agents import router as agents_router
from app.api.routes.auth import router as auth_router
from app.api.routes.calls import router as calls_router
from app.api.routes.controls import router as controls_router
from app.api.routes.decisions import router as decisions_router
from app.api.routes.discovery import router as discovery_router
from app.api.routes.health import router as health_router
from app.api.routes.learning import router as learning_router
from app.api.routes.limits import router as limits_router
from app.api.routes.overview import router as overview_router
from app.api.routes.research import router as research_router
from app.api.routes.settings import router as settings_router
from app.api.routes.stream import router as stream_router
from app.api.routes.tokens import router as tokens_router
from app.api.routes.trading import router as trading_router
from app.api.routes.wallet import router as wallet_router
from app.api.state import system_state
from app.config.settings import get_settings
from app.database.session import SessionLocal
from app.security.auth import CSRF_HEADER, verify_operator_access
from app.security.redaction import setup_secure_logging


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    async with SessionLocal() as session:
        await system_state.restore(session)
    yield


CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)


def create_app() -> FastAPI:
    """Create and configure the production-hardened Meco API application."""
    setup_secure_logging()
    settings = get_settings()

    app = FastAPI(
        lifespan=_lifespan,
        title="Meco Intelligence Dashboard & Control Centre API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        description="Comprehensive real-time monitoring and control gateway for Meco intelligence and paper trading operations.",
    )

    # Secure CORS configuration with explicit allowed origins
    origins = [orig.strip() for orig in settings.cors_allowed_origins.split(",") if orig.strip()]
    if not origins:
        origins = [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key", CSRF_HEADER],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        # Only Miko's own scripts may run on a page that can move money.
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return response

    @app.get("/api/alive")
    async def alive() -> dict:
        return {"alive": True}

    # Sign-in is public; everything else is the owner's alone.
    app.include_router(auth_router, prefix="/api")
    owner_only = [Depends(verify_operator_access)]
    for router in (
        overview_router,
        discovery_router,
        tokens_router,
        agents_router,
        decisions_router,
        trading_router,
        research_router,
        health_router,
        controls_router,
        limits_router,
        wallet_router,
        learning_router,
        settings_router,
        calls_router,
        stream_router,
    ):
        app.include_router(router, prefix="/api", dependencies=owner_only)

    # Serve the built dashboard (frontend/dist) from the same origin when it exists.
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (dist / "index.html").exists():
        if (dist / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        async def dashboard():
            return FileResponse(dist / "index.html")
    else:

        @app.get("/")
        async def root():
            return {
                "name": "Meco Intelligence API",
                "status": "operational",
                "version": "1.0.0",
                "dashboard": "not built (run `npm ci && npm run build` in frontend/)",
            }

    return app


app = create_app()
