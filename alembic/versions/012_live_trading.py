"""keep practice and real trades apart, and an audit log

Revision ID: 012_live_trading
Revises: 011_trade_reviews
Create Date: 2026-12-22 00:00:00.000000

"""
import sqlalchemy as sa

from alembic import op

revision: str = "012_live_trading"
down_revision: str | None = "011_trade_reviews"
branch_labels = None
depends_on = None

LEDGERS = ("paper_positions", "paper_proposals", "portfolio_snapshots")


def upgrade() -> None:
    for table in LEDGERS:
        op.add_column(
            table,
            sa.Column("live", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("audit_log")
    for table in LEDGERS:
        op.drop_column(table, "live")
