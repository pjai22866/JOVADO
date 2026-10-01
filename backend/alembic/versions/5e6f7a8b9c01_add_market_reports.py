"""add persistent daily and weekly market reports"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "5e6f7a8b9c01"
down_revision: Union[str, Sequence[str], None] = "4c2d5e8a9f10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "market_reports",
        sa.Column("report_id", sa.String(), nullable=False),
        sa.Column("report_kind", sa.String(), nullable=False),
        sa.Column("market_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_refresh_run_id", sa.String(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("issue", sa.Text(), nullable=True),
        sa.Column("generated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["source_refresh_run_id"], ["india.market_refresh_runs.run_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("report_id"),
        sa.UniqueConstraint("report_kind", "market_date", name="uq_market_report_kind_date"),
        schema="india",
    )


def downgrade() -> None:
    op.drop_table("market_reports", schema="india")
