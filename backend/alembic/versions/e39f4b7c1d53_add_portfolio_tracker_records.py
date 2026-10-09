"""add portfolio additions and hybrid tracker records

Revision ID: e39f4b7c1d53
Revises: d28f3a6b8c42
Create Date: 2026-10-09
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "e39f4b7c1d53"
down_revision = "d28f3a6b8c42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("position_exits", sa.Column("cost_basis", sa.Float(), nullable=True), schema="india")
    op.add_column("position_exits", sa.Column("charges", sa.Float(), nullable=False, server_default="0"), schema="india")
    op.create_table(
        "position_additions",
        sa.Column("addition_id", sa.String(), nullable=False),
        sa.Column("position_id", sa.String(), nullable=False),
        sa.Column("added_on", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("charges", sa.Float(), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["position_id"], ["india.position_records.position_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("addition_id"),
        schema="india",
    )
    op.create_index("ix_position_additions_position", "position_additions", ["position_id", "added_on"], unique=False, schema="india")
    op.create_table(
        "trade_gate_reviews",
        sa.Column("review_id", sa.String(), nullable=False),
        sa.Column("portfolio_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("setup", sa.String(), nullable=True),
        sa.Column("decision", sa.String(), nullable=False, server_default="WATCH"),
        sa.Column("checklist_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("reviewed_on", sa.Date(), nullable=False),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["portfolio_id"], ["india.portfolios.portfolio_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("review_id"),
        schema="india",
    )
    op.create_index("ix_trade_gate_reviews_portfolio_symbol", "trade_gate_reviews", ["portfolio_id", "symbol"], unique=False, schema="india")
    op.create_table(
        "daily_journal_entries",
        sa.Column("journal_id", sa.String(), nullable=False),
        sa.Column("portfolio_id", sa.String(), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["portfolio_id"], ["india.portfolios.portfolio_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("journal_id"),
        schema="india",
    )
    op.create_index("ix_daily_journal_entries_portfolio_date", "daily_journal_entries", ["portfolio_id", "entry_date"], unique=False, schema="india")


def downgrade() -> None:
    op.drop_index("ix_daily_journal_entries_portfolio_date", table_name="daily_journal_entries", schema="india")
    op.drop_table("daily_journal_entries", schema="india")
    op.drop_index("ix_trade_gate_reviews_portfolio_symbol", table_name="trade_gate_reviews", schema="india")
    op.drop_table("trade_gate_reviews", schema="india")
    op.drop_index("ix_position_additions_position", table_name="position_additions", schema="india")
    op.drop_table("position_additions", schema="india")
    op.drop_column("position_exits", "charges", schema="india")
    op.drop_column("position_exits", "cost_basis", schema="india")
