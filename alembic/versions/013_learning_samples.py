"""calls judged and what happened to them, for training

Revision ID: 013_learning_samples
Revises: 012_live_trading
Create Date: 2026-12-22 00:00:00.000000

"""
import sqlalchemy as sa

from alembic import op

revision: str = "013_learning_samples"
down_revision: str | None = "012_live_trading"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learning_samples",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mint_address", sa.String(length=64), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("candidate", sa.Boolean(), nullable=False),
        sa.Column("model_id", sa.String(length=64), nullable=True),
        sa.Column("model_approved", sa.Boolean(), nullable=True),
        sa.Column("net_return_pct", sa.Float(), nullable=True),
    )
    op.create_index("ix_learning_samples_mint_address", "learning_samples", ["mint_address"])
    op.create_index("ix_learning_samples_decided_at", "learning_samples", ["decided_at"])
    op.create_index(
        "ix_learning_samples_waiting",
        "learning_samples",
        ["id"],
        postgresql_where=sa.text("net_return_pct IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("learning_samples")
