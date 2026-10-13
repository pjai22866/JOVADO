"""add approved GCD Telegram alert policy

Revision ID: cb75e1a9d204
Revises: af3d41c8e765
"""

from alembic import op
import sqlalchemy as sa


revision = "cb75e1a9d204"
down_revision = "af3d41c8e765"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_alert_policies",
        sa.Column("policy_key", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("personal_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("group_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("monthly_plan_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("upcoming_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("focus_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("active_priority_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("policy_key"),
        schema="india",
    )


def downgrade() -> None:
    op.drop_table("telegram_alert_policies", schema="india")
