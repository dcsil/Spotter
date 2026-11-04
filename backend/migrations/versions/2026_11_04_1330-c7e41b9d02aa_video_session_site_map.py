"""Site map image, boundary and alignment on video sessions."""

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c7e41b9d02aa"
down_revision = "bbb0dbe51de0"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("videosession") as batch:
        batch.add_column(sa.Column("map_image_ref", sqlmodel.sql.sqltypes.AutoString(length=512), nullable=True))
        batch.add_column(sa.Column("site_boundary", JSONType, nullable=True))
        batch.add_column(sa.Column("site_map_meta", JSONType, nullable=True))
        batch.add_column(sa.Column("map_alignment", JSONType, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("videosession") as batch:
        batch.drop_column("map_alignment")
        batch.drop_column("site_map_meta")
        batch.drop_column("site_boundary")
        batch.drop_column("map_image_ref")
