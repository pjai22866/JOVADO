"""refresh inside bar output for strict Chartink thresholds

Revision ID: e2a7c9d4f630
Revises: d1e8f3a5c920
"""

from alembic import op


revision = "e2a7c9d4f630"
down_revision = "d1e8f3a5c920"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Old rows used >= at the price and volume boundaries. They are derived
    # output and are regenerated with the strict Chartink rule on next run.
    op.execute("TRUNCATE TABLE india.inside_bar_alerts")


def downgrade() -> None:
    # Deleted derived scan output cannot be reconstructed on downgrade.
    pass
