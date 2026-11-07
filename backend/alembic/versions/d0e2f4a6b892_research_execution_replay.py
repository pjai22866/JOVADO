"""Persist immutable research plans and non-ordering paper replay evidence."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = "d0e2f4a6b892"
down_revision = "c9e1f3a5b791"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("research_replay_plans",
        sa.Column("plan_id", sa.String(64), primary_key=True),
        sa.Column("symbol", sa.String(128), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("release", JSONB(), nullable=False),
        sa.Column("source_basis", JSONB(), nullable=False),
        sa.Column("candles", JSONB(), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), schema="india")
    op.create_index("ix_research_replay_symbol_release", "research_replay_plans", ["symbol", "released_at"], schema="india")


def downgrade():
    op.drop_index("ix_research_replay_symbol_release", table_name="research_replay_plans", schema="india")
    op.drop_table("research_replay_plans", schema="india")
