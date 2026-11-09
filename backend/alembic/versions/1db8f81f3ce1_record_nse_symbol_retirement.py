"""Preserve old tickers as historical symbols after confirmed NSE renames."""
from alembic import op
import sqlalchemy as sa

revision = "1db8f81f3ce1"
down_revision = "d0e2f4a6b892"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("nse_symbols", sa.Column("retired_on", sa.Date(), nullable=True), schema="india")


def downgrade():
    op.drop_column("nse_symbols", "retired_on", schema="india")
