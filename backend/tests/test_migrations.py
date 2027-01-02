"""A start brings a database that an earlier version made up to date.

The SQLite files in databases are dumps of databases that 0.1.0 and 0.2.0
made: the tables as they created them, with one validation and one comparison
in each. The PostgreSQL file, which CI loads, was not dumped from a server: it
has the tables that the models of 0.1.0 give for PostgreSQL, and the rows of
the SQLite dump.
"""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook
from sqlalchemy import create_engine

from electrical_asset_validator import __version__
from electrical_asset_validator.config import Settings
from electrical_asset_validator.main import create_app
from tests.pdf_reader import read_pdf
from tests.tables import differences, newest_revision

pytestmark = pytest.mark.anyio

DATABASES = Path(__file__).parent / "databases"
EARLIER = ["0.1.0", "0.2.0"]
TABLES = ["validation_runs", "validation_issues", "comparison_runs", "comparison_diffs"]
# The cookie of the session that made the runs of the 0.2.0 database.
OWNER = "a-session-of-0.2.0"


def make_database(path: Path, version: str) -> None:
    script = (DATABASES / f"{version}-sqlite.sql").read_text(encoding="utf-8")
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(script)


def execute(path: Path, statement: str) -> list[Any]:
    with closing(sqlite3.connect(path)) as connection, connection:
        return connection.execute(statement).fetchall()


def dump(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as connection:
        return list(connection.iterdump())


def columns(path: Path) -> dict[str, str]:
    """Return the names of the columns of each table."""
    names = "SELECT group_concat(name, ', ') FROM pragma_table_info('{}')"
    return {table: execute(path, names.format(table))[0][0] for table in TABLES}


def stored(path: Path, columns: dict[str, str]) -> dict[str, list[Any]]:
    """Return those columns of every row of every table."""
    return {
        table: execute(path, f"SELECT {names} FROM {table}")  # noqa: S608
        for table, names in columns.items()
    }


def compared(path: Path) -> list[Any]:
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    try:
        return differences(engine)
    finally:
        engine.dispose()


@asynccontextmanager
async def started(path: Path, api_tokens: list[str] | None = None) -> AsyncIterator[AsyncClient]:
    settings = Settings(
        database_url=f"sqlite:///{path.as_posix()}",
        docs_enabled=False,
        api_tokens=api_tokens or [],
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        async with AsyncClient(
            transport=ASGITransport(app=application, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as client:
            yield client


async def test_a_new_database_has_the_tables_the_models_describe(tmp_path: Path) -> None:
    path = tmp_path / "new.db"
    async with started(path):
        pass
    assert compared(path) == []
    assert execute(path, "SELECT version_num FROM alembic_version") == [(newest_revision(),)]


@pytest.mark.parametrize("version", EARLIER)
async def test_an_earlier_database_is_brought_up_to_date(
    tmp_path: Path, clean_csv: bytes, version: str
) -> None:
    path = tmp_path / "earlier.db"
    make_database(path, version)
    earlier = columns(path)
    before = stored(path, earlier)
    assert [len(before[table]) for table in TABLES] == [1, 1, 1, 1]

    async with started(path) as client:
        assert stored(path, earlier) == before
        upload = {"file": ("assets.csv", clean_csv, "text/csv")}
        created = await client.post("/api/v1/validations", files=upload)
        assert created.status_code == 201
        history = await client.get("/api/v1/validations")
        assert history.status_code == 200
        assert [run["id"] for run in history.json()] == [created.json()["id"]]
        revisions = {"before_file": upload["file"], "after_file": upload["file"]}
        assert (await client.post("/api/v1/comparisons", files=revisions)).status_code == 201

    assert before["validation_runs"][0] in stored(path, earlier)["validation_runs"]
    assert compared(path) == []
    assert execute(path, "SELECT version_num FROM alembic_version") == [(newest_revision(),)]


async def test_a_run_of_0_2_0_stays_with_its_session(tmp_path: Path) -> None:
    path = tmp_path / "earlier.db"
    make_database(path, "0.2.0")
    async with started(path) as client:
        client.cookies.set("eav_session", OWNER)
        history = (await client.get("/api/v1/validations")).json()
        assert [run["filename"] for run in history] == ["register.csv"]
        report = await client.get(f"/api/v1/validations/{history[0]['id']}")
        assert report.json()["issues"][0]["rule"] == "UNKNOWN_PANEL_REFERENCE"


@pytest.mark.parametrize(("errors", "accepted"), [(0, True), (2, False)])
async def test_an_earlier_run_says_whether_its_register_can_be_accepted(
    tmp_path: Path, errors: int, accepted: bool
) -> None:
    """The run of the 0.2.0 database has one warning. It is read with the errors given here too."""
    path = tmp_path / "earlier.db"
    make_database(path, "0.2.0")
    execute(path, f"UPDATE validation_runs SET error_count = {errors}")  # noqa: S608
    async with started(path) as client:
        client.cookies.set("eav_session", OWNER)
        [earlier] = (await client.get("/api/v1/validations")).json()
        detail = (await client.get(f"/api/v1/validations/{earlier['id']}")).json()
        xlsx = await client.get(detail["download_urls"]["excel"])

    for answer in (earlier, detail):
        assert answer["metrics"]["error_count"] == errors
        assert answer.get("can_be_accepted") is accepted
    sheet = load_workbook(BytesIO(xlsx.content))["Summary"]
    assert ("Can be accepted", accepted) in list(sheet.values)


async def test_the_version_that_made_an_earlier_run_is_not_recorded(
    tmp_path: Path, clean_csv: bytes
) -> None:
    path = tmp_path / "earlier.db"
    make_database(path, "0.2.0")
    async with started(path) as client:
        client.cookies.set("eav_session", OWNER)
        [earlier] = (await client.get("/api/v1/validations")).json()
        detail = (await client.get(f"/api/v1/validations/{earlier['id']}")).json()
        pdf = await client.get(detail["download_urls"]["pdf"])
        xlsx = await client.get(detail["download_urls"]["excel"])
        upload = {"file": ("assets.csv", clean_csv, "text/csv")}
        await client.post("/api/v1/validations", files=upload)
        listed = (await client.get("/api/v1/validations")).json()

    assert detail["software_version"] is None
    assert [run["software_version"] for run in listed] == [__version__, None]
    assert any(
        block.endswith(" UTC, software version not recorded")
        for block in read_pdf(pdf.content).blocks
    )
    sheet = load_workbook(BytesIO(xlsx.content))["Summary"]
    summary = {metric: value for metric, value in sheet.values}
    assert summary["Software version"] == "not recorded"


async def test_the_version_that_made_an_earlier_comparison_is_not_recorded(
    tmp_path: Path, clean_csv: bytes
) -> None:
    path = tmp_path / "earlier.db"
    make_database(path, "0.2.0")
    async with started(path) as client:
        client.cookies.set("eav_session", OWNER)
        [earlier] = (await client.get("/api/v1/comparisons")).json()
        detail = (await client.get(f"/api/v1/comparisons/{earlier['id']}")).json()
        pdf = await client.get(detail["download_urls"]["pdf"])
        xlsx = await client.get(detail["download_urls"]["excel"])
        upload = ("assets.csv", clean_csv, "text/csv")
        revisions = {"before_file": upload, "after_file": upload}
        await client.post("/api/v1/comparisons", files=revisions)
        listed = (await client.get("/api/v1/comparisons")).json()

    assert detail["software_version"] is None
    assert [run["software_version"] for run in listed] == [__version__, None]
    assert any(
        block.endswith(" UTC, software version not recorded")
        for block in read_pdf(pdf.content).blocks
    )
    sheet = load_workbook(BytesIO(xlsx.content))["Summary"]
    assert ("Software version", "not recorded") in list(sheet.values)


async def test_the_panel_types_of_an_earlier_run_are_not_recorded(
    tmp_path: Path, clean_csv: bytes
) -> None:
    path = tmp_path / "earlier.db"
    make_database(path, "0.2.0")
    async with started(path) as client:
        client.cookies.set("eav_session", OWNER)
        [earlier] = (await client.get("/api/v1/validations")).json()
        detail = (await client.get(f"/api/v1/validations/{earlier['id']}")).json()
        pdf = await client.get(detail["download_urls"]["pdf"])
        xlsx = await client.get(detail["download_urls"]["excel"])
        upload = {"file": ("assets.csv", clean_csv, "text/csv")}
        made = await client.post("/api/v1/validations", files=upload)

    assert "panel_types" in detail
    assert detail["panel_types"] is None
    assert made.json()["panel_types"] == []
    assert "Panel types named: not recorded" in read_pdf(pdf.content).blocks
    sheet = load_workbook(BytesIO(xlsx.content))["Summary"]
    assert ("Panel types named", "not recorded") in list(sheet.values)


async def test_the_value_of_an_earlier_finding_is_not_recorded(tmp_path: Path) -> None:
    path = tmp_path / "earlier.db"
    make_database(path, "0.2.0")
    async with started(path) as client:
        client.cookies.set("eav_session", OWNER)
        [earlier] = (await client.get("/api/v1/validations")).json()
        detail = (await client.get(f"/api/v1/validations/{earlier['id']}")).json()
        pdf = await client.get(detail["download_urls"]["pdf"])
        xlsx = await client.get(detail["download_urls"]["excel"])

    assert [(issue["rule"], issue["value"]) for issue in detail["issues"]] == [
        ("UNKNOWN_PANEL_REFERENCE", None)
    ]
    assert "not recorded" in read_pdf(pdf.content).blocks
    sheet = load_workbook(BytesIO(xlsx.content))["Issues"]
    assert [row[-1] for row in sheet.values] == ["value", "not recorded"]


async def test_a_database_without_saved_mappings_gets_them_and_keeps_its_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "earlier.db"
    make_database(path, "0.2.0")
    async with started(path):
        pass
    # What came after revision 0004 is taken away by hand, because no revision has a way down.
    execute(path, "DROP TABLE saved_mappings")
    execute(path, "ALTER TABLE comparison_runs DROP COLUMN software_version")
    execute(path, "ALTER TABLE validation_runs DROP COLUMN panel_types")
    execute(path, "UPDATE alembic_version SET version_num = '0004'")
    earlier = columns(path)
    before = stored(path, earlier)
    assert [len(before[table]) for table in TABLES] == [1, 1, 1, 1]

    async with started(path) as client:
        client.cookies.set("eav_session", OWNER)
        assert stored(path, earlier) == before
        body = {"name": "Block C", "mapping": {"Tag": "asset_tag"}}
        assert (await client.post("/api/v1/mappings", json=body)).status_code == 201
        assert len((await client.get("/api/v1/validations")).json()) == 1
    assert stored(path, earlier) == before
    assert compared(path) == []


async def test_no_request_can_present_the_owner_of_the_runs_of_0_1_0(tmp_path: Path) -> None:
    """0.1.0 stored no owner, so its runs get one that no cookie or token stands for."""
    path = tmp_path / "earlier.db"
    make_database(path, "0.1.0")
    async with started(path):
        pass
    owners = execute(
        path,
        "SELECT session_token FROM validation_runs UNION ALL "
        "SELECT session_token FROM comparison_runs",
    )
    assert owners == [("none:made-by-0.1.0",)] * 2
    [(run,)] = execute(path, "SELECT id FROM validation_runs")

    owner = owners[0][0]
    for tokens, headers in (
        ([], {"Cookie": f"eav_session={owner}"}),
        ([], {"Cookie": f'eav_session="{owner}"'}),
        ([owner], {"Authorization": f"Bearer {owner}"}),
    ):
        async with started(path, tokens) as client:
            history = await client.get("/api/v1/validations", headers=headers)
            assert (history.status_code, history.json()) == (200, [])
            detail = await client.get(f"/api/v1/validations/{run}", headers=headers)
            assert detail.status_code == 404


@pytest.mark.parametrize("version", ["new", *EARLIER])
async def test_a_second_start_changes_nothing(tmp_path: Path, version: str) -> None:
    path = tmp_path / "database.db"
    if version in EARLIER:
        make_database(path, version)
    async with started(path):
        pass
    before = dump(path)
    assert any("alembic_version" in line for line in before)
    async with started(path):
        pass
    assert dump(path) == before


async def test_a_database_that_a_later_version_changed_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "later.db"
    async with started(path):
        pass
    execute(path, "UPDATE alembic_version SET version_num = '9999'")
    before = dump(path)
    with pytest.raises(RuntimeError, match=r"later version.*9999.*backup"):
        async with started(path):
            pass
    assert dump(path) == before


async def test_an_update_that_fails_leaves_the_database_as_it_was(tmp_path: Path) -> None:
    """The name of the last index that revision 0002 makes is taken, so the update fails there."""
    path = tmp_path / "earlier.db"
    make_database(path, "0.1.0")
    execute(path, "CREATE INDEX ix_comparison_runs_session_token ON comparison_diffs (field)")
    before = dump(path)
    with pytest.raises(Exception, match="ix_comparison_runs_session_token already exists"):
        async with started(path):
            pass
    assert dump(path) == before


def test_ci_runs_the_backup_commands_of_the_readme() -> None:
    repository = Path(__file__).resolve().parents[2]
    readme = (repository / "README.md").read_text(encoding="utf-8").splitlines()
    workflow = (repository / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    commands = [line for line in readme if "backup.sql" in line]
    assert ["pg_dump" in command for command in commands] == [True, False]
    assert set(commands) <= {line.strip() for line in workflow.splitlines()}
