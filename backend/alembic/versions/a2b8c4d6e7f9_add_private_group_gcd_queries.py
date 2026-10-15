"""add private, member-bound GCD results for family groups

Revision ID: a2b8c4d6e7f9
Revises: a1c7d2e3f4b5
"""

from alembic import op
import sqlalchemy as sa


revision = "a2b8c4d6e7f9"
down_revision = "a1c7d2e3f4b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_group_command_sessions",
        sa.Column("telegram_user_id", sa.String(), nullable=False),
        sa.Column("group_chat_id", sa.String(), nullable=False),
        sa.Column("mode", sa.String(), nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("telegram_user_id", "group_chat_id"),
        schema="india",
    )
    op.create_table(
        "telegram_private_research_queries",
        sa.Column("query_id", sa.String(), nullable=False),
        sa.Column("telegram_user_id", sa.String(), nullable=False),
        sa.Column("group_chat_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("query_id"),
        schema="india",
    )
    op.create_index(
        "ix_telegram_private_research_queries_expiry",
        "telegram_private_research_queries",
        ["expires_at"],
        schema="india",
    )


def downgrade() -> None:
    op.drop_index("ix_telegram_private_research_queries_expiry", table_name="telegram_private_research_queries", schema="india")
    op.drop_table("telegram_private_research_queries", schema="india")
    op.drop_table("telegram_group_command_sessions", schema="india")
