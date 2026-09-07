"""create schemas

Revision ID: 13ba320fe940
Revises: 
Create Date: 2026-08-08 23:36:43.780895

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '13ba320fe940'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE SCHEMA IF NOT EXISTS india")
    op.execute("CREATE SCHEMA IF NOT EXISTS usa")
    op.execute("CREATE SCHEMA IF NOT EXISTS crypto")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP SCHEMA IF EXISTS crypto CASCADE")
    op.execute("DROP SCHEMA IF EXISTS usa CASCADE")
    op.execute("DROP SCHEMA IF EXISTS india CASCADE")
