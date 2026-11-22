"""Preserve official settlement series on each dated NSE cash row."""
from alembic import op
import sqlalchemy as sa
revision = "51a7c2d9e806"
down_revision = "3efc61bb754a"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("prices", sa.Column("series", sa.String(8), nullable=True), schema="india")

def downgrade():
    op.drop_column("prices", "series", schema="india")
