"""Store official NSE deliverable share quantity."""
from alembic import op
import sqlalchemy as sa

revision = "3efc61bb754a"
down_revision = "1db8f81f3ce1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("prices", sa.Column("deliv_qty", sa.BigInteger()), schema="india")


def downgrade():
    op.drop_column("prices", "deliv_qty", schema="india")
