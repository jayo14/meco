"""record each token's deployer wallet

Revision ID: 010_token_deployer
Revises: 009_operator_state
Create Date: 2026-12-21 00:00:00.000000

"""
import sqlalchemy as sa

from alembic import op

revision: str = "010_token_deployer"
down_revision: str | None = "009_operator_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tokens", sa.Column("deployer_address", sa.String(length=64)))
    op.create_index("ix_tokens_deployer_address", "tokens", ["deployer_address"])
    # Backfill from launch events already collected.
    op.execute(
        """
        UPDATE tokens SET deployer_address = e.raw_payload->>'traderPublicKey'
        FROM discovery_events e
        WHERE e.token_id = tokens.id AND e.source = 'pumpportal'
          AND e.raw_payload->>'traderPublicKey' IS NOT NULL
          AND COALESCE(e.raw_payload->>'txType', 'create') = 'create'
        """
    )


def downgrade() -> None:
    op.drop_index("ix_tokens_deployer_address", table_name="tokens")
    op.drop_column("tokens", "deployer_address")
