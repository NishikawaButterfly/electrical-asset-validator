"""The tables of 0.1.0."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "validation_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quality_score", sa.Float(), nullable=False),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("valid_rows", sa.Integer(), nullable=False),
        sa.Column("issue_count", sa.Integer(), nullable=False),
        sa.Column("returned_issue_count", sa.Integer(), nullable=False),
        sa.Column("issues_truncated", sa.Boolean(), nullable=False),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.Column("warning_count", sa.Integer(), nullable=False),
        sa.Column("info_count", sa.Integer(), nullable=False),
        sa.Column("records", sa.JSON(), nullable=False),
        sa.Column("source_columns", sa.JSON(), nullable=False),
    )
    op.create_index("ix_validation_runs_created_at", "validation_runs", ["created_at"])

    op.create_table(
        "validation_issues",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "validation_id",
            sa.String(36),
            sa.ForeignKey("validation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("rule", sa.String(64), nullable=False),
        sa.Column("row_number", sa.Integer()),
        sa.Column("asset_tag", sa.Text()),
        sa.Column("field", sa.Text()),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("suggestion", sa.Text()),
    )
    for column in ("validation_id", "severity", "rule"):
        op.create_index(f"ix_validation_issues_{column}", "validation_issues", [column])

    op.create_table(
        "comparison_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("before_filename", sa.String(255), nullable=False),
        sa.Column("after_filename", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("added_count", sa.Integer(), nullable=False),
        sa.Column("removed_count", sa.Integer(), nullable=False),
        sa.Column("changed_count", sa.Integer(), nullable=False),
        sa.Column("unchanged_count", sa.Integer(), nullable=False),
        sa.Column("added", sa.JSON(), nullable=False),
        sa.Column("removed", sa.JSON(), nullable=False),
        sa.Column("changed", sa.JSON(), nullable=False),
    )
    op.create_index("ix_comparison_runs_created_at", "comparison_runs", ["created_at"])

    op.create_table(
        "comparison_diffs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "comparison_id",
            sa.String(36),
            sa.ForeignKey("comparison_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("asset_tag", sa.String(128), nullable=False),
        sa.Column("change_type", sa.String(16), nullable=False),
        sa.Column("field", sa.String(64)),
        sa.Column("before_value", sa.JSON()),
        sa.Column("after_value", sa.JSON()),
    )
    for column in ("comparison_id", "asset_tag", "change_type"):
        op.create_index(f"ix_comparison_diffs_{column}", "comparison_diffs", [column])
