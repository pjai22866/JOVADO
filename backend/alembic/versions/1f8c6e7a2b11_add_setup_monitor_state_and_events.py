"""add persistent multi-strategy setup monitor state and events"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "1f8c6e7a2b11"
down_revision: Union[str, Sequence[str], None] = "0f8b7f8a5b13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "setup_monitor_states",
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("report_id", sa.String(), nullable=False),
        sa.Column("snapshot_id", sa.String(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("overall_state", sa.String(), nullable=False),
        sa.Column("observation", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("last_seen_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("symbol"),
        schema="india",
    )
    op.create_table(
        "setup_monitor_events",
        sa.Column("transition_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("report_id", sa.String(), nullable=False),
        sa.Column("previous_report_id", sa.String(), nullable=True),
        sa.Column("previous_state", sa.String(), nullable=True),
        sa.Column("current_state", sa.String(), nullable=False),
        sa.Column("transition_kind", sa.String(), nullable=False),
        sa.Column("alert_eligible", sa.Boolean(), nullable=False),
        sa.Column("observed_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("transition_id"),
        schema="india",
    )
    op.create_index(
        "ix_setup_monitor_events_symbol_time",
        "setup_monitor_events",
        ["symbol", "observed_at"],
        unique=False,
        schema="india",
    )


def downgrade() -> None:
    op.drop_index("ix_setup_monitor_events_symbol_time", table_name="setup_monitor_events", schema="india")
    op.drop_table("setup_monitor_events", schema="india")
    op.drop_table("setup_monitor_states", schema="india")
