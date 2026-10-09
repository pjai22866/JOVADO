"""add protected portfolios and position ownership

Existing plans and manual positions intentionally remain unassigned. This
migration is additive: no older tracker or watchlist record is moved, deleted,
or exposed through a newly created portfolio.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c19d2e5f7a31"
down_revision: Union[str, Sequence[str], None] = "b17c4d0a9e31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "portfolios",
        sa.Column("portfolio_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("initial_capital", sa.Numeric(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("portfolio_id"),
        sa.UniqueConstraint("name", name="uq_portfolio_name"),
        schema="india",
    )
    op.create_table(
        "portfolio_sessions",
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("portfolio_id", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["portfolio_id"], ["india.portfolios.portfolio_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("session_id"),
        schema="india",
    )
    op.create_index("ix_portfolio_sessions_token", "portfolio_sessions", ["token_hash"], schema="india")
    op.add_column("risk_plans", sa.Column("portfolio_id", sa.String(), nullable=True), schema="india")
    op.add_column("position_records", sa.Column("portfolio_id", sa.String(), nullable=True), schema="india")
    op.create_foreign_key("fk_risk_plans_portfolio", "risk_plans", "portfolios", ["portfolio_id"], ["portfolio_id"], source_schema="india", referent_schema="india", ondelete="SET NULL")
    op.create_foreign_key("fk_position_records_portfolio", "position_records", "portfolios", ["portfolio_id"], ["portfolio_id"], source_schema="india", referent_schema="india", ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_position_records_portfolio", "position_records", schema="india", type_="foreignkey")
    op.drop_constraint("fk_risk_plans_portfolio", "risk_plans", schema="india", type_="foreignkey")
    op.drop_column("position_records", "portfolio_id", schema="india")
    op.drop_column("risk_plans", "portfolio_id", schema="india")
    op.drop_index("ix_portfolio_sessions_token", table_name="portfolio_sessions", schema="india")
    op.drop_table("portfolio_sessions", schema="india")
    op.drop_table("portfolios", schema="india")
