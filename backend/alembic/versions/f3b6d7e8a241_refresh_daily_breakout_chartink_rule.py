"""refresh daily breakout output for the Chartink rule

Revision ID: f3b6d7e8a241
Revises: e2a7c9d4f630
"""

from alembic import op


revision = "f3b6d7e8a241"
down_revision = "e2a7c9d4f630"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Old rows were produced with an extra raw-volume floor absent from the
    # Chartink formula. They are regenerated on the next scanner run.
    op.execute("TRUNCATE TABLE india.daily_breakout_alerts")


def downgrade() -> None:
    # Deleted derived scan output cannot be reconstructed on downgrade.
    pass
