"""add persisted GCD Cycle Radar tables"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "6a7b8c9d0e12"
down_revision: Union[str, Sequence[str], None] = "5e6f7a8b9c01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gcd_cycle_radar_runs",
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("universe_count", sa.Integer(), nullable=False),
        sa.Column("analysed_count", sa.Integer(), nullable=False),
        sa.Column("candidate_count", sa.Integer(), nullable=False),
        sa.Column("ready_count", sa.Integer(), nullable=False),
        sa.Column("watching_count", sa.Integer(), nullable=False),
        sa.Column("cycle_only_count", sa.Integer(), nullable=False),
        sa.Column("insufficient_history_count", sa.Integer(), nullable=False),
        sa.Column("stale_data_count", sa.Integer(), nullable=False),
        sa.Column("no_window_count", sa.Integer(), nullable=False),
        sa.Column("processing_error_count", sa.Integer(), nullable=False),
        sa.Column("issue", sa.Text(), nullable=True),
        sa.Column("completed_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("as_of_date"),
        schema="india",
    )
    op.create_table(
        "gcd_cycle_radar_candidates",
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("days_to_window", sa.Integer(), nullable=False),
        sa.Column("priority", sa.Float(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("as_of_date", "symbol"),
        schema="india",
    )
    op.create_index(
        "ix_india_gcd_cycle_radar_candidates_as_of_stage",
        "gcd_cycle_radar_candidates",
        ["as_of_date", "stage"],
        unique=False,
        schema="india",
    )


def downgrade() -> None:
    op.drop_index("ix_india_gcd_cycle_radar_candidates_as_of_stage", table_name="gcd_cycle_radar_candidates", schema="india")
    op.drop_table("gcd_cycle_radar_candidates", schema="india")
    op.drop_table("gcd_cycle_radar_runs", schema="india")
