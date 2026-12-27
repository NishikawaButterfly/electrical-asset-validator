"""The panel types that a register names for itself."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    # The runs and the saved mappings that exist keep no value: a run does not
    # say which ones it was judged with, and a mapping names none.
    op.add_column("validation_runs", sa.Column("panel_types", sa.JSON(), nullable=True))
    op.add_column("saved_mappings", sa.Column("panel_types", sa.JSON(), nullable=True))
