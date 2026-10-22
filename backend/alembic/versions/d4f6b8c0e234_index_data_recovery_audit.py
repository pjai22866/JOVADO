"""Retain source evidence for idempotent constituent gap recovery."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d4f6b8c0e234"
down_revision = "c3e5a7b9d123"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("index_data_recovery_audit",
        sa.Column("scope", sa.String(), primary_key=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False), schema="india")


def downgrade():
    op.drop_table("index_data_recovery_audit", schema="india")
