"""share chart drawings across chart surfaces

Revision ID: 0f8b7f8a5b13
Revises: dacfaa56efb0
Create Date: 2026-09-15 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0f8b7f8a5b13"
down_revision: Union[str, Sequence[str], None] = "dacfaa56efb0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE india.chart_drawings SET symbol = upper(trim(symbol))")
    op.execute(
        """
        UPDATE india.chart_drawings
        SET timeframe = CASE lower(replace(replace(trim(timeframe), ' ', ''), '_', ''))
          WHEN '15' THEN '15m' WHEN '15min' THEN '15m' WHEN '15minute' THEN '15m'
          WHEN '60' THEN '1h' WHEN '60m' THEN '1h' WHEN '1hour' THEN '1h' WHEN 'hourly' THEN '1h'
          WHEN 'd' THEN '1d' WHEN 'day' THEN '1d' WHEN 'daily' THEN '1d'
          WHEN 'w' THEN '1w' WHEN 'week' THEN '1w' WHEN 'weekly' THEN '1w'
          WHEN 'm' THEN '1m' WHEN 'month' THEN '1m' WHEN 'monthly' THEN '1m' WHEN '1mo' THEN '1m'
          ELSE lower(replace(replace(trim(timeframe), ' ', ''), '_', ''))
        END
        """
    )
    op.drop_index("ix_chart_drawings_lookup", table_name="chart_drawings", schema="india")
    op.create_index(
        "ix_chart_drawings_lookup",
        "chart_drawings",
        ["symbol", "timeframe"],
        unique=False,
        schema="india",
    )


def downgrade() -> None:
    op.drop_index("ix_chart_drawings_lookup", table_name="chart_drawings", schema="india")
    op.create_index(
        "ix_chart_drawings_lookup",
        "chart_drawings",
        ["symbol", "timeframe", "chart_context"],
        unique=False,
        schema="india",
    )
