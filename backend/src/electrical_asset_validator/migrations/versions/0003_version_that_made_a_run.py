"""The version of the software that made a run."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    # The runs that exist keep no value: nothing in them tells which version
    # made them.
    op.add_column("validation_runs", sa.Column("software_version", sa.String(64), nullable=True))
