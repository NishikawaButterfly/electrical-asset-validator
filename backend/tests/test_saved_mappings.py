"""A column mapping is saved under a name and used again for a later upload."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import event

from electrical_asset_validator import retention
from electrical_asset_validator.config import Settings
from electrical_asset_validator.main import create_app
from electrical_asset_validator.models import utc_now
from tests.conftest import csv_bytes

pytestmark = pytest.mark.anyio

REPOSITORY = Path(__file__).resolve().parents[2]
RECEIVED = REPOSITORY / "sample-data" / "case-study" / "register-as-received.csv"
CORRECTED = REPOSITORY / "sample-data" / "case-study" / "register-corrected.csv"
MAPPING = {
    "Tag": "asset_tag",
    "Panel": "panel_tag",
    "Voltage (V)": "voltage_v",
    "Power (kW)": "power_kw",
}
ROUTE = "/api/v1/mappings"
LIMIT = 50


@asynccontextmanager
async def running(tmp_path: Path, **overrides: Any) -> AsyncIterator[FastAPI]:
    application = create_app(
        Settings(
            database_url=f"sqlite:///{(tmp_path / 'mappings.db').as_posix()}",
            docs_enabled=False,
            **overrides,
        )
    )
    async with application.router.lifespan_context(application):
        yield application


def browser(application: FastAPI, token: str | None = None) -> AsyncClient:
    """Return a client with cookies of its own."""
    return AsyncClient(
        transport=ASGITransport(app=application, raise_app_exceptions=False),
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {token}"} if token else {},
    )


async def save(client: AsyncClient, name: Any, mapping: Any = None, **options: Any) -> Response:
    body = {"name": name, "mapping": MAPPING if mapping is None else mapping, **options}
    # json.dumps writes a character that is no text, such as half of a pair, as an escape.
    return await client.post(
        ROUTE, content=json.dumps(body), headers={"Content-Type": "application/json"}
    )


async def names(client: AsyncClient) -> list[str]:
    listed = await client.get(ROUTE)
    assert listed.status_code == 200
    return [item["name"] for item in listed.json()]


async def validate(client: AsyncClient, path: Path, mapping: Any = None) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/validations",
        files={"file": (path.name, path.read_bytes(), "text/csv")},
        data={} if mapping is None else {"mapping": json.dumps(mapping)},
    )
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


async def test_a_saved_mapping_serves_the_next_register(client: AsyncClient) -> None:
    assert await names(client) == []
    first = await validate(client, RECEIVED, MAPPING)
    created = await save(client, "  Block C  ")
    assert created.status_code == 201
    saved = created.json()
    assert set(saved) == {"id", "name", "mapping", "panel_types", "created_at", "updated_at"}
    assert saved["name"] == "Block C"
    assert saved["created_at"] == saved["updated_at"]

    [listed] = (await client.get(ROUTE)).json()
    assert listed == saved
    # The headers come back as they were written and in their order.
    assert list(listed["mapping"].items()) == list(MAPPING.items())

    second = await validate(client, CORRECTED, listed["mapping"])
    assert (first["quality_score"], second["quality_score"]) == (72.7, 100)


async def test_a_run_does_not_depend_on_a_saved_mapping(client: AsyncClient) -> None:
    saved = (await save(client, "Block C")).json()
    run = await validate(client, RECEIVED, saved["mapping"])
    url = f"/api/v1/validations/{run['id']}"

    assert (await save(client, "Block C", {"Tag": "asset_tag"}, replace=True)).status_code == 200
    assert (await client.get(url)).json() == run
    assert (await client.delete(f"{ROUTE}/{saved['id']}")).status_code == 204
    assert (await client.get(url)).json() == run
    # The mapping of an upload is in the upload: nothing saved is used without it.
    assert (await save(client, "Block C")).status_code == 201
    assert (await validate(client, RECEIVED))["quality_score"] == 0


async def test_a_name_is_replaced_only_when_the_request_says_so(client: AsyncClient) -> None:
    saved = (await save(client, "Block C")).json()

    refused = await save(client, "Block C", {"Tag": "asset_tag"})
    assert refused.status_code == 409
    assert refused.json() == {"detail": "A mapping named 'Block C' is already saved."}
    assert (await client.get(ROUTE)).json() == [saved]

    replaced = await save(client, "BLOCK C", {"Tag": "asset_tag"}, replace=True)
    assert replaced.status_code == 200
    body = replaced.json()
    assert (body["id"], body["created_at"]) == (saved["id"], saved["created_at"])
    assert (body["name"], body["mapping"]) == ("BLOCK C", {"Tag": "asset_tag"})
    assert body["updated_at"] > saved["updated_at"]
    assert (await client.get(ROUTE)).json() == [body]

    # With no such name, the same request saves a new one.
    assert (await save(client, "Block D", replace=True)).status_code == 201


@pytest.mark.parametrize(
    ("name", "same"),
    [
        ("Block C", "block c"),
        ("Block C", "\t Block C \n"),
        ("Ñandú", "ÑANDÚ"),
        ("Straße", "STRASSE"),
        # One letter, and the same letter as a base and an accent.
        ("Caf\u00e9", "Cafe\u0301"),
    ],
)
async def test_two_spellings_of_a_name_are_one_name(
    client: AsyncClient, name: str, same: str
) -> None:
    assert (await save(client, name)).status_code == 201
    assert (await save(client, same)).status_code == 409
    assert await names(client) == [name]


async def test_the_list_is_in_the_order_of_the_names(client: AsyncClient) -> None:
    for name in ("site b", "Site C", "Área", "Site A"):
        assert (await save(client, name)).status_code == 201
    assert await names(client) == ["Site A", "site b", "Site C", "Área"]


@pytest.mark.parametrize("name", ["", "   ", "x" * 101, None, 7])
async def test_a_name_has_1_to_100_characters(client: AsyncClient, name: Any) -> None:
    refused = await save(client, name)
    assert refused.status_code == 422
    assert refused.json() == {"detail": "The name of a mapping must have 1 to 100 characters."}
    assert await names(client) == []


# The key of the last one is three characters for each letter.
@pytest.mark.parametrize("letter", ["x", "\U0001d538", "\ufb03"])
async def test_a_name_may_have_100_characters(client: AsyncClient, letter: str) -> None:
    assert (await save(client, f" {letter * 100} ")).status_code == 201
    assert await names(client) == [letter * 100]


async def test_the_table_has_room_for_the_longest_key(tmp_path: Path) -> None:
    async with running(tmp_path) as application, browser(application) as client:
        assert (await save(client, "\ufb03" * 100)).status_code == 201
    with closing(sqlite3.connect(tmp_path / "mappings.db")) as database:
        lengths = database.execute("SELECT length(name_key) FROM saved_mappings").fetchall()
        columns = database.execute("PRAGMA table_info(saved_mappings)").fetchall()
    assert lengths == [(300,)]
    # SQLite does not hold a value to this length, and PostgreSQL does.
    assert {name: kind for _, name, kind, *_ in columns}["name_key"] == "VARCHAR(300)"


@pytest.mark.parametrize("value", [r'"\ud800"', "NaN"])
async def test_a_value_that_an_answer_cannot_hold_is_refused_without_it(
    client: AsyncClient, value: str
) -> None:
    body = f'{{"name": "Block C", "mapping": {{"Tag": "asset_tag"}}, "replace": {value}}}'
    refused = await client.post(ROUTE, content=body, headers={"content-type": "application/json"})
    assert refused.status_code == 422
    assert [(error["loc"], set(error)) for error in refused.json()["detail"]] == [
        (["body", "replace"], {"loc", "msg", "type"})
    ]


@pytest.mark.parametrize("character", ["\x00", "\x07", "\n", "\x7f", "\x85", "\u2028", "\ud800"])
async def test_a_name_has_no_control_character(client: AsyncClient, character: str) -> None:
    refused = await save(client, f"Block{character}C")
    assert refused.status_code == 422
    assert refused.json() == {
        "detail": "The name of a mapping cannot contain a control character or a line break."
    }
    assert await names(client) == []


@pytest.mark.parametrize(
    "mapping",
    [
        ["Tag"],
        "Tag",
        {"Tag": 1},
        {"Tag": None},
        {" ": "asset_tag"},
        {"Tag": "asset_reference"},
        {"Voltage (V)": "voltage_v", "voltage-(v)": "power_kw"},
        {"voltage (v)": "voltage_v", "Voltage (V)": "power_kw"},
        {"Tag": "asset_tag", "Label": "asset_tag"},
    ],
)
async def test_a_mapping_is_refused_for_the_reason_an_upload_gives(
    client: AsyncClient, clean_csv: bytes, mapping: Any
) -> None:
    uploaded = await client.post(
        "/api/v1/validations",
        files={"file": ("assets.csv", clean_csv, "text/csv")},
        data={"mapping": json.dumps(mapping)},
    )
    refused = await save(client, "Block C", mapping)
    assert (uploaded.status_code, refused.status_code) == (422, 422)
    assert refused.json() == uploaded.json()
    assert await names(client) == []


async def test_a_mapping_of_no_column_is_not_saved(client: AsyncClient) -> None:
    refused = await save(client, "Nothing", {})
    assert refused.status_code == 422
    assert refused.json() == {"detail": "A saved mapping must map at least one column."}


@pytest.mark.parametrize("mapping", [{"T\ud800": "asset_tag"}, {"Tag": "\ud800"}])
async def test_a_mapping_that_is_no_text_is_refused(client: AsyncClient, mapping: Any) -> None:
    refused = await save(client, "Block C", mapping)
    assert refused.status_code == 422
    assert refused.json() == {"detail": "The column mapping must be valid Unicode text."}
    assert await names(client) == []


@pytest.mark.parametrize("chunked", [False, True])
async def test_a_body_that_is_too_large_is_refused(client: AsyncClient, chunked: bool) -> None:
    content = json.dumps({"name": "Big", "mapping": {"T" * 65_536: "asset_tag"}}).encode()

    async def pieces() -> AsyncIterator[bytes]:
        for start in range(0, len(content), 8192):
            yield content[start : start + 8192]

    refused = await client.post(
        ROUTE,
        content=pieces() if chunked else content,
        headers={"Content-Type": "application/json"},
    )
    assert refused.status_code == 413
    assert refused.json() == {"detail": "A saved mapping must be no larger than 64 KiB."}


async def test_no_other_session_sees_a_mapping(tmp_path: Path) -> None:
    async with running(tmp_path) as application:
        async with browser(application) as alice, browser(application) as bob:
            saved = (await save(alice, "Block C")).json()
            url = f"{ROUTE}/{saved['id']}"

            assert await names(bob) == []
            foreign = await bob.delete(url)
            missing = await bob.delete(f"{ROUTE}/00000000-0000-0000-0000-000000000000")
            assert (foreign.status_code, missing.status_code) == (404, 404)
            assert foreign.json() == missing.json() == {"detail": "Saved mapping not found."}

            # The name is free for him, and to replace it does not reach hers.
            his = await save(bob, "Block C", {"Label": "asset_tag"}, replace=True)
            assert his.status_code == 201
            assert (await alice.get(ROUTE)).json() == [saved]

            assert (await alice.delete(url)).status_code == 204
            assert (await alice.delete(url)).status_code == 404
            assert await names(alice) == []
            assert await names(bob) == ["Block C"]


async def test_a_token_owns_its_mappings(tmp_path: Path) -> None:
    async with running(tmp_path, api_tokens=["alpha-token", "beta-token"]) as application:
        async with (
            browser(application, "alpha-token") as alpha,
            browser(application, "alpha-token") as colleague,
            browser(application, "beta-token") as beta,
            browser(application) as nobody,
        ):
            saved = (await save(alpha, "Block C")).json()
            url = f"{ROUTE}/{saved['id']}"

            assert (await colleague.get(ROUTE)).json() == [saved]
            assert await names(beta) == []
            assert (await beta.delete(url)).status_code == 404
            for refused in (
                await nobody.get(ROUTE),
                await save(nobody, "Block D"),
                await nobody.delete(url),
            ):
                assert refused.status_code == 401
            assert await names(alpha) == ["Block C"]


async def test_the_number_of_mappings_of_an_owner_is_limited(tmp_path: Path) -> None:
    async with running(tmp_path) as application:
        async with browser(application) as alice, browser(application) as bob:
            for number in range(LIMIT):
                assert (await save(alice, f"Site {number}")).status_code == 201

            refused = await save(alice, "One more")
            assert refused.status_code == 422
            assert refused.json() == {
                "detail": f"No more than {LIMIT} mappings can be saved. Delete one first."
            }
            assert (await save(alice, "Site 7")).status_code == 409
            assert (await save(alice, "Site 7", replace=True)).status_code == 200
            assert (await save(bob, "One more")).status_code == 201

            [first, *_] = (await alice.get(ROUTE)).json()
            assert (await alice.delete(f"{ROUTE}/{first['id']}")).status_code == 204
            assert (await save(alice, "One more")).status_code == 201
            assert len(await names(alice)) == LIMIT


async def test_a_mapping_expires_after_it_was_last_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with running(tmp_path, demo_retention_minutes=30) as application:
        async with browser(application) as client:
            assert (await client.get("/api/v1/config")).json()["retention_minutes"] == 30
            assert (await save(client, "Old")).status_code == 201
            assert (await save(client, "Saved again")).status_code == 201
            with closing(sqlite3.connect(tmp_path / "mappings.db")) as database, database:
                earlier = (utc_now() - timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M:%S.%f")
                database.execute(
                    "UPDATE saved_mappings SET created_at = ?, updated_at = ?", (earlier, earlier)
                )
            assert await names(client) == ["Old", "Saved again"]
            assert (await save(client, "Saved again", replace=True)).status_code == 200

            later = utc_now() + timedelta(minutes=15)
            monkeypatch.setattr(retention, "utc_now", lambda: later)
            assert await names(client) == ["Saved again"]
            with closing(sqlite3.connect(tmp_path / "mappings.db")) as database:
                rows = database.execute("SELECT name FROM saved_mappings").fetchall()
            assert rows == [("Saved again",)]

            latest = utc_now() + timedelta(minutes=31)
            monkeypatch.setattr(retention, "utc_now", lambda: latest)
            assert await names(client) == []


async def test_a_mapping_is_kept_when_the_deployment_keeps_its_runs(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await client.get("/api/v1/config")).json()["retention_minutes"] == 0
    assert (await save(client, "Block C")).status_code == 201
    later = utc_now() + timedelta(days=365)
    monkeypatch.setattr(retention, "utc_now", lambda: later)
    assert await names(client) == ["Block C"]


@pytest.mark.parametrize("replace", [False, True])
async def test_two_requests_at_once_do_not_end_in_a_server_error(
    tmp_path: Path, replace: bool
) -> None:
    """Between the look for the name and the write, another request saves or deletes it."""
    async with running(tmp_path) as application:
        async with browser(application) as client:
            saved = (await save(client, "Block C")).json()
            path = tmp_path / "mappings.db"
            with closing(sqlite3.connect(path)) as database, database:
                [row] = database.execute("SELECT * FROM saved_mappings").fetchall()
                if not replace:
                    database.execute("DELETE FROM saved_mappings")

            def meanwhile(*_: object) -> None:
                with closing(sqlite3.connect(path)) as other, other:
                    if replace:
                        other.execute("DELETE FROM saved_mappings")
                    else:
                        marks = ", ".join("?" * len(row))
                        other.execute(
                            f"INSERT INTO saved_mappings VALUES ({marks})",  # noqa: S608
                            row,
                        )

            event.listen(application.state.session_factory, "before_flush", meanwhile)
            answer = await save(client, "Block C", replace=replace)
            event.remove(application.state.session_factory, "before_flush", meanwhile)

            assert answer.status_code == 409
            assert answer.json() == {
                "detail": "The saved mappings changed during this request. Try again."
            }
            left = (await client.get(ROUTE)).json()
            assert left == ([] if replace else [saved])


async def test_a_saved_mapping_serves_each_file_of_a_comparison(
    client: AsyncClient, clean_rows: list[dict[str, Any]]
) -> None:
    before = csv_bytes(clean_rows).replace(b"asset_tag,", b"Tag,", 1)
    after = csv_bytes(clean_rows).replace(b"asset_tag,", b"Equipment ID,", 1)
    assert (await save(client, "Before", {"Tag": "asset_tag"})).status_code == 201
    assert (await save(client, "After", {"Equipment ID": "asset_tag"})).status_code == 201
    saved = {item["name"]: item["mapping"] for item in (await client.get(ROUTE)).json()}
    compared = await client.post(
        "/api/v1/comparisons",
        files={
            "before_file": ("before.csv", before, "text/csv"),
            "after_file": ("after.csv", after, "text/csv"),
        },
        data={
            "before_mapping": json.dumps(saved["Before"]),
            "after_mapping": json.dumps(saved["After"]),
        },
    )
    assert compared.status_code == 201, compared.text
    assert compared.json()["summary"]["unchanged"] == 2
