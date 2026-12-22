from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(primary_key=True)

    # Telegram
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    message_id: Mapped[int] = mapped_column(BigInteger)
    message_text: Mapped[str] = mapped_column(Text)
    message_created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    market_status: Mapped[str | None] = mapped_column(
        String(32),
        index=True,
    )

    validation_status: Mapped[str | None] = mapped_column(
        String(32),
        index=True,
    )

    source_name: Mapped[str | None] = mapped_column(String(255))
    source_username: Mapped[str | None] = mapped_column(String(255))

    # Token
    token_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    slippage: Mapped[float | None] = mapped_column(Float)

    # Solana
    decimals: Mapped[int | None] = mapped_column(Integer)
    supply: Mapped[int | None] = mapped_column(BigInteger)

    # Initial market observation
    pair_address: Mapped[str | None] = mapped_column(String(128))
    dex_id: Mapped[str | None] = mapped_column(String(64))

    price_usd: Mapped[float | None] = mapped_column(Float)
    liquidity_usd: Mapped[float | None] = mapped_column(Float)

    volume_5m: Mapped[float | None] = mapped_column(Float)
    volume_1h: Mapped[float | None] = mapped_column(Float)
    volume_24h: Mapped[float | None] = mapped_column(Float)

    buys_5m: Mapped[int | None] = mapped_column(Integer)
    sells_5m: Mapped[int | None] = mapped_column(Integer)

    price_change_5m: Mapped[float | None] = mapped_column(Float)
    price_change_1h: Mapped[float | None] = mapped_column(Float)
    price_change_24h: Mapped[float | None] = mapped_column(Float)

    market_cap: Mapped[float | None] = mapped_column(Float)
    fdv: Mapped[float | None] = mapped_column(Float)

    observed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )

class MarketObservation(Base):
    __tablename__ = "market_observations"

    __table_args__ = (
        UniqueConstraint(
            "signal_id",
            "target_seconds",
            name="uq_market_observation_signal_target",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    signal_id: Mapped[int] = mapped_column(
        ForeignKey("signals.id"),
        index=True,
    )

    token_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )

    pair_address: Mapped[str | None] = mapped_column(
        String(128),
    )

    dex_id: Mapped[str | None] = mapped_column(
        String(64),
    )

    observation_status: Mapped[str] = mapped_column(
        String(32),
        index=True,
        default="success",
    )

    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    target_seconds: Mapped[int] = mapped_column(Integer)

    seconds_since_signal: Mapped[int] = mapped_column(Integer)

    price_usd: Mapped[float | None] = mapped_column(Float)
    liquidity_usd: Mapped[float | None] = mapped_column(Float)

    volume_5m: Mapped[float | None] = mapped_column(Float)

    buys_5m: Mapped[int | None] = mapped_column(Integer)
    sells_5m: Mapped[int | None] = mapped_column(Integer)

    price_change_5m: Mapped[float | None] = mapped_column(Float)

class MarketPairObservation(Base):
    __tablename__ = "market_pair_observations"

    id: Mapped[int] = mapped_column(primary_key=True)

    signal_id: Mapped[int] = mapped_column(
        ForeignKey("signals.id"),
        index=True,
    )

    token_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )

    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    target_seconds: Mapped[int] = mapped_column(
        Integer,
        index=True,
    )

    seconds_since_signal: Mapped[int] = mapped_column(Integer)

    pair_address: Mapped[str] = mapped_column(
        String(128),
        index=True,
    )

    dex_id: Mapped[str] = mapped_column(String(64))

    url: Mapped[str | None] = mapped_column(Text)

    base_token_address: Mapped[str | None] = mapped_column(
        String(64),
    )

    base_token_name: Mapped[str | None] = mapped_column(
        String(255),
    )

    base_token_symbol: Mapped[str | None] = mapped_column(
        String(64),
    )

    quote_token_address: Mapped[str | None] = mapped_column(
        String(64),
    )

    quote_token_name: Mapped[str | None] = mapped_column(
        String(255),
    )

    quote_token_symbol: Mapped[str | None] = mapped_column(
        String(64),
    )

    price_native: Mapped[float | None] = mapped_column(Float)
    price_usd: Mapped[float | None] = mapped_column(Float)

    liquidity_usd: Mapped[float | None] = mapped_column(Float)

    volume_5m: Mapped[float | None] = mapped_column(Float)
    volume_1h: Mapped[float | None] = mapped_column(Float)
    volume_6h: Mapped[float | None] = mapped_column(Float)
    volume_24h: Mapped[float | None] = mapped_column(Float)

    buys_5m: Mapped[int | None] = mapped_column(Integer)
    sells_5m: Mapped[int | None] = mapped_column(Integer)

    price_change_5m: Mapped[float | None] = mapped_column(Float)
    price_change_1h: Mapped[float | None] = mapped_column(Float)
    price_change_6h: Mapped[float | None] = mapped_column(Float)
    price_change_24h: Mapped[float | None] = mapped_column(Float)

    market_cap: Mapped[float | None] = mapped_column(Float)
    fdv: Mapped[float | None] = mapped_column(Float)

    pair_created_at: Mapped[int | None] = mapped_column(BigInteger)


class Token(Base):
    __tablename__ = "tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    mint_address: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
    )
    name: Mapped[str | None] = mapped_column(String(255))
    symbol: Mapped[str | None] = mapped_column(String(64))
    decimals: Mapped[int | None] = mapped_column(Integer)
    total_supply: Mapped[int | None] = mapped_column(BigInteger)

    deployer_address: Mapped[str | None] = mapped_column(String(64), index=True)

    first_discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    first_discovery_source: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    verification_status: Mapped[str] = mapped_column(
        String(32),
        default="unverified",
        index=True,
    )
    lifecycle_state: Mapped[str] = mapped_column(
        String(32),
        default="discovered",
        index=True,
    )
    risk_score: Mapped[float | None] = mapped_column(Float)
    last_enriched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    metadata_uri: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    discovery_events: Mapped[list["DiscoveryEvent"]] = relationship(
        "DiscoveryEvent",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    sources: Mapped[list["TokenSource"]] = relationship(
        "TokenSource",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    security_profile: Mapped["TokenSecurityProfile | None"] = relationship(
        "TokenSecurityProfile",
        back_populates="token",
        uselist=False,
        cascade="all, delete-orphan",
    )
    metadata_record: Mapped["TokenMetadataRecord | None"] = relationship(
        "TokenMetadataRecord",
        back_populates="token",
        uselist=False,
        cascade="all, delete-orphan",
    )
    holder_snapshots: Mapped[list["TokenHolderSnapshot"]] = relationship(
        "TokenHolderSnapshot",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    market_snapshots: Mapped[list["TokenMarketSnapshot"]] = relationship(
        "TokenMarketSnapshot",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    lifecycle_events: Mapped[list["TokenLifecycleEvent"]] = relationship(
        "TokenLifecycleEvent",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    enrichment_tasks: Mapped[list["EnrichmentTask"]] = relationship(
        "EnrichmentTask",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    social_associations: Mapped[list["SocialTokenAssociation"]] = relationship(
        "SocialTokenAssociation",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    narrative_associations: Mapped[list["TokenNarrativeAssociation"]] = relationship(
        "TokenNarrativeAssociation",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    social_metrics: Mapped[list["SocialMetricsSnapshot"]] = relationship(
        "SocialMetricsSnapshot",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    social_findings: Mapped[list["SocialIntelligenceFinding"]] = relationship(
        "SocialIntelligenceFinding",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    investigations: Mapped[list["TokenInvestigation"]] = relationship(
        "TokenInvestigation",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    decisions: Mapped[list["TokenDecisionRecord"]] = relationship(
        "TokenDecisionRecord",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    paper_positions: Mapped[list["PaperPositionRecord"]] = relationship(
        "PaperPositionRecord",
        back_populates="token",
        cascade="all, delete-orphan",
    )
    paper_proposals: Mapped[list["PaperProposalRecord"]] = relationship(
        "PaperProposalRecord",
        back_populates="token",
        cascade="all, delete-orphan",
    )


class DiscoveryEvent(Base):
    __tablename__ = "discovery_events"

    id: Mapped[int] = mapped_column(primary_key=True)

    token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id"),
        index=True,
    )
    mint_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    source: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(64),
        index=True,
        default="token_created",
    )
    source_event_id: Mapped[str | None] = mapped_column(
        String(255),
        index=True,
    )
    signature: Mapped[str | None] = mapped_column(
        String(128),
        index=True,
    )
    slot: Mapped[int | None] = mapped_column(BigInteger)
    commitment: Mapped[str | None] = mapped_column(String(32))

    source_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    raw_payload: Mapped[dict | None] = mapped_column(JSON)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    is_duplicate: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
    )
    error_message: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token | None] = relationship(
        "Token",
        back_populates="discovery_events",
    )


class TokenSource(Base):
    __tablename__ = "token_sources"

    __table_args__ = (
        UniqueConstraint("token_id", "source", name="uq_token_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id"),
        index=True,
    )
    source: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )
    event_count: Mapped[int] = mapped_column(
        Integer,
        default=1,
    )
    source_metadata: Mapped[dict | None] = mapped_column(JSON)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="sources",
    )


class DiscoveryCheckpoint(Base):
    __tablename__ = "discovery_checkpoints"

    id: Mapped[int] = mapped_column(primary_key=True)

    source: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
    )
    last_signature: Mapped[str | None] = mapped_column(String(128))
    last_slot: Mapped[int | None] = mapped_column(BigInteger)
    last_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class StreamHealth(Base):
    __tablename__ = "stream_health"

    id: Mapped[int] = mapped_column(primary_key=True)

    source: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default="disconnected",
        index=True,
    )
    last_connected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    last_disconnected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    last_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    reconnect_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    events_received: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    valid_events: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    invalid_events: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    duplicate_events: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    new_tokens_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    processing_failures: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    last_processing_latency_ms: Mapped[float | None] = mapped_column(Float)
    last_source_latency_ms: Mapped[float | None] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class EnrichmentTask(Base):
    __tablename__ = "enrichment_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id"),
        index=True,
    )
    mint_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    task_type: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default="pending",
        index=True,
    )
    priority: Mapped[int] = mapped_column(
        Integer,
        default=10,
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    max_retries: Mapped[int] = mapped_column(
        Integer,
        default=3,
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    lock_token: Mapped[str | None] = mapped_column(String(64))
    lock_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    payload: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="enrichment_tasks",
    )


class TokenSecurityProfile(Base):
    __tablename__ = "token_security_profiles"

    __table_args__ = (
        UniqueConstraint("token_id", name="uq_security_token_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id"),
        unique=True,
        index=True,
    )
    mint_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    token_program: Mapped[str] = mapped_column(String(64))
    mint_authority: Mapped[str | None] = mapped_column(String(64))
    is_mintable: Mapped[bool] = mapped_column(Boolean, default=False)
    freeze_authority: Mapped[str | None] = mapped_column(String(64))
    is_freezable: Mapped[bool] = mapped_column(Boolean, default=False)
    permanent_delegate: Mapped[str | None] = mapped_column(String(64))
    metadata_update_authority: Mapped[str | None] = mapped_column(String(64))
    is_mutable: Mapped[bool | None] = mapped_column(Boolean)
    has_transfer_fee: Mapped[bool] = mapped_column(Boolean, default=False)
    transfer_fee_basis_points: Mapped[int | None] = mapped_column(Integer)
    is_lp_burned_or_locked: Mapped[bool | None] = mapped_column(Boolean)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)
    risk_factors: Mapped[list | None] = mapped_column(JSON)
    verified_facts: Mapped[list | None] = mapped_column(JSON)
    raw_onchain_data: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="security_profile",
    )


class TokenMetadataRecord(Base):
    __tablename__ = "token_metadata_records"

    __table_args__ = (
        UniqueConstraint("token_id", name="uq_metadata_token_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id"),
        unique=True,
        index=True,
    )
    mint_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    name: Mapped[str | None] = mapped_column(String(255))
    symbol: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    image_uri: Mapped[str | None] = mapped_column(Text)
    metadata_uri: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(String(255))
    telegram: Mapped[str | None] = mapped_column(String(255))
    twitter: Mapped[str | None] = mapped_column(String(255))
    discord: Mapped[str | None] = mapped_column(String(255))
    launchpad: Mapped[str | None] = mapped_column(String(64))
    is_uri_fetched: Mapped[bool] = mapped_column(Boolean, default=False)
    uri_fetch_error: Mapped[str | None] = mapped_column(Text)
    raw_offchain_metadata: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="metadata_record",
    )


class TokenHolderSnapshot(Base):
    __tablename__ = "token_holder_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id"),
        index=True,
    )
    mint_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    total_holders_count: Mapped[int | None] = mapped_column(Integer)
    top10_concentration_pct: Mapped[float | None] = mapped_column(Float)
    top20_concentration_pct: Mapped[float | None] = mapped_column(Float)
    deployer_address: Mapped[str | None] = mapped_column(String(64))
    deployer_holding_pct: Mapped[float | None] = mapped_column(Float)
    top_holders: Mapped[list | None] = mapped_column(JSON)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="holder_snapshots",
    )


class TokenMarketSnapshot(Base):
    __tablename__ = "token_market_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id"),
        index=True,
    )
    mint_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    primary_pair_address: Mapped[str | None] = mapped_column(String(128))
    primary_dex_id: Mapped[str | None] = mapped_column(String(64))
    price_usd: Mapped[float | None] = mapped_column(Float)
    liquidity_usd: Mapped[float | None] = mapped_column(Float)
    market_cap: Mapped[float | None] = mapped_column(Float)
    fdv: Mapped[float | None] = mapped_column(Float)
    volume_5m: Mapped[float | None] = mapped_column(Float)
    volume_1h: Mapped[float | None] = mapped_column(Float)
    volume_24h: Mapped[float | None] = mapped_column(Float)
    buys_5m: Mapped[int | None] = mapped_column(Integer)
    sells_5m: Mapped[int | None] = mapped_column(Integer)
    price_change_5m: Mapped[float | None] = mapped_column(Float)
    price_change_1h: Mapped[float | None] = mapped_column(Float)
    price_change_24h: Mapped[float | None] = mapped_column(Float)
    pairs_count: Mapped[int] = mapped_column(Integer, default=1)
    earliest_pair_created_at: Mapped[int | None] = mapped_column(BigInteger)
    pool_age_seconds: Mapped[int | None] = mapped_column(Integer)
    pairs_data: Mapped[list | None] = mapped_column(JSON)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="market_snapshots",
    )


class TokenLifecycleEvent(Base):
    __tablename__ = "token_lifecycle_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id"),
        index=True,
    )
    mint_address: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    from_state: Mapped[str | None] = mapped_column(String(32))
    to_state: Mapped[str] = mapped_column(
        String(32),
        index=True,
    )
    reason: Mapped[str | None] = mapped_column(Text)
    event_metadata: Mapped[dict | None] = mapped_column(JSON)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        default=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="lifecycle_events",
    )


class SocialPost(Base):
    __tablename__ = "social_posts"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(
        String(32),
        index=True,
    )
    external_id: Mapped[str] = mapped_column(
        String(255),
        index=True,
    )
    author_id: Mapped[str] = mapped_column(
        String(255),
        index=True,
    )
    author_username: Mapped[str | None] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text)
    sanitized_content: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        default=lambda: datetime.now(timezone.utc),
    )
    likes_count: Mapped[int] = mapped_column(Integer, default=0)
    reposts_count: Mapped[int] = mapped_column(Integer, default=0)
    replies_count: Mapped[int] = mapped_column(Integer, default=0)
    views_count: Mapped[int] = mapped_column(Integer, default=0)
    referenced_mints: Mapped[list | None] = mapped_column(JSON)
    referenced_symbols: Mapped[list | None] = mapped_column(JSON)
    urls: Mapped[list | None] = mapped_column(JSON)
    language: Mapped[str] = mapped_column(String(10), default="en")
    raw_metadata: Mapped[dict | None] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_social_posts_source_ext_id"),
        Index("ix_social_posts_source_published", "source", "published_at"),
    )

    token_associations: Mapped[list["SocialTokenAssociation"]] = relationship(
        "SocialTokenAssociation",
        back_populates="social_post",
        cascade="all, delete-orphan",
    )
    narrative_associations: Mapped[list["SocialNarrativeAssociation"]] = relationship(
        "SocialNarrativeAssociation",
        back_populates="social_post",
        cascade="all, delete-orphan",
    )


class Narrative(Base):
    __tablename__ = "narratives"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(
        String(128),
        unique=True,
    )
    slug: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        index=True,
    )
    category: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    keywords: Mapped[list] = mapped_column(JSON)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32),
        index=True,
        default="active",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    social_associations: Mapped[list["SocialNarrativeAssociation"]] = relationship(
        "SocialNarrativeAssociation",
        back_populates="narrative",
        cascade="all, delete-orphan",
    )
    token_associations: Mapped[list["TokenNarrativeAssociation"]] = relationship(
        "TokenNarrativeAssociation",
        back_populates="narrative",
        cascade="all, delete-orphan",
    )
    metrics_snapshots: Mapped[list["SocialMetricsSnapshot"]] = relationship(
        "SocialMetricsSnapshot",
        back_populates="narrative",
        cascade="all, delete-orphan",
    )
    findings: Mapped[list["SocialIntelligenceFinding"]] = relationship(
        "SocialIntelligenceFinding",
        back_populates="narrative",
        cascade="all, delete-orphan",
    )


class SocialTokenAssociation(Base):
    __tablename__ = "social_token_associations"

    id: Mapped[int] = mapped_column(primary_key=True)
    social_post_id: Mapped[int] = mapped_column(
        ForeignKey("social_posts.id", ondelete="CASCADE"),
        index=True,
    )
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
    )
    match_type: Mapped[str] = mapped_column(
        String(32),
        index=True,
    )
    confidence: Mapped[float] = mapped_column(Float)
    match_evidence: Mapped[dict | None] = mapped_column(JSON)
    associated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        UniqueConstraint("social_post_id", "token_id", name="uq_post_token_assoc"),
    )

    social_post: Mapped[SocialPost] = relationship(
        "SocialPost",
        back_populates="token_associations",
    )
    token: Mapped[Token] = relationship(
        "Token",
        back_populates="social_associations",
    )


class SocialNarrativeAssociation(Base):
    __tablename__ = "social_narrative_associations"

    id: Mapped[int] = mapped_column(primary_key=True)
    social_post_id: Mapped[int] = mapped_column(
        ForeignKey("social_posts.id", ondelete="CASCADE"),
        index=True,
    )
    narrative_id: Mapped[int] = mapped_column(
        ForeignKey("narratives.id", ondelete="CASCADE"),
        index=True,
    )
    confidence: Mapped[float] = mapped_column(Float)
    matched_keywords: Mapped[list | None] = mapped_column(JSON)
    associated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        UniqueConstraint("social_post_id", "narrative_id", name="uq_post_narrative_assoc"),
    )

    social_post: Mapped[SocialPost] = relationship(
        "SocialPost",
        back_populates="narrative_associations",
    )
    narrative: Mapped[Narrative] = relationship(
        "Narrative",
        back_populates="social_associations",
    )


class TokenNarrativeAssociation(Base):
    __tablename__ = "token_narrative_associations"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
    )
    narrative_id: Mapped[int] = mapped_column(
        ForeignKey("narratives.id", ondelete="CASCADE"),
        index=True,
    )
    confidence: Mapped[float] = mapped_column(Float)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    first_associated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    last_associated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        UniqueConstraint("token_id", "narrative_id", name="uq_token_narrative_assoc"),
    )

    token: Mapped[Token] = relationship(
        "Token",
        back_populates="narrative_associations",
    )
    narrative: Mapped[Narrative] = relationship(
        "Narrative",
        back_populates="token_associations",
    )


class SocialMetricsSnapshot(Base):
    __tablename__ = "social_metrics_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
    )
    narrative_id: Mapped[int | None] = mapped_column(
        ForeignKey("narratives.id", ondelete="CASCADE"),
        index=True,
    )
    window_seconds: Mapped[int] = mapped_column(
        Integer,
        default=3600,
    )
    snapshot_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    mention_count: Mapped[int] = mapped_column(Integer, default=0)
    mention_velocity: Mapped[float] = mapped_column(Float, default=0.0)
    unique_authors_count: Mapped[int] = mapped_column(Integer, default=0)
    author_concentration: Mapped[float] = mapped_column(Float, default=0.0)
    total_engagement: Mapped[int] = mapped_column(Integer, default=0)
    engagement_velocity: Mapped[float] = mapped_column(Float, default=0.0)
    sentiment_positive: Mapped[float] = mapped_column(Float, default=0.0)
    sentiment_negative: Mapped[float] = mapped_column(Float, default=0.0)
    sentiment_neutral: Mapped[float] = mapped_column(Float, default=1.0)
    spam_score: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token | None] = relationship(
        "Token",
        back_populates="social_metrics",
    )
    narrative: Mapped[Narrative | None] = relationship(
        "Narrative",
        back_populates="metrics_snapshots",
    )


class SocialIntelligenceFinding(Base):
    __tablename__ = "social_intelligence_findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
    )
    narrative_id: Mapped[int | None] = mapped_column(
        ForeignKey("narratives.id", ondelete="CASCADE"),
        index=True,
    )
    finding_type: Mapped[str] = mapped_column(
        String(64),
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255))
    summary: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    supporting_evidence: Mapped[dict | None] = mapped_column(JSON)
    source_references: Mapped[list | None] = mapped_column(JSON)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token | None] = relationship(
        "Token",
        back_populates="social_findings",
    )
    narrative: Mapped[Narrative | None] = relationship(
        "Narrative",
        back_populates="findings",
    )


class TokenInvestigation(Base):
    __tablename__ = "token_investigations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    mint_address: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trigger: Mapped[str] = mapped_column(String(64), index=True, default="manual")
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    requested_agents: Mapped[list] = mapped_column(JSON, default=list)
    completed_agents: Mapped[list] = mapped_column(JSON, default=list)
    failed_agents: Mapped[list] = mapped_column(JSON, default=list)
    verdict: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completion_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        Index("ix_token_investigations_mint_status", "mint_address", "status"),
    )

    token: Mapped[Token | None] = relationship(
        "Token",
        back_populates="investigations",
    )
    agent_results: Mapped[list["AgentInvestigationResult"]] = relationship(
        "AgentInvestigationResult",
        back_populates="investigation",
        cascade="all, delete-orphan",
    )
    decisions: Mapped[list["TokenDecisionRecord"]] = relationship(
        "TokenDecisionRecord",
        back_populates="investigation",
        cascade="all, delete-orphan",
    )


class AgentInvestigationResult(Base):
    __tablename__ = "agent_investigation_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("token_investigations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    execution_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    findings: Mapped[list] = mapped_column(JSON, default=list)
    evidence_references: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    insufficient_evidence: Mapped[bool] = mapped_column(Boolean, default=False)
    unanswered_questions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    hard_risks: Mapped[list | None] = mapped_column(JSON, nullable=True)
    soft_warnings: Mapped[list | None] = mapped_column(JSON, nullable=True)
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    model_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tokens_used: Mapped[int | None] = mapped_column(Integer, nullable=True)
    execution_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        UniqueConstraint("investigation_id", "agent_name", name="uq_investigation_agent"),
    )

    investigation: Mapped[TokenInvestigation] = relationship(
        "TokenInvestigation",
        back_populates="agent_results",
    )


class TokenDecisionRecord(Base):
    __tablename__ = "token_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    mint_address: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    investigation_id: Mapped[str | None] = mapped_column(
        ForeignKey("token_investigations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    outcome: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    reasoning_summary: Mapped[str] = mapped_column(Text, nullable=False)
    dimension_scores: Mapped[dict] = mapped_column(JSON, nullable=False)
    hard_risk_violations: Mapped[list] = mapped_column(JSON, default=list)
    supporting_evidence: Mapped[list] = mapped_column(JSON, default=list)
    contradictory_evidence: Mapped[list] = mapped_column(JSON, default=list)
    risk_factors: Mapped[list] = mapped_column(JSON, default=list)
    missing_information: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    decision_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    expiration_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    scoring_config_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    explanation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        Index("ix_token_decisions_mint_outcome", "mint_address", "outcome"),
        Index("ix_token_decisions_active_exp", "is_active", "expiration_time"),
    )

    token: Mapped[Token | None] = relationship(
        "Token",
        back_populates="decisions",
    )
    investigation: Mapped[TokenInvestigation | None] = relationship(
        "TokenInvestigation",
        back_populates="decisions",
    )


class DecisionScoringConfigRecord(Base):
    __tablename__ = "decision_scoring_configs"

    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class DecisionReassessmentRecord(Base):
    __tablename__ = "decision_reassessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    mint_address: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delta_metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_emergency: Mapped[bool] = mapped_column(Boolean, default=False)
    should_reassess: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class PaperPositionRecord(Base):
    __tablename__ = "paper_positions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    live: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    proposal_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    mint_address: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    strategy_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, default="open")
    entry_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    capital_committed: Mapped[float] = mapped_column(Float, nullable=False)
    current_mark_price: Mapped[float] = mapped_column(Float, nullable=False)
    unrealised_pnl_usd: Mapped[float] = mapped_column(Float, default=0.0)
    realised_pnl_usd: Mapped[float] = mapped_column(Float, default=0.0)
    total_fees_paid_usd: Mapped[float] = mapped_column(Float, default=0.0)
    exit_conditions: Mapped[dict] = mapped_column(JSON, nullable=False)
    peak_price: Mapped[float] = mapped_column(Float, nullable=False)
    max_favourable_excursion_usd: Mapped[float] = mapped_column(Float, default=0.0)
    max_adverse_excursion_usd: Mapped[float] = mapped_column(Float, default=0.0)
    exit_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token | None] = relationship(
        "Token",
        back_populates="paper_positions",
    )
    orders: Mapped[list["PaperOrderRecord"]] = relationship(
        "PaperOrderRecord",
        back_populates="position",
        cascade="all, delete-orphan",
    )


class PaperOrderRecord(Base):
    __tablename__ = "paper_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    position_id: Mapped[str] = mapped_column(
        ForeignKey("paper_positions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    mint_address: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    side: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    order_type: Mapped[str] = mapped_column(String(32), nullable=False, default="market")
    requested_size_usd: Mapped[float] = mapped_column(Float, nullable=False)
    executed_size_usd: Mapped[float] = mapped_column(Float, nullable=False)
    executed_price: Mapped[float] = mapped_column(Float, nullable=False)
    executed_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    total_fees_usd: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="completed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    position: Mapped[PaperPositionRecord] = relationship(
        "PaperPositionRecord",
        back_populates="orders",
    )


class PaperProposalRecord(Base):
    __tablename__ = "paper_proposals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    live: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    mint_address: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    strategy_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    decision_id: Mapped[str | None] = mapped_column(
        ForeignKey("token_decisions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    proposed_entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    proposed_position_size_usd: Mapped[float] = mapped_column(Float, nullable=False)
    expected_slippage_pct: Mapped[float] = mapped_column(Float, default=1.5)
    max_acceptable_price_impact_pct: Mapped[float] = mapped_column(Float, default=3.0)
    exit_conditions: Mapped[dict] = mapped_column(JSON, nullable=False)
    risk_assessment: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposal_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    proposal_expiration: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    token: Mapped[Token | None] = relationship(
        "Token",
        back_populates="paper_proposals",
    )


class PortfolioSnapshotRecord(Base):
    __tablename__ = "portfolio_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    live: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    starting_capital: Mapped[float] = mapped_column(Float, nullable=False)
    available_capital: Mapped[float] = mapped_column(Float, nullable=False)
    reserved_capital: Mapped[float] = mapped_column(Float, nullable=False)
    open_positions_value: Mapped[float] = mapped_column(Float, nullable=False)
    realised_pnl: Mapped[float] = mapped_column(Float, default=0.0)
    unrealised_pnl: Mapped[float] = mapped_column(Float, default=0.0)
    total_fees: Mapped[float] = mapped_column(Float, default=0.0)
    net_equity: Mapped[float] = mapped_column(Float, nullable=False)
    peak_equity: Mapped[float] = mapped_column(Float, nullable=False)
    current_drawdown_pct: Mapped[float] = mapped_column(Float, default=0.0)
    open_positions_count: Mapped[int] = mapped_column(Integer, default=0)
    exposure_by_token: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    exposure_by_strategy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class ResearchDatasetRecord(Base):
    __tablename__ = "research_datasets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    feature_columns: Mapped[dict] = mapped_column(JSON, nullable=False)
    time_window_start: Mapped[str] = mapped_column(String(64), nullable=False)
    time_window_end: Mapped[str] = mapped_column(String(64), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class ModelArtifactRecordDB(Base):
    __tablename__ = "model_artifacts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    model_family: Mapped[str] = mapped_column(String(64), nullable=False)
    hyperparameters: Mapped[dict] = mapped_column(JSON, nullable=False)
    feature_columns: Mapped[dict] = mapped_column(JSON, nullable=False)
    trained_dataset_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    in_sample_metrics: Mapped[dict] = mapped_column(JSON, nullable=False)
    out_of_sample_metrics: Mapped[dict] = mapped_column(JSON, nullable=False)
    is_champion: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class StrategyVersionRecordDB(Base):
    __tablename__ = "strategy_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False)
    associated_model_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    associated_model_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class ResearchExperimentRecordDB(Base):
    __tablename__ = "research_experiments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    experiment_name: Mapped[str] = mapped_column(String(128), nullable=False)
    hypothesis: Mapped[str] = mapped_column(Text, nullable=False)
    dataset_manifest_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    strategy_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="configured")
    in_sample_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    out_of_sample_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    backtest_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    execution_notes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    tags: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PromotionAuditRecordDB(Base):
    __tablename__ = "promotion_audit_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    candidate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_version: Mapped[str] = mapped_column(String(32), nullable=False)
    prior_champion_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prior_champion_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    approval_reason: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluation_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


# Convenience Aliases
TokenDecisionDB = TokenDecisionRecord
PaperPositionDB = PaperPositionRecord





class OperatorStateRecord(Base):
    __tablename__ = "operator_state"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, nullable=False)


class TradeReviewRecord(Base):
    """A model ruling on an approved trade, kept to measure whether the models help."""

    __tablename__ = "trade_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    decision_id: Mapped[str] = mapped_column(String(36), index=True)
    mint_address: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(8))
    size_fraction: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text)
    opinions: Mapped[dict] = mapped_column(JSON)
    model: Mapped[str] = mapped_column(String(128))
    tokens_used: Mapped[int] = mapped_column(Integer)
    applied_to: Mapped[str] = mapped_column(String(8))  # entry | position | none
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )


class AuditLogRecord(Base):
    """Who did what with the owner's money and settings. Rows are only ever added."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class LearningSample(Base):
    """A coin as it looked when judged, and what buying it then would have returned."""

    __tablename__ = "learning_samples"
    __table_args__ = (
        Index(
            "ix_learning_samples_waiting",
            "id",
            postgresql_where=text("net_return_pct IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mint_address: Mapped[str] = mapped_column(String(64), index=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    entry_price: Mapped[float] = mapped_column(Float)
    features: Mapped[dict] = mapped_column(JSON)
    candidate: Mapped[bool] = mapped_column(Boolean)
    model_id: Mapped[str | None] = mapped_column(String(64))
    model_approved: Mapped[bool | None] = mapped_column(Boolean)
    net_return_pct: Mapped[float | None] = mapped_column(Float)
