"""The owner of a run, which 0.2.0 added."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"

# The runs of 0.1.0 have no owner. No request can present this value: a
# session cookie with a colon is refused (session.py), and the key of a token
# begins with "token:" (auth.py).
MADE_BY_0_1_0 = "none:made-by-0.1.0"


def upgrade() -> None:
    for table in ("validation_runs", "comparison_runs"):
        # The default fills in the rows that exist, and is then taken away.
        # SQLite cannot take it away in place, so there batch mode copies the
        # table into a new one.
        owner = sa.Column(
            "session_token", sa.String(128), nullable=False, server_default=MADE_BY_0_1_0
        )
        op.add_column(table, owner)
        with op.batch_alter_table(table) as batch:
            batch.alter_column("session_token", server_default=None)
        op.create_index(f"ix_{table}_session_token", table, ["session_token"])
