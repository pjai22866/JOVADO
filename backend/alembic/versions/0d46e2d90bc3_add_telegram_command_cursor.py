"""add durable Telegram command cursor

Revision ID: 0d46e2d90bc3
Revises: cb75e1a9d204
"""

from alembic import op
import sqlalchemy as sa


revision = "0d46e2d90bc3"
down_revision = "cb75e1a9d204"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_bot_cursors",
        sa.Column("cursor_key", sa.String(), nullable=False),
        sa.Column("last_update_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("cursor_key"),
        schema="india",
    )


def downgrade() -> None:
    op.drop_table("telegram_bot_cursors", schema="india")
