"""Durable financial evidence, immutable revisions and resumable download queue."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "c9e1f3a5b791"
down_revision = "b8d0e2a4c680"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("financial_download_queue",
        sa.Column("symbol", sa.String(), primary_key=True),
        sa.Column("state", sa.String(), nullable=False, server_default="QUEUED"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt", pg.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_attempt", pg.TIMESTAMP(timezone=True)),
        sa.Column("last_success", pg.TIMESTAMP(timezone=True)),
        sa.Column("reason", sa.Text()),
        sa.Column("coverage", pg.JSONB(), nullable=False, server_default="{}"), schema="india")
    op.create_index("ix_financial_queue_due", "financial_download_queue", ["next_attempt", "state"], schema="india")
    op.create_table("financial_source_captures",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("retrieved_at", pg.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("artifact_path", sa.Text(), nullable=False),
        sa.Column("payload", pg.JSONB(), nullable=False), schema="india")
    op.create_index("ix_financial_capture_symbol", "financial_source_captures", ["symbol", "retrieved_at"], schema="india")
    op.create_table("financial_statement_versions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("basis", sa.String(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("section", sa.String(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("first_seen", pg.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("last_seen", pg.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("capture_id", sa.String(), sa.ForeignKey("india.financial_source_captures.id"), nullable=False),
        sa.Column("metrics", pg.JSONB(), nullable=False),
        sa.UniqueConstraint("symbol", "source", "basis", "currency", "section", "period_end", "content_sha256", name="uq_financial_revision"), schema="india")
    op.create_index("ix_financial_statement_history", "financial_statement_versions", ["symbol", "source", "basis", "currency", "section", "period_end", "last_seen"], schema="india")
    op.create_table("financial_report_documents",
        sa.Column("sha256", sa.String(64), primary_key=True),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("artifact_path", sa.Text(), nullable=False),
        sa.Column("retrieved_at", pg.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=False), schema="india")


def downgrade():
    op.drop_table("financial_report_documents", schema="india")
    op.drop_table("financial_statement_versions", schema="india")
    op.drop_table("financial_source_captures", schema="india")
    op.drop_table("financial_download_queue", schema="india")
