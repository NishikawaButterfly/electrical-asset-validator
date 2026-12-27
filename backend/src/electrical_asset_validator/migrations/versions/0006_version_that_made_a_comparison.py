"""The version of the software that made a comparison."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    # The comparisons that exist keep no value, like the runs in revision 0003.
    op.add_column("comparison_runs", sa.Column("software_version", sa.String(64), nullable=True))
