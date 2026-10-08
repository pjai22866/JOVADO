"""add imported trading tracker snapshots

Revision ID: b17c4d0a9e31
Revises: 7b8c9d0e1f23
Create Date: 2026-10-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b17c4d0a9e31"
down_revision: Union[str, Sequence[str], None] = "7b8c9d0e1f23"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trading_tracker_imports",
        sa.Column("import_id", sa.String(), nullable=False),
        sa.Column("source_filename", sa.String(), nullable=False),
        sa.Column("snapshot_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("imported_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("import_id"),
        schema="india",
    )


def downgrade() -> None:
    op.drop_table("trading_tracker_imports", schema="india")
