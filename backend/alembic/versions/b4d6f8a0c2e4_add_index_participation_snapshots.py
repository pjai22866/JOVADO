"""add one canonical index constituent-participation snapshot

Revision ID: b4d6f8a0c2e4
Revises: a2b8c4d6e7f9
"""

from alembic import op
import sqlalchemy as sa


revision = "b4d6f8a0c2e4"
down_revision = "a2b8c4d6e7f9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "index_participation_snapshots",
        sa.Column("index_name", sa.String(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("source_price_date", sa.Date(), nullable=True),
        sa.Column("constituent_count", sa.Integer(), nullable=False),
        sa.Column("price_coverage_count", sa.Integer(), nullable=False),
        sa.Column("delivery_coverage_count", sa.Integer(), nullable=False),
        sa.Column("delivery_rising_count", sa.Integer(), nullable=False),
        sa.Column("obv_coverage_count", sa.Integer(), nullable=False),
        sa.Column("obv_rising_count", sa.Integer(), nullable=False),
        sa.Column("volume_coverage_count", sa.Integer(), nullable=False),
        sa.Column("volume_expansion_count", sa.Integer(), nullable=False),
        sa.Column("seasonality_coverage_count", sa.Integer(), nullable=False),
        sa.Column("seasonality_positive_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("index_name", "date"),
        schema="india",
    )


def downgrade() -> None:
    op.drop_table("index_participation_snapshots", schema="india")
