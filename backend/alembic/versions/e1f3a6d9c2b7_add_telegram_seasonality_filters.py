"""Retired Seasonality Telegram filter migration compatibility marker.

Revision ID: e1f3a6d9c2b7
Revises: c9d8e7f6a5b4

This revision remains in the migration history because existing JOVADO
databases have already recorded it.  Standalone Seasonality Telegram filters
were retired, so new databases must not create their old state column and
existing databases do not need it removed to start safely.
"""

from typing import Sequence, Union


revision: str = "e1f3a6d9c2b7"
down_revision: Union[str, Sequence[str], None] = "c9d8e7f6a5b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Keep previously-applied databases compatible without restoring the feature."""


def downgrade() -> None:
    """No schema change: the retired preference column is intentionally ignored."""
