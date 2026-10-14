"""add persistent Telegram research command sessions

Revision ID: a1c7d2e3f4b5
Revises: 0d46e2d90bc3
"""

from alembic import op
import sqlalchemy as sa


revision = "a1c7d2e3f4b5"
down_revision = "0d46e2d90bc3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_command_sessions",
        sa.Column("telegram_user_id", sa.String(), nullable=False),
        sa.Column("recipient_id", sa.String(), nullable=False),
        sa.Column("mode", sa.String(), nullable=True),
        sa.Column("last_symbol", sa.String(), nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["recipient_id"], ["india.telegram_recipients.recipient_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("telegram_user_id"),
        schema="india",
    )


def downgrade() -> None:
    op.drop_table("telegram_command_sessions", schema="india")
