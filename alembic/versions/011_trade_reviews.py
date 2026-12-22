"""keep every model ruling on a trade

Revision ID: 011_trade_reviews
Revises: 010_token_deployer
Create Date: 2026-12-21 00:00:00.000000

"""
import sqlalchemy as sa

from alembic import op

revision: str = "011_trade_reviews"
down_revision: str | None = "010_token_deployer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trade_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("decision_id", sa.String(length=36), nullable=False, index=True),
        sa.Column("mint_address", sa.String(length=64), nullable=False, index=True),
        sa.Column("action", sa.String(length=8), nullable=False),
        sa.Column("size_fraction", sa.Float(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("opinions", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("tokens_used", sa.Integer(), nullable=False),
        sa.Column("applied_to", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade() -> None:
    op.drop_table("trade_reviews")
