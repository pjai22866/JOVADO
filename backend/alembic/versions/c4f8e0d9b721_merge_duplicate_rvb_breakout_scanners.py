"""merge duplicate RVB breakout scanner records

Revision ID: c4f8e0d9b721
Revises: a19c0de6f51a
"""

from alembic import op


revision = "c4f8e0d9b721"
down_revision = "a19c0de6f51a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The user chose one authoritative RVB scanner. Its old Formula Workspace
    # run is incompatible with that single-source model; memberships cascade.
    op.execute("DELETE FROM india.scanner_runs WHERE scanner_id = 'custom_03_rvb_expansion'")
    # Existing tile rows used the superseded volume-gated implementation.
    # They are reproducible and must not display before the new scan runs.
    op.execute("TRUNCATE TABLE india.rvb_breakout_alerts")


def downgrade() -> None:
    # Deleted derived scan output cannot be reconstructed on downgrade.
    pass
