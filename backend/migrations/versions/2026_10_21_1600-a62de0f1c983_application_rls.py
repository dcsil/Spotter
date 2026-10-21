"""Enable backend-only access to application tables on PostgreSQL."""

from alembic import op

revision = "a62de0f1c983"
down_revision = "f56bdc059df9"
branch_labels = None
depends_on = None

TABLES = ("event", "drone", "videosession", "eventzone", "incident", "detection")


def upgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
