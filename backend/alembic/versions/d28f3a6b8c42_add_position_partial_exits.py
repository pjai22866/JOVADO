"""add recorded partial exits for protected portfolio positions"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d28f3a6b8c42"
down_revision: Union[str, Sequence[str], None] = "c19d2e5f7a31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "position_exits",
        sa.Column("exit_id", sa.String(), nullable=False),
        sa.Column("position_id", sa.String(), nullable=False),
        sa.Column("exited_on", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("exit_price", sa.Numeric(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["position_id"], ["india.position_records.position_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("exit_id"),
        schema="india",
    )
    op.create_index("ix_position_exits_position", "position_exits", ["position_id", "exited_on"], schema="india")


def downgrade() -> None:
    op.drop_index("ix_position_exits_position", table_name="position_exits", schema="india")
    op.drop_table("position_exits", schema="india")
