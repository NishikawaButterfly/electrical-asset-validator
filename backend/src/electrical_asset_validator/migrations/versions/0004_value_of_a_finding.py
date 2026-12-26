"""The value that a finding objects to."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    # The findings that exist keep no value. Their runs hold the register as it
    # was read, which is not in each case what the register says.
    op.add_column("validation_issues", sa.Column("value", sa.String(200), nullable=True))
