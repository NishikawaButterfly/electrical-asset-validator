"""What a comparison gives to take away: a PDF, a workbook and its place in the history."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session, sessionmaker

from electrical_asset_validator import __version__
from electrical_asset_validator.database import build_engine, build_session_factory
from electrical_asset_validator.models import ComparisonRun

from .conftest import csv_bytes, rows_located_in
from .pdf_reader import read_pdf

pytestmark = pytest.mark.anyio

ID = "5b1c0f7e-6f0e-4a53-9a55-0c2f5d3a9b21"
OWNER = "the-session-of-these-comparisons"
CUT_NOTE = (
    "Long values are truncated in this PDF for readability; "
    "the XLSX report preserves the accepted source values."
)


def comparison(
    *changes: tuple[Any, Any],
    added: Iterable[tuple[str, int]] = (),
    removed: Iterable[tuple[str, int]] = (),
    created_at: datetime = datetime(2026, 1, 1, tzinfo=UTC),
    software_version: str | None = "0.1.9",
) -> ComparisonRun:
    """Return a stored comparison, with one changed asset for each pair of values."""
    lists = [[{"asset_tag": tag, "row": row} for tag, row in rows] for rows in (added, removed)]
    return ComparisonRun(
        id=ID,
        session_token=OWNER,
        before_filename="revision-a.csv",
        after_filename="revision-b.csv",
        created_at=created_at,
        software_version=software_version,
        added_count=len(lists[0]),
        removed_count=len(lists[1]),
        changed_count=len(changes),
        unchanged_count=7,
        added=lists[0],
        removed=lists[1],
        changed=[
            {
                "asset_tag": f"MTR-{number:03d}",
                "changes": [{"field": "location", "before": before, "after": after}],
            }
            for number, (before, after) in enumerate(changes, start=1)
        ],
    )


class Reports:
    """The reports of a comparison with any content, as the API gives them."""

    def __init__(self, client: AsyncClient, sessions: sessionmaker[Session]) -> None:
        self.client = client
        self.sessions = sessions

    async def get(self, run: ComparisonRun, extension: str) -> bytes:
        with self.sessions() as session:
            session.merge(run)
            session.commit()
        response = await self.client.get(f"/api/v1/comparisons/{run.id}/report.{extension}")
        assert response.status_code == 200
        return response.content

    async def pages(self, run: ComparisonRun) -> list[list[str]]:
        return read_pdf(await self.get(run, "pdf")).pages

    async def blocks(self, run: ComparisonRun) -> list[str]:
        title, files, *rest = [block for page in await self.pages(run) for block in page]
        # No-break spaces keep the names of the files apart.
        return [title, " ".join(files.split()), *rest]

    async def values_shown(self, before: Any, after: Any) -> list[str]:
        """Return how the PDF writes both values of a change."""
        texts = await self.blocks(comparison((before, after)))
        start = texts.index("MTR-001") + 2
        return texts[start : start + 2]


@pytest.fixture
async def reports(client: AsyncClient, tmp_path: Path) -> AsyncIterator[Reports]:
    engine = build_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    client.cookies.set("eav_session", OWNER)
    yield Reports(client, build_session_factory(engine))
    engine.dispose()


async def test_the_pdf_says_what_changed_between_which_files(reports: Reports) -> None:
    run = comparison(("Plant 1", "Plant 2"), added=[("FAN-001", 4)], removed=[("PMP-009", 12)])

    assert await reports.blocks(run) == [
        "Electrical Asset Comparison Report",
        f"Before: revision-a.csv After: revision-b.csv Comparison ID: {ID}",
        *("Added", "Removed", "Changed", "Unchanged"),
        *("1", "1", "1", "7"),
        "Changed assets",
        CUT_NOTE,
        *("Asset tag", "Field", "Before", "After"),
        *("MTR-001", "location", "Plant 1", "Plant 2"),
        "Added assets",
        *("Asset tag", "Row in the after file"),
        *("FAN-001", "4"),
        "Removed assets",
        *("Asset tag", "Row in the before file"),
        *("PMP-009", "12"),
        "Run at 2026-01-01 00:00 UTC, software version 0.1.9",
        "Page 1 of 1",
    ]


async def test_the_pdf_of_two_equal_revisions_says_so(reports: Reports) -> None:
    assert (await reports.blocks(comparison()))[10:-2] == [
        "Changed assets",
        "No asset changed.",
        "Added assets",
        "No asset was added.",
        "Removed assets",
        "No asset was removed.",
    ]


async def test_every_page_of_a_long_comparison_can_be_read_on_its_own(reports: Reports) -> None:
    changes = [(f"Room {number}", f"Hall {number}") for number in range(150)]

    pages = await reports.pages(comparison(*changes, added=[("X-1", 2)]))

    assert len(pages) > 2
    for number, page in enumerate(pages, start=1):
        assert page[-1] == f"Page {number} of {len(pages)}"
        assert page[-2] == "Run at 2026-01-01 00:00 UTC, software version 0.1.9"
        if any(block.startswith("MTR-") for block in page):
            headings = ["Asset tag", "Field", "Before", "After"]
            assert page[page.index("Asset tag") :][:4] == headings
    rows = [block for page in pages for block in page if block.startswith(("Room ", "Hall "))]
    assert rows == [value for change in changes for value in change]


@pytest.mark.parametrize("rows", range(12, 22))
async def test_a_heading_stays_with_what_follows_it(reports: Reports, rows: int) -> None:
    run = comparison(*[("Plant 1", "Plant 2")] * rows, added=[("X-1", 2)], removed=[("Y-1", 3)])

    for page in await reports.pages(run):
        assert page[-3] not in {"Changed assets", "Added assets", "Removed assets", CUT_NOTE}


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (None, "Empty"),
        (0, "0"),
        (15.5, "15.5"),
        ("<b>&amp;", "<b>&amp;"),
        # Two spaces and one, or a no-break space and a common one, look the same in print.
        ("Main  panel", "Main  panel"),
        ("Main\N{NO-BREAK SPACE}panel", r"Main\xa0panel"),
        ("Main\N{ZERO WIDTH SPACE}panel", r"Main\u200bpanel"),
        ("Main\npanel", r"Main\npanel"),
    ],
)
async def test_the_pdf_shows_what_a_value_was(reports: Reports, value: Any, shown: str) -> None:
    assert await reports.values_shown(value, "Main panel") == [shown, "Main panel"]
    assert await reports.values_shown("Main panel", value) == ["Main panel", shown]


async def test_a_long_value_is_cut_where_the_difference_can_still_be_seen(
    reports: Reports,
) -> None:
    same = "A" * 600

    early = await reports.values_shown(f"1{same}", f"2{same}")
    late = await reports.values_shown(f"{same}1", f"{same}2")
    short = await reports.values_shown(f"{'A' * 499}1", f"{'A' * 499}2")
    middle = await reports.values_shown(f"{same}1{same}", f"{same}2{same}")
    longer = await reports.values_shown(same, f"{same}2")

    # The lines of a cell are joined by a space.
    for shown in (early, late, short, middle, longer):
        shown[:] = [text.replace(" ", "") for text in shown]
    assert early == [f"1{'A' * 498}…", f"2{'A' * 498}…"]
    assert late == [f"…{'A' * 50}1", f"…{'A' * 50}2"]
    assert short == [f"{'A' * 499}1", f"{'A' * 499}2"]
    assert middle == [f"…{'A' * 50}{digit}{'A' * 447}…" for digit in (1, 2)]
    assert longer == [f"…{'A' * 50}", f"…{'A' * 50}2"]


async def test_the_pdf_marks_and_notes_what_it_cannot_show(reports: Reports) -> None:
    texts = await reports.blocks(comparison(("配电室", "Main panel")))

    assert "\N{REPLACEMENT CHARACTER}" * 3 in texts
    assert texts[2].startswith("This PDF cannot show some characters of the register")


async def test_the_pdf_of_a_comparison_does_not_depend_on_when_it_is_exported(
    reports: Reports, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = []
    for moment in (datetime(2026, 1, 2, tzinfo=UTC), datetime(2027, 7, 3, tzinfo=UTC)):
        monkeypatch.setattr("time.time", moment.timestamp)
        made.append(await reports.get(comparison(("Plant 1", "Plant 2")), "pdf"))

    assert made[0] == made[1]


async def test_the_workbook_has_a_sheet_for_each_kind_of_change(reports: Reports) -> None:
    run = comparison(
        (15, 20.5), ("=1+1", None), added=[("FAN-001", 4)], removed=[("A-1", 2), ("A-2", 3)]
    )

    workbook = load_workbook(BytesIO(await reports.get(run, "xlsx")))

    assert {sheet.title: list(sheet.values) for sheet in workbook} == {
        "Summary": [
            ("Metric", "Value"),
            ("Comparison ID", ID),
            ("Before file", "revision-a.csv"),
            ("After file", "revision-b.csv"),
            ("Created at", "2026-01-01T00:00:00Z"),
            ("Added", 1),
            ("Removed", 2),
            ("Changed", 2),
            ("Unchanged", 7),
            ("Changed fields", 2),
            ("Software version", "0.1.9"),
        ],
        "Changed": [
            ("asset_tag", "field", "before", "after"),
            ("MTR-001", "location", 15, 20.5),
            ("MTR-002", "location", "=1+1", None),
        ],
        "Added": [("asset_tag", "row"), ("FAN-001", 4)],
        "Removed": [("asset_tag", "row"), ("A-1", 2), ("A-2", 3)],
    }
    cell = workbook["Changed"]["C3"]
    assert (cell.data_type, cell.quotePrefix) == ("s", True)


async def compared(client: AsyncClient, *places: tuple[str, str]) -> dict[str, Any]:
    """Compare two registers whose assets moved from one place to the other."""
    files = {}
    for name, locations in zip(("before", "after"), zip(*places, strict=True), strict=True):
        content = csv_bytes(rows_located_in(["Plant 1", *locations]))
        files[f"{name}_file"] = (f"{name}-{places[0][1]}.csv", content, "text/csv")
    response = await client.post("/api/v1/comparisons", files=files)
    assert response.status_code == 201
    payload: dict[str, Any] = response.json()
    return payload


async def test_a_comparison_can_be_downloaded_in_both_formats(client: AsyncClient) -> None:
    run = await compared(client, ("Room 1", "Room 2"))
    root = f"/api/v1/comparisons/{run['id']}"
    assert run["software_version"] == __version__
    assert run["download_urls"] == {"excel": f"{root}/report.xlsx", "pdf": f"{root}/report.pdf"}

    pdf = await client.get(run["download_urls"]["pdf"])
    workbook = await client.get(run["download_urls"]["excel"])

    for response, media_type, extension in (
        (pdf, "application/pdf", "pdf"),
        (
            workbook,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "xlsx",
        ),
    ):
        assert response.status_code == 200
        assert response.headers["content-type"] == media_type
        name = f'attachment; filename="comparison-{run["id"]}.{extension}"'
        assert response.headers["content-disposition"] == name
    change = ["AST-00001", "location", "Room 1", "Room 2"]
    texts = read_pdf(pdf.content).blocks
    assert texts[texts.index("AST-00001") :][:4] == change
    changed = load_workbook(BytesIO(workbook.content))["Changed"]
    assert list(changed.values)[1:] == [tuple(change)]


async def test_the_comparisons_of_a_session_are_listed_from_the_newest(
    client: AsyncClient,
) -> None:
    runs = [await compared(client, ("Room 1", f"Room {number}")) for number in (2, 3, 4)]
    details = {"added", "removed", "changed", "download_urls"}
    expected = [{key: run[key] for key in run.keys() - details} for run in reversed(runs)]

    listed = await client.get("/api/v1/comparisons")
    assert listed.status_code == 200
    assert listed.json() == expected
    assert expected[0]["summary"] == {"added": 0, "removed": 0, "changed": 1, "unchanged": 1}
    page = await client.get("/api/v1/comparisons", params={"limit": 1, "offset": 1})
    assert page.json() == expected[1:2]
    for wrong in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        assert (await client.get("/api/v1/comparisons", params=wrong)).status_code == 422
