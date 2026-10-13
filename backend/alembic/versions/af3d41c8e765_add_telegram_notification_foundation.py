"""add local Telegram recipient and delivery records

Revision ID: af3d41c8e765
Revises: f7c8d9e0a132
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "af3d41c8e765"
down_revision = "f7c8d9e0a132"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_recipients",
        sa.Column("recipient_id", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("chat_id", sa.String(), nullable=False),
        sa.Column("recipient_type", sa.String(), nullable=False, server_default="PERSONAL"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("subscriptions", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("recipient_id"),
        sa.UniqueConstraint("chat_id", name="uq_telegram_recipient_chat"),
        schema="india",
    )
    op.create_table(
        "telegram_deliveries",
        sa.Column("delivery_id", sa.String(), nullable=False),
        sa.Column("event_key", sa.String(), nullable=False),
        sa.Column("recipient_id", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("message_preview", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="QUEUED"),
        sa.Column("provider_message_id", sa.String(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["recipient_id"], ["india.telegram_recipients.recipient_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("delivery_id"),
        sa.UniqueConstraint("event_key", "recipient_id", name="uq_telegram_delivery_event_recipient"),
        schema="india",
    )
    op.create_index("ix_telegram_deliveries_created", "telegram_deliveries", ["created_at"], unique=False, schema="india")


def downgrade() -> None:
    op.drop_index("ix_telegram_deliveries_created", table_name="telegram_deliveries", schema="india")
    op.drop_table("telegram_deliveries", schema="india")
    op.drop_table("telegram_recipients", schema="india")
