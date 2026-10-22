"""Persist bounded Telegram observations and retry-safe alert transitions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a7c9e1f3b567"
down_revision = "f6b8d0e2a456"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("telegram_monitor_state",
        sa.Column("scope", sa.String(), primary_key=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False), schema="india")


def downgrade():
    op.drop_table("telegram_monitor_state", schema="india")
