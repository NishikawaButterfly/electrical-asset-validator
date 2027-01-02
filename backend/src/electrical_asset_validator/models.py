from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .services.finding_value import MAX_VALUE_CHARACTERS
from .services.saved_mapping import MAX_KEY_CHARACTERS, MAX_NAME_CHARACTERS


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_public_id() -> str:
    return str(uuid4())


class ValidationRun(Base):
    __tablename__ = "validation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_public_id)
    # Scope key: the eav_session cookie value, or "token:<sha256>" when
    # bearer-token auth is enabled (see auth.token_scope_key). The column
    # name predates token auth. The runs of 0.1.0, which stored no owner,
    # have the value that migrations/versions/0002_owner_of_a_run.py gives.
    session_token: Mapped[str] = mapped_column(String(128), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
    # The version that made the run, or None for a run made before it was stored.
    software_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quality_score: Mapped[float] = mapped_column(Float)
    total_rows: Mapped[int] = mapped_column(Integer)
    valid_rows: Mapped[int] = mapped_column(Integer)
    issue_count: Mapped[int] = mapped_column(Integer)
    returned_issue_count: Mapped[int] = mapped_column(Integer)
    issues_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    error_count: Mapped[int] = mapped_column(Integer)
    warning_count: Mapped[int] = mapped_column(Integer)
    info_count: Mapped[int] = mapped_column(Integer)
    # The whole register, which can take many megabytes. It is read from the
    # database only for what uses it, which is the Excel report.
    records: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, deferred=True)
    source_columns: Mapped[list[str]] = mapped_column(JSON, default=list)
    # The panel types that the register named for itself, as they were sent.
    # None for a run made before they were stored.
    panel_types: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    issues: Mapped[list[ValidationIssue]] = relationship(
        back_populates="validation",
        cascade="all, delete-orphan",
        order_by="ValidationIssue.id",
    )

    @property
    def can_be_accepted(self) -> bool:
        """Whether the register can be accepted: exactly when the validation found no error.

        The warnings and the score play no part. It comes from the stored count, so a run
        made by an earlier version has it too.
        """
        return self.error_count == 0


class ValidationIssue(Base):
    __tablename__ = "validation_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    validation_id: Mapped[str] = mapped_column(
        ForeignKey("validation_runs.id", ondelete="CASCADE"), index=True
    )
    severity: Mapped[str] = mapped_column(String(10), index=True)
    rule: Mapped[str] = mapped_column(String(64), index=True)
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    asset_tag: Mapped[str | None] = mapped_column(Text, nullable=True)
    field: Mapped[str | None] = mapped_column(Text, nullable=True)
    # What services/finding_value.py makes of the value that the rule rejected.
    # None if there is none, and for a finding made before it was stored.
    value: Mapped[str | None] = mapped_column(String(MAX_VALUE_CHARACTERS), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)

    validation: Mapped[ValidationRun] = relationship(back_populates="issues")


class ComparisonRun(Base):
    __tablename__ = "comparison_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_public_id)
    # Same scope key as ValidationRun.session_token: cookie value or
    # hashed-token key, depending on whether EAV_API_TOKENS is set.
    session_token: Mapped[str] = mapped_column(String(128), index=True)
    before_filename: Mapped[str] = mapped_column(String(255))
    after_filename: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
    # As ValidationRun.software_version.
    software_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    added_count: Mapped[int] = mapped_column(Integer)
    removed_count: Mapped[int] = mapped_column(Integer)
    changed_count: Mapped[int] = mapped_column(Integer)
    unchanged_count: Mapped[int] = mapped_column(Integer)
    # A list of comparisons shows none of these, and they can be large.
    added: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="details"
    )
    removed: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="details"
    )
    changed: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="details"
    )

    diffs: Mapped[list[ComparisonDiff]] = relationship(
        back_populates="comparison",
        cascade="all, delete-orphan",
        order_by="ComparisonDiff.id",
    )


class ComparisonDiff(Base):
    __tablename__ = "comparison_diffs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comparison_id: Mapped[str] = mapped_column(
        ForeignKey("comparison_runs.id", ondelete="CASCADE"), index=True
    )
    asset_tag: Mapped[str] = mapped_column(String(128), index=True)
    change_type: Mapped[str] = mapped_column(String(16), index=True)
    field: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    after_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)

    comparison: Mapped[ComparisonRun] = relationship(back_populates="diffs")


class SavedMapping(Base):
    """A column mapping under a name. No run refers to it."""

    __tablename__ = "saved_mappings"
    __table_args__ = (
        UniqueConstraint(
            "session_token", "name_key", name="uq_saved_mappings_session_token_name_key"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_public_id)
    # Same scope key as ValidationRun.session_token.
    session_token: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(MAX_NAME_CHARACTERS))
    # The name as saved_mapping.name_key gives it, which is what is unique.
    name_key: Mapped[str] = mapped_column(String(MAX_KEY_CHARACTERS))
    # The canonical field of each source header, with the headers as they were sent.
    columns: Mapped[dict[str, str]] = mapped_column(JSON)
    # The panel types of the registers that the mapping is for. None for a
    # mapping saved before they could be, which names none.
    panel_types: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
