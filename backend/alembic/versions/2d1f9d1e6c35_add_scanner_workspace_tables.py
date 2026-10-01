"""add scanner workspace source, strategy and personal-list tables"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "2d1f9d1e6c35"
down_revision: Union[str, Sequence[str], None] = "1f8c6e7a2b11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "scanner_runs",
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("scanner_id", sa.String(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("run_kind", sa.String(), nullable=False),
        sa.Column("status", sa.String(), server_default="IMPORTED", nullable=False),
        sa.Column("source_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("checksum", sa.String(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("imported_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("run_id"),
        sa.UniqueConstraint("scanner_id", "as_of_date", "run_kind", name="uq_scanner_run_date_kind"),
        schema="india",
    )
    op.create_table(
        "scanner_memberships",
        sa.Column("membership_id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("scanner_id", sa.String(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("result_status", sa.String(), server_default="MATCH", nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["india.scanner_runs.run_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("membership_id"),
        sa.UniqueConstraint("run_id", "symbol", name="uq_scanner_membership_run_symbol"),
        schema="india",
    )
    op.create_index("ix_scanner_memberships_symbol_date", "scanner_memberships", ["symbol", "as_of_date"], unique=False, schema="india")
    op.create_index("ix_scanner_memberships_scanner_date", "scanner_memberships", ["scanner_id", "as_of_date"], unique=False, schema="india")
    op.create_table(
        "strategy_memberships",
        sa.Column("membership_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("strategy_key", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("invalidation_timeframe", sa.String(), nullable=False),
        sa.Column("invalidation_level", sa.Numeric(), nullable=True),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("entered_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("membership_id"),
        sa.UniqueConstraint("symbol", "strategy_key", name="uq_strategy_membership_symbol_key"),
        schema="india",
    )
    op.create_index("ix_strategy_memberships_strategy_status", "strategy_memberships", ["strategy_key", "status"], unique=False, schema="india")
    op.create_table(
        "strategy_membership_events",
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("membership_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("strategy_key", sa.String(), nullable=False),
        sa.Column("previous_status", sa.String(), nullable=True),
        sa.Column("current_status", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("occurred_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["membership_id"], ["india.strategy_memberships.membership_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id"),
        schema="india",
    )
    op.create_index("ix_strategy_membership_events_symbol_time", "strategy_membership_events", ["symbol", "occurred_at"], unique=False, schema="india")
    op.create_table(
        "personal_filters",
        sa.Column("filter_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("universe", sa.String(), server_default="scanner_universe", nullable=False),
        sa.Column("conditions", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("filter_id"),
        schema="india",
    )
    op.create_table(
        "manual_watchlist_items",
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("symbol"),
        schema="india",
    )
    op.create_table(
        "manual_watchlist_flags",
        sa.Column("flag_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("flag_key", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("color", sa.String(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["symbol"], ["india.manual_watchlist_items.symbol"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("flag_id"),
        sa.UniqueConstraint("symbol", "flag_key", name="uq_manual_watchlist_flag_symbol_key"),
        schema="india",
    )


def downgrade() -> None:
    op.drop_table("manual_watchlist_flags", schema="india")
    op.drop_table("manual_watchlist_items", schema="india")
    op.drop_table("personal_filters", schema="india")
    op.drop_index("ix_strategy_membership_events_symbol_time", table_name="strategy_membership_events", schema="india")
    op.drop_table("strategy_membership_events", schema="india")
    op.drop_index("ix_strategy_memberships_strategy_status", table_name="strategy_memberships", schema="india")
    op.drop_table("strategy_memberships", schema="india")
    op.drop_index("ix_scanner_memberships_scanner_date", table_name="scanner_memberships", schema="india")
    op.drop_index("ix_scanner_memberships_symbol_date", table_name="scanner_memberships", schema="india")
    op.drop_table("scanner_memberships", schema="india")
    op.drop_table("scanner_runs", schema="india")
