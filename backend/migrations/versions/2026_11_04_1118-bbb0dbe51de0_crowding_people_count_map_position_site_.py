"""crowding, people count, map position, site maps

Revision ID: bbb0dbe51de0
Revises: a62de0f1c983
Create Date: 2026-11-04 11:18:08.157397

Downgrade refuses to run while crowding incidents exist (their track_id is NULL); delete them first if you
really mean to go back.
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "bbb0dbe51de0"
down_revision: str | Sequence[str] | None = "a62de0f1c983"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

SHAPE_CHECKS = {
    "breach_has_track": "type != 'zone_breach' OR track_id IS NOT NULL",
    "crowding_has_count": "type != 'crowding' OR (people_count IS NOT NULL AND track_id IS NULL)",
    "people_count_non_negative": "people_count IS NULL OR people_count >= 0",
    "map_point_fraction": "(map_x IS NULL AND map_y IS NULL)"
    " OR (map_x >= 0 AND map_x <= 1 AND map_y IS NOT NULL AND map_y >= 0 AND map_y <= 1)",
}


def upgrade() -> None:
    """Upgrade schema."""
    # Batch mode so SQLite (tests) can change nullability; Postgres gets plain ALTERs.
    for table in ("incident", "detection"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("people_count", sa.Integer(), nullable=True))
            batch.add_column(sa.Column("map_x", sa.Float(), nullable=True))
            batch.add_column(sa.Column("map_y", sa.Float(), nullable=True))
            batch.alter_column("track_id", existing_type=sa.INTEGER(), nullable=True)
            for name, sql in SHAPE_CHECKS.items():
                batch.create_check_constraint(op.f(f"ck_{table}_{name}"), sql)

    with op.batch_alter_table("eventzone") as batch:
        batch.add_column(sa.Column("capacity", sa.Integer(), nullable=True))
        batch.create_check_constraint(op.f("ck_eventzone_capacity_non_negative"), "capacity IS NULL OR capacity >= 0")

    with op.batch_alter_table("videosession") as batch:
        batch.add_column(sa.Column("map_image", sqlmodel.sql.sqltypes.AutoString(length=512), nullable=True))
        batch.add_column(sa.Column("map_frame_points", JSON, nullable=True))
        batch.add_column(sa.Column("map_points", JSON, nullable=True))
        batch.create_check_constraint(
            op.f("ck_videosession_map_alignment_complete"),
            "(map_frame_points IS NULL AND map_points IS NULL)"
            " OR (map_frame_points IS NOT NULL AND map_points IS NOT NULL AND map_image IS NOT NULL)",
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("videosession") as batch:
        batch.drop_constraint(op.f("ck_videosession_map_alignment_complete"), type_="check")
        batch.drop_column("map_points")
        batch.drop_column("map_frame_points")
        batch.drop_column("map_image")

    with op.batch_alter_table("eventzone") as batch:
        batch.drop_constraint(op.f("ck_eventzone_capacity_non_negative"), type_="check")
        batch.drop_column("capacity")

    for table in ("detection", "incident"):
        with op.batch_alter_table(table) as batch:
            for name in SHAPE_CHECKS:
                batch.drop_constraint(op.f(f"ck_{table}_{name}"), type_="check")
            batch.alter_column("track_id", existing_type=sa.INTEGER(), nullable=False)
            batch.drop_column("map_y")
            batch.drop_column("map_x")
            batch.drop_column("people_count")
