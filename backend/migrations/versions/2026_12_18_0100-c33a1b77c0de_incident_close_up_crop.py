"""Close-up crop stored beside the alert snapshot.

Revision ID: c33a1b77c0de
Revises: 9b4d2f7a6c13
Create Date: 2026-12-18 01:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c33a1b77c0de"
down_revision: str | Sequence[str] | None = "9b4d2f7a6c13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for table in ("incident", "detection"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("crop_ref", sa.String(length=512), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    for table in ("detection", "incident"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("crop_ref")
