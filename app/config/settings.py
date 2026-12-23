from functools import lru_cache

from dotenv import load_dotenv
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The LLM client reads MECO_LLM_* straight from os.environ; make .env visible to it too.
load_dotenv()


class Settings(BaseSettings):
    app_name: str = "meco"
    app_env: str = "development"
    log_level: str = "INFO"

    # Optional: only required by the Telegram listener (validated there).
    telegram_api_id: int | None = None
    telegram_api_hash: str | None = None
    telegram_session_name: str = "meco"
    telegram_channels: str = ""

    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5432/meco"
    )

    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"
    # Comma-separated backup providers, tried in order when the main one fails.
    solana_rpc_fallback_urls: str = ""
    solana_rpc_rps: float = 8.0
    solana_ws_url: str | None = None
    pumpportal_ws_url: str = "wss://pumpportal.fun/api/data"

    enable_pumpportal_discovery: bool = True
    enable_solana_rpc_discovery: bool = True

    discovery_ws_heartbeat_interval: float = 30.0
    discovery_reconnect_min_delay: float = 1.0
    discovery_reconnect_max_delay: float = 60.0

    # Social Intelligence settings
    x_api_bearer_token: str | None = None
    enable_x_social: bool = False
    enable_rss_social: bool = True
    enable_telegram_social: bool = True
    rss_feeds: str = (
        "https://cointelegraph.com/rss,"
        "https://www.coindesk.com/arc/outboundfeeds/rss/,"
        "https://decrypt.co/feed"
    )
    social_poll_interval: float = 60.0

    # Production Database Connection Pooling
    db_pool_size: int = 10
    db_max_overflow: int = 5
    db_pool_recycle: int = 300
    db_pool_timeout: float = 30.0
    db_pool_pre_ping: bool = True

    # Autonomous trading pipeline (practice unless live_trading is set)
    enable_pipeline: bool = True
    enable_paper_trading: bool = True
    paper_starting_capital_usd: float = 10000.0
    # Before entering, require that the token can be bought and sold back through Jupiter.
    jupiter_api_key: str | None = None
    enable_sell_check: bool = True
    sell_check_probe_sol: float = 0.05
    max_round_trip_loss_pct: float = 15.0
    pipeline_decision_interval: float = 10.0
    pipeline_monitor_interval: float = 2.0
    pipeline_batch_size: int = 5
    pipeline_max_token_age_seconds: int = 6 * 3600

    # Real money. Needs the signer, and an owner signed in once. See docs/DEPLOY.md.
    live_trading: bool = False
    # Skips the practice record that real money otherwise requires (app/trading/readiness.py).
    live_without_practice_record: bool = False
    signer_socket: str | None = None
    live_buy_slippage_bps: int = 1000
    live_sell_slippage_bps: int = 2000

    # Security & API settings
    api_auth_token: str | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_allowed_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("telegram_api_id", "telegram_api_hash", mode="before")
    @classmethod
    def _blank_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def rpc_urls(self) -> list[str]:
        urls = [self.solana_rpc_url, *self.solana_rpc_fallback_urls.split(",")]
        return [u.strip() for u in urls if u.strip()]

    @property
    def resolved_solana_ws_url(self) -> str:
        if self.solana_ws_url and self.solana_ws_url.strip():
            return self.solana_ws_url.strip()
        rpc = self.solana_rpc_url.strip()
        if rpc.startswith("https://"):
            return "wss://" + rpc[8:]
        if rpc.startswith("http://"):
            return "ws://" + rpc[7:]
        return "wss://api.mainnet-beta.solana.com"

    @property
    def telegram_channel_ids(self) -> list[int]:
        if not self.telegram_channels.strip():
            return []

        return [
            int(channel.strip())
            for channel in self.telegram_channels.split(",")
            if channel.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
