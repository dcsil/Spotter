"""incident and detection ground position

Where an alert is on the ground (lat/lon), worked out by the worker from the drone's pose (detection schema 1.2).

Revision ID: 5e0c3a9b7d21
Revises: 028170b1fe4e
Create Date: 2026-11-30 21:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e0c3a9b7d21"
down_revision: str | Sequence[str] | None = "028170b1fe4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GEO_POINT_RANGE = (
    "(latitude IS NULL AND longitude IS NULL)"
    " OR (latitude >= -90 AND latitude <= 90 AND longitude IS NOT NULL AND longitude >= -180 AND longitude <= 180)"
)


def upgrade() -> None:
    """Upgrade schema."""
    for table in ("incident", "detection"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("latitude", sa.Float(), nullable=True))
            batch.add_column(sa.Column("longitude", sa.Float(), nullable=True))
            batch.create_check_constraint(op.f(f"ck_{table}_geo_point_range"), GEO_POINT_RANGE)


def downgrade() -> None:
    """Downgrade schema."""
    for table in ("detection", "incident"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(op.f(f"ck_{table}_geo_point_range"), type_="check")
            batch.drop_column("longitude")
            batch.drop_column("latitude")
