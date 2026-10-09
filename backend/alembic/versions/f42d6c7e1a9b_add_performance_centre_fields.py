"""add richer portfolio fields for the Performance Centre

Revision ID: f42d6c7e1a9b
Revises: e39f4b7c1d53
"""

from alembic import op
import sqlalchemy as sa


revision = "f42d6c7e1a9b"
down_revision = "e39f4b7c1d53"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("risk_plans", "position_records"):
        op.add_column(table, sa.Column("instrument_type", sa.String(), nullable=False, server_default="EQUITY"), schema="india")
        op.add_column(table, sa.Column("expiry_date", sa.Date(), nullable=True), schema="india")
        op.add_column(table, sa.Column("strike_price", sa.Float(), nullable=True), schema="india")
        op.add_column(table, sa.Column("option_side", sa.String(), nullable=True), schema="india")
        op.add_column(table, sa.Column("lot_size", sa.Integer(), nullable=False, server_default="1"), schema="india")
        op.add_column(table, sa.Column("setup", sa.String(), nullable=True), schema="india")
        op.add_column(table, sa.Column("thesis", sa.Text(), nullable=True), schema="india")
    op.add_column("risk_plans", sa.Column("sizing_mode", sa.String(), nullable=False, server_default="MAX_LOSS"), schema="india")
    op.add_column("position_exits", sa.Column("exit_reason", sa.String(), nullable=True), schema="india")
    op.add_column("position_exits", sa.Column("is_final_exit", sa.Boolean(), nullable=False, server_default=sa.text("false")), schema="india")


def downgrade() -> None:
    op.drop_column("position_exits", "is_final_exit", schema="india")
    op.drop_column("position_exits", "exit_reason", schema="india")
    op.drop_column("risk_plans", "sizing_mode", schema="india")
    for table in ("position_records", "risk_plans"):
        for column in ("thesis", "setup", "lot_size", "option_side", "strike_price", "expiry_date", "instrument_type"):
            op.drop_column(table, column, schema="india")
