"""add persistent market refresh run history"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "4c2d5e8a9f10"
down_revision: Union[str, Sequence[str], None] = "2d1f9d1e6c35"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "market_refresh_runs",
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("pipeline_key", sa.String(), nullable=False),
        sa.Column("market_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("run_id"),
        schema="india",
    )
    op.create_index(
        "ix_market_refresh_runs_pipeline_started",
        "market_refresh_runs",
        ["pipeline_key", "started_at"],
        unique=False,
        schema="india",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_market_refresh_runs_pipeline_started",
        table_name="market_refresh_runs",
        schema="india",
    )
    op.drop_table("market_refresh_runs", schema="india")
