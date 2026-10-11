"""retire the superseded EMA20 Chartink proxy scanner

Revision ID: f7c8d9e0a132
Revises: f3b6d7e8a241
"""

from alembic import op


revision = "f7c8d9e0a132"
down_revision = "f3b6d7e8a241"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The delivery/turnover proxy is retired in favour of the single exact
    # user-supplied 20 EMA (Chartink) formula. Its derived records must not
    # remain visible after the application switches to the honest
    # DATA_REQUIRED state when provider-only inputs are unavailable.
    op.execute("DELETE FROM india.scanner_runs WHERE scanner_id = 'native_21_ema20_chartink'")
    op.execute("TRUNCATE TABLE india.ema20_chartink_alerts")


def downgrade() -> None:
    # Deleted derived output cannot be reconstructed on downgrade.
    pass
