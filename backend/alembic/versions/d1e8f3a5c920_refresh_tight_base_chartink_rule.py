"""refresh tight base output for the Chartink rule

Revision ID: d1e8f3a5c920
Revises: c4f8e0d9b721
"""

from alembic import op


revision = "d1e8f3a5c920"
down_revision = "c4f8e0d9b721"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Old rows were generated with a non-Chartink raw-volume threshold.
    # They are derived output and are regenerated on the next scanner run.
    op.execute("TRUNCATE TABLE india.tight_base_3w_alerts")


def downgrade() -> None:
    # Deleted derived scan output cannot be reconstructed on downgrade.
    pass
