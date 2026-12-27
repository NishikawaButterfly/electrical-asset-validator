"""What a request leaves alone, so that a large register does not hold up the others.

These tests count what is asked for and measure no time, so they give the same
answer on every machine.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import Engine, event

from electrical_asset_validator.models import ValidationIssue, ValidationRun
from electrical_asset_validator.services.reports import build_excel_report


def run(rows: int) -> ValidationRun:
    """Return a stored run of a register with that many rows, and a finding on each."""
    tags = [f"MTR-{number:03d}" for number in range(rows)]
    return ValidationRun(
        id="0a0b7205-fa0b-44be-b575-9bcb44fb51af",
        filename="register.csv",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        quality_score=0,
        total_rows=rows,
        valid_rows=0,
        issue_count=rows,
        returned_issue_count=rows,
        issues_truncated=False,
        error_count=rows,
        warning_count=0,
        info_count=0,
        records=[{"asset_tag": tag, "asset_name": "=1+1"} for tag in tags],
        issues=[
            ValidationIssue(severity="error", rule="REQUIRED_FIELD", asset_tag=tag, message="-")
            for tag in tags
        ],
    )


def test_a_row_of_the_workbook_is_added_without_a_look_at_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Worksheet.max_row goes through every cell of a sheet."""
    asked: list[str] = []
    max_row: Any = Worksheet.max_row

    def counted(sheet: Worksheet) -> int:
        asked.append(sheet.title)
        number: int = max_row.fget(sheet)
        return number

    monkeypatch.setattr(Worksheet, "max_row", property(counted))
    build_excel_report(run(rows=2))
    small = asked.copy()
    asked.clear()
    build_excel_report(run(rows=40))

    assert len(asked) == len(small)


@contextmanager
def statements() -> Iterator[list[str]]:
    """Collect the SQL that is sent to a database."""
    sent: list[str] = []

    def collect(_connection: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        sent.append(statement)

    event.listen(Engine, "before_cursor_execute", collect)
    try:
        yield sent
    finally:
        event.remove(Engine, "before_cursor_execute", collect)


@pytest.mark.anyio
async def test_only_the_workbook_reads_the_stored_register(
    client: AsyncClient, clean_csv: bytes
) -> None:
    """The history lists up to 200 runs, and each may hold a register of many megabytes."""
    upload = {"file": ("register.csv", clean_csv, "text/csv")}
    created = (await client.post("/api/v1/validations", files=upload)).json()
    reads = {}
    for path in (
        "/api/v1/validations",
        f"/api/v1/validations/{created['id']}",
        created["download_urls"]["pdf"],
        created["download_urls"]["excel"],
    ):
        with statements() as sent:
            assert (await client.get(path)).status_code == 200
        assert any("FROM validation_runs" in statement for statement in sent)
        reads[path] = any("validation_runs.records" in statement for statement in sent)

    assert reads == {path: path.endswith(".xlsx") for path in reads}


@pytest.mark.anyio
async def test_a_list_of_comparisons_does_not_read_what_changed(
    client: AsyncClient, clean_csv: bytes
) -> None:
    upload = ("register.csv", clean_csv, "text/csv")
    files = {"before_file": upload, "after_file": upload}
    created = (await client.post("/api/v1/comparisons", files=files)).json()
    details = {"added", "removed", "changed"}
    for path, read in (("", set()), (f"/{created['id']}", details)):
        with statements() as sent:
            assert (await client.get(f"/api/v1/comparisons{path}")).status_code == 200
        # One query brings all that the answer needs.
        [query] = [statement for statement in sent if "FROM comparison_runs" in statement]
        assert details & set(re.findall(r"comparison_runs\.(\w+)", query)) == read
