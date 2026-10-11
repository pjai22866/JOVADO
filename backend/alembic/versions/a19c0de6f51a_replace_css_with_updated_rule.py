"""replace legacy CSS scanner evidence with the updated Chartink rule

Revision ID: a19c0de6f51a
Revises: f42d6c7e1a9b
"""

from alembic import op
import sqlalchemy as sa


revision = "a19c0de6f51a"
down_revision = "f42d6c7e1a9b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The user explicitly replaced the legacy CSS rule. Historical rows use
    # incompatible RSI(5)/SMA50 evidence and must not survive the transition.
    op.execute("TRUNCATE TABLE india.css_alerts")
    op.drop_column("css_alerts", "rsi5", schema="india")
    op.drop_column("css_alerts", "sma50", schema="india")
    op.add_column("css_alerts", sa.Column("rsi7_yesterday", sa.Float(), nullable=False), schema="india")
    op.add_column("css_alerts", sa.Column("turnover_cr", sa.Float(), nullable=False), schema="india")


def downgrade() -> None:
    op.execute("TRUNCATE TABLE india.css_alerts")
    op.drop_column("css_alerts", "turnover_cr", schema="india")
    op.drop_column("css_alerts", "rsi7_yesterday", schema="india")
    op.add_column("css_alerts", sa.Column("rsi5", sa.Float(), nullable=False), schema="india")
    op.add_column("css_alerts", sa.Column("sma50", sa.Float(), nullable=False), schema="india")
