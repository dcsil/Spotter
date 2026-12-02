"""Zones drawn on the ground: geo_polygon, soft delete, and a frame outline that is now optional.

Revision ID: 9b4d2f7a6c13
Revises: 5e0c3a9b7d21
Create Date: 2026-12-01 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "9b4d2f7a6c13"
down_revision: str | Sequence[str] | None = "5e0c3a9b7d21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
HAS_GEOMETRY = "polygon IS NOT NULL OR geo_polygon IS NOT NULL"


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("eventzone") as batch:
        batch.add_column(sa.Column("geo_polygon", JSONType, nullable=True))
        batch.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        batch.alter_column("polygon", existing_type=JSONType, nullable=True)
        batch.alter_column("pin_x", existing_type=sa.Float(), nullable=True)
        batch.alter_column("pin_y", existing_type=sa.Float(), nullable=True)
        batch.create_check_constraint(op.f("ck_eventzone_has_geometry"), HAS_GEOMETRY)


def downgrade() -> None:
    """Downgrade schema. Zones drawn only on the map have no frame outline to fall back to, so they are removed."""
    no_frame_outline = "SELECT id FROM eventzone WHERE polygon IS NULL OR pin_x IS NULL OR pin_y IS NULL"
    op.execute(f"DELETE FROM detection WHERE zone_id IN ({no_frame_outline})")
    op.execute(f"DELETE FROM incident WHERE zone_id IN ({no_frame_outline})")
    op.execute(f"DELETE FROM eventzone WHERE id IN ({no_frame_outline})")
    with op.batch_alter_table("eventzone") as batch:
        batch.drop_constraint(op.f("ck_eventzone_has_geometry"), type_="check")
        batch.alter_column("pin_y", existing_type=sa.Float(), nullable=False)
        batch.alter_column("pin_x", existing_type=sa.Float(), nullable=False)
        batch.alter_column("polygon", existing_type=JSONType, nullable=False)
        batch.drop_column("deleted_at")
        batch.drop_column("geo_polygon")
