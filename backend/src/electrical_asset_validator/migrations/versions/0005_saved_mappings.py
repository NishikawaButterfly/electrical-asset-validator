"""The column mappings that an owner saved under a name."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table(
        "saved_mappings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_token", sa.String(128), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_key", sa.String(300), nullable=False),
        sa.Column("columns", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "session_token", "name_key", name="uq_saved_mappings_session_token_name_key"
        ),
    )
    op.create_index("ix_saved_mappings_updated_at", "saved_mappings", ["updated_at"])
