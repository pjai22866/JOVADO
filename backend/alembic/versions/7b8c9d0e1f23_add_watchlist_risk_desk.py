"""add personal watchlist lists, risk plans and position records

The migration is additive. Existing manual watchlist symbols, notes and flags
stay untouched and are placed in the default My Watchlist list.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7b8c9d0e1f23"
down_revision: Union[str, Sequence[str], None] = "6a7b8c9d0e12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


DEFAULT_LISTS = (
    ("my-watchlist", "My Watchlist", 0),
    ("daily-focus", "Daily Focus", 10),
    ("intraday", "Intraday", 20),
    ("positional", "Positional", 30),
    ("review-later", "Review Later", 40),
)


def upgrade() -> None:
    op.create_table(
        "watchlist_lists",
        sa.Column("list_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("list_id"),
        sa.UniqueConstraint("name", name="uq_watchlist_list_name"),
        schema="india",
    )
    op.create_table(
        "watchlist_list_members",
        sa.Column("membership_id", sa.String(), nullable=False),
        sa.Column("list_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("source", sa.String(), server_default="manual", nullable=False),
        sa.Column("added_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["list_id"], ["india.watchlist_lists.list_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["symbol"], ["india.manual_watchlist_items.symbol"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("membership_id"),
        sa.UniqueConstraint("list_id", "symbol", name="uq_watchlist_list_member"),
        schema="india",
    )
    op.create_table(
        "risk_plans",
        sa.Column("plan_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("capital_available", sa.Numeric(), nullable=False),
        sa.Column("max_loss", sa.Numeric(), nullable=False),
        sa.Column("entry_price", sa.Numeric(), nullable=False),
        sa.Column("stop_loss", sa.Numeric(), nullable=False),
        sa.Column("target_price", sa.Numeric(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("plan_id"),
        schema="india",
    )
    op.create_table(
        "position_records",
        sa.Column("position_id", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("opened_on", sa.Date(), nullable=False),
        sa.Column("entry_price", sa.Numeric(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("stop_loss", sa.Numeric(), nullable=False),
        sa.Column("target_price", sa.Numeric(), nullable=True),
        sa.Column("status", sa.String(), server_default="OPEN", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("position_id"),
        schema="india",
    )
    for key, name, order in DEFAULT_LISTS:
        op.execute(
            sa.text("INSERT INTO india.watchlist_lists (list_id, name, sort_order) VALUES (:list_id, :name, :sort_order)")
            .bindparams(list_id=key, name=name, sort_order=order)
        )
    op.execute("""
        INSERT INTO india.watchlist_list_members (membership_id, list_id, symbol, source)
        SELECT md5('my-watchlist:' || symbol), 'my-watchlist', symbol, 'legacy-watchlist'
        FROM india.manual_watchlist_items
        ON CONFLICT (list_id, symbol) DO NOTHING
    """)


def downgrade() -> None:
    op.drop_table("position_records", schema="india")
    op.drop_table("risk_plans", schema="india")
    op.drop_table("watchlist_list_members", schema="india")
    op.drop_table("watchlist_lists", schema="india")
