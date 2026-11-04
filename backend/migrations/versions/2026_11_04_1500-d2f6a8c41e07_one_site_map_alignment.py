"""Keep one copy of the site map alignment: videosession.map_alignment.

#35 (bbb0dbe51de0) stored the landmarks in map_frame_points / map_points; the site map upload (c7e41b9d02aa)
stores them in map_alignment with the uploaded image. Copy the #35 values over where there is no upload
alignment yet, then drop the duplicate columns. map_image stays as the static fallback until a map is uploaded.

Revision ID: d2f6a8c41e07
Revises: c7e41b9d02aa
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d2f6a8c41e07"
down_revision = "c7e41b9d02aa"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
ALIGNMENT_CHECK = (
    "(map_frame_points IS NULL AND map_points IS NULL)"
    " OR (map_frame_points IS NOT NULL AND map_points IS NOT NULL AND map_image IS NOT NULL)"
)

videosession = sa.table(
    "videosession",
    sa.column("id", sa.String),
    sa.column("map_image", sa.String),
    sa.column("map_image_ref", sa.String),
    sa.column("map_alignment", JSON),
    sa.column("map_frame_points", JSON),
    sa.column("map_points", JSON),
)


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.select(videosession.c.id, videosession.c.map_frame_points, videosession.c.map_points).where(
            videosession.c.map_alignment.is_(None),
            videosession.c.map_image_ref.is_(None),
            videosession.c.map_frame_points.is_not(None),
            videosession.c.map_points.is_not(None),
        )
    ).all()
    for id_, frame_points, map_points in rows:
        conn.execute(
            videosession.update()
            .where(videosession.c.id == id_)
            .values(map_alignment={"frame_points": frame_points, "map_points": map_points})
        )

    with op.batch_alter_table("videosession") as batch:
        batch.drop_constraint(op.f("ck_videosession_map_alignment_complete"), type_="check")
        batch.drop_column("map_points")
        batch.drop_column("map_frame_points")


def downgrade() -> None:
    with op.batch_alter_table("videosession") as batch:
        batch.add_column(sa.Column("map_frame_points", JSON, nullable=True))
        batch.add_column(sa.Column("map_points", JSON, nullable=True))

    # Only alignments that belong to the static image fit the old columns' rule.
    conn = op.get_bind()
    rows = conn.execute(
        sa.select(videosession.c.id, videosession.c.map_alignment).where(
            videosession.c.map_alignment.is_not(None),
            videosession.c.map_image_ref.is_(None),
            videosession.c.map_image.is_not(None),
        )
    ).all()
    for id_, alignment in rows:
        conn.execute(
            videosession.update()
            .where(videosession.c.id == id_)
            .values(map_frame_points=alignment["frame_points"], map_points=alignment["map_points"])
        )

    with op.batch_alter_table("videosession") as batch:
        batch.create_check_constraint(op.f("ck_videosession_map_alignment_complete"), ALIGNMENT_CHECK)
