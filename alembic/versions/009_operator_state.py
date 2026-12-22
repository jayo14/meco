"""persist operator controls

Revision ID: 009_operator_state
Revises: 008_quantitative_research_learning
Create Date: 2026-12-21 00:00:00.000000

"""
import sqlalchemy as sa

from alembic import op

revision: str = "009_operator_state"
down_revision: str | None = "008_quantitative_research_learning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operator_state",
        sa.Column("key", sa.String(length=32), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("operator_state")
