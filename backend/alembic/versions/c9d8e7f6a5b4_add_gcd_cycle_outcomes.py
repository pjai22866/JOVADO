"""add persisted GCD cycle outcome audit

Revision ID: c9d8e7f6a5b4
Revises: b4d6f8a0c2e4
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "c9d8e7f6a5b4"
down_revision = "b4d6f8a0c2e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gcd_cycle_outcomes",
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("cycle_id", sa.String(), nullable=False),
        sa.Column("window_year", sa.Integer(), nullable=False),
        sa.Column("calendar_anchor", sa.Date(), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("window_sessions", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_as_of", sa.Date(), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=True),
        sa.Column("exit_date", sa.Date(), nullable=True),
        sa.Column("entry_close", sa.Float(), nullable=True),
        sa.Column("exit_close", sa.Float(), nullable=True),
        sa.Column("raw_return_pct", sa.Float(), nullable=True),
        sa.Column("directed_return_pct", sa.Float(), nullable=True),
        sa.Column("maximum_adverse_pct", sa.Float(), nullable=True),
        sa.Column("outcome", sa.String(), nullable=True),
        sa.Column("historical_evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("symbol", "cycle_id", "window_year"),
        schema="india",
    )
    op.create_index(
        "ix_india_gcd_cycle_outcomes_status_anchor",
        "gcd_cycle_outcomes",
        ["status", "calendar_anchor"],
        schema="india",
    )


def downgrade() -> None:
    op.drop_index("ix_india_gcd_cycle_outcomes_status_anchor", table_name="gcd_cycle_outcomes", schema="india")
    op.drop_table("gcd_cycle_outcomes", schema="india")
