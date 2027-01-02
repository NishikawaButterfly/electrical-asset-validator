"""A HEAD request to the API gets the answer of the GET, also where the server has the page.

The addresses come from the OpenAPI document, so a route that is added later is tested too.
"""

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from electrical_asset_validator import retention
from electrical_asset_validator.config import Settings
from electrical_asset_validator.main import create_app
from electrical_asset_validator.models import ComparisonRun, ValidationRun, utc_now

pytestmark = pytest.mark.anyio

TOKEN_ALPHA = "alpha-team-shared-token"  # noqa: S105 -- fictional test credential
TOKEN_BETA = "beta-team-shared-token"  # noqa: S105 -- fictional test credential

both_installations = pytest.mark.parametrize(
    "serves_page", [False, True], ids=["api-alone", "api-and-page"]
)


class Answer(NamedTuple):
    """A status and all the headers. A client never sees a body after an answer to HEAD."""

    status: int
    headers: dict[str, str]


async def _ask(
    client: AsyncClient, method: str, address: str, headers: dict[str, str] | None = None
) -> Answer:
    response = await client.request(method, address, headers=headers)
    return Answer(response.status_code, dict(response.headers))


@dataclass
class _Site:
    application: FastAPI
    owner: AsyncClient
    other: AsyncClient

    def operations(self) -> dict[str, dict[str, Any]]:
        """Return what the OpenAPI document has for each address: its operations by method."""
        paths: dict[str, dict[str, Any]] = self.application.openapi()["paths"]
        return paths

    def get_addresses(self) -> list[str]:
        addresses = [path for path, operations in self.operations().items() if "get" in operations]
        assert "/api/v1/validations/{validation_id}/report.pdf" in addresses
        return addresses

    async def stored(self, address: str) -> str:
        """Put in the address the id of what the owner has in that collection."""
        collection, parameter, rest = address.partition("/{")
        if not parameter:
            return address
        listed = (await self.owner.get(collection)).json()
        return f"{collection}/{listed[0]['id']}{rest.partition('}')[2]}"


def _unknown(address: str) -> str:
    """Put in the address an id that nothing has."""
    collection, parameter, rest = address.partition("/{")
    if not parameter:
        return address
    return f"{collection}/unknown{rest.partition('}')[2]}"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _build_page(tmp_path: Path) -> Path:
    page = tmp_path / "dist"
    (page / "assets").mkdir(parents=True)
    (page / "index.html").write_text("<html><body>page</body></html>")
    (page / "licenses.md").write_text("licenses")
    (page / "assets" / "index.js").write_text("let page = 1;")
    return page


@asynccontextmanager
async def _site(
    tmp_path: Path, serves_page: bool, content: bytes, **overrides: Any
) -> AsyncIterator[_Site]:
    """Start one installation, where one of two clients has a run of each kind and a mapping."""
    if serves_page:
        overrides["static_dir"] = str(_build_page(tmp_path))
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'head.db').as_posix()}",
        max_upload_mb=1,
        **overrides,
    )
    application = create_app(settings)
    transport = ASGITransport(app=application)
    tokens = [_bearer(token) for token in settings.api_tokens] or [{}, {}]
    async with (
        application.router.lifespan_context(application),
        AsyncClient(transport=transport, base_url="http://testserver", headers=tokens[0]) as owner,
        AsyncClient(transport=transport, base_url="http://testserver", headers=tokens[1]) as other,
    ):
        file = ("assets.csv", content, "text/csv")
        for created in (
            await owner.post("/api/v1/validations", files={"file": file}),
            await owner.post(
                "/api/v1/comparisons", files={"before_file": file, "after_file": file}
            ),
            await owner.post(
                "/api/v1/mappings", json={"name": "Plant 1", "mapping": {"Tag": "asset_tag"}}
            ),
        ):
            assert created.status_code == 201, created.text
        yield _Site(application, owner, other)


@both_installations
async def test_head_is_the_answer_of_get_without_its_body(
    tmp_path: Path, clean_csv: bytes, serves_page: bool
) -> None:
    async with _site(tmp_path, serves_page, clean_csv) as site:
        expected, answered = {}, {}
        for address in site.get_addresses():
            stored = await site.stored(address)
            got = await _ask(site.owner, "GET", stored)
            assert got.status == 200, address
            expected[address] = got
            answered[address] = await _ask(site.owner, "HEAD", stored)
    assert answered == expected


@both_installations
async def test_no_body_follows_the_answer_to_head(
    tmp_path: Path, clean_csv: bytes, serves_page: bool
) -> None:
    """A client would drop a body, so this reads what the server sends until it closes."""
    async with _site(tmp_path, serves_page, clean_csv) as site:
        listener = socket.create_server(("127.0.0.1", 0))
        # The application has started already.
        config = uvicorn.Config(site.application, log_level="warning", lifespan="off")
        server = uvicorn.Server(config)
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        session = f"eav_session={site.owner.cookies['eav_session']}"
        answered = {}
        try:
            for address in site.get_addresses():
                reader, writer = await asyncio.open_connection(*listener.getsockname())
                request = (
                    f"HEAD {await site.stored(address)} HTTP/1.1\r\n"
                    f"Host: testserver\r\nCookie: {session}\r\nConnection: close\r\n\r\n"
                )
                writer.write(request.encode())
                async with asyncio.timeout(20):
                    head, _, body = (await reader.read()).partition(b"\r\n\r\n")
                writer.close()
                answered[address] = (head.partition(b"\r\n")[0], body)
        finally:
            server.should_exit = True
            await serving
    assert answered == dict.fromkeys(answered, (b"HTTP/1.1 200 OK", b""))


@both_installations
async def test_head_asks_for_the_token_as_get_does(
    tmp_path: Path, clean_csv: bytes, serves_page: bool
) -> None:
    tokens = [TOKEN_ALPHA, TOKEN_BETA]
    async with _site(tmp_path, serves_page, clean_csv, api_tokens=tokens) as site:
        credentials = {"none": {}, "wrong": _bearer("wrong"), "right": _bearer(TOKEN_ALPHA)}
        expected, answered = {}, {}
        async with AsyncClient(
            transport=ASGITransport(app=site.application), base_url="http://testserver"
        ) as anyone:
            for address in site.get_addresses():
                stored = await site.stored(address)
                for name, headers in credentials.items():
                    got = await _ask(anyone, "GET", stored, headers)
                    expected[address, name] = got
                    answered[address, name] = await _ask(anyone, "HEAD", stored, headers)
    assert answered == expected
    for name, status in (("none", 401), ("wrong", 401), ("right", 200)):
        answer = answered["/api/v1/validations", name]
        assert answer.status == status, name
        assert answer.headers.get("www-authenticate") == ("Bearer" if status == 401 else None)


@both_installations
@pytest.mark.parametrize("api_tokens", [[], [TOKEN_ALPHA, TOKEN_BETA]], ids=["session", "token"])
async def test_head_does_not_find_an_unknown_id_or_what_another_owner_has(
    tmp_path: Path, clean_csv: bytes, serves_page: bool, api_tokens: list[str]
) -> None:
    async with _site(tmp_path, serves_page, clean_csv, api_tokens=api_tokens) as site:
        # A first request gives the other session its cookie, so that no answer below sets one.
        await site.other.get("/api/v1/validations")
        expected, answered = {}, {}
        for address in filter(lambda address: "{" in address, site.get_addresses()):
            for name, client, asked in (
                ("unknown", site.owner, _unknown(address)),
                ("foreign", site.other, await site.stored(address)),
            ):
                got = await _ask(client, "GET", asked)
                assert got.status == 404, (address, name)
                expected[address, name] = got
                answered[address, name] = await _ask(client, "HEAD", asked)
    assert expected
    assert answered == expected


@both_installations
async def test_head_refuses_a_bad_query_as_get_does(
    tmp_path: Path, clean_csv: bytes, serves_page: bool
) -> None:
    async with _site(tmp_path, serves_page, clean_csv) as site:
        expected, answered = {}, {}
        for address in site.get_addresses():
            for parameter in site.operations()[address]["get"].get("parameters", []):
                if parameter["in"] != "query" or parameter["schema"].get("type") != "integer":
                    continue
                asked = f"{await site.stored(address)}?{parameter['name']}=many"
                got = await _ask(site.owner, "GET", asked)
                assert got.status == 422, asked
                expected[asked] = got
                answered[asked] = await _ask(site.owner, "HEAD", asked)
    assert expected
    assert answered == expected


@both_installations
@pytest.mark.parametrize("method", ["HEAD", "GET", "PUT"])
async def test_an_address_without_get_says_which_methods_it_has(
    tmp_path: Path, clean_csv: bytes, serves_page: bool, method: str
) -> None:
    async with _site(tmp_path, serves_page, clean_csv) as site:
        expected, answered = {}, {}
        for address, operations in site.operations().items():
            if "get" not in operations:
                answer = await _ask(site.owner, method, _unknown(address))
                expected[address] = (405, {name.upper() for name in operations})
                allowed = answer.headers.get("allow", "").split(", ")
                answered[address] = (answer.status, set(allowed))
    assert "/api/v1/inspections" in expected
    assert answered == expected


@both_installations
@pytest.mark.parametrize("method", ["GET", "HEAD", "POST", "DELETE"])
async def test_the_page_never_answers_for_the_api(
    tmp_path: Path, clean_csv: bytes, serves_page: bool, method: str
) -> None:
    """The page has a file at one of the addresses, and a document of its own for the others."""
    async with _site(tmp_path, serves_page, clean_csv) as site:
        if serves_page:
            page = tmp_path / "dist"
            (page / "404.html").write_text("The page does not have this.")
            (page / "api" / "v1").mkdir(parents=True)
            (page / "api" / "v1" / "file").write_text("The page has this.")
            assert (await site.owner.get("/absent")).text == "The page does not have this."
        addresses = [
            "/api",
            "/api/",
            "/api/v1",
            "/api/v1/file",
            "/api/v1/absent",
            "/api/v2/health",
        ]
        answered = {address: await _ask(site.owner, method, address) for address in addresses}
    length = str(len('{"detail":"Not Found"}'))
    headers = {"content-length": length, "content-type": "application/json", "vary": "Origin"}
    assert answered == dict.fromkeys(addresses, Answer(404, headers))


@both_installations
@pytest.mark.parametrize("method", ["GET", "HEAD", "POST", "DELETE"])
async def test_an_address_of_the_api_with_one_more_slash_is_not_found(
    tmp_path: Path, clean_csv: bytes, serves_page: bool, method: str
) -> None:
    """A redirect names the scheme that the server sees: http, behind a proxy that ends TLS.

    A client that follows it would send the register and its session again without encryption.
    """
    async with _site(tmp_path, serves_page, clean_csv, docs_enabled=True) as site:
        addresses = [f"{_unknown(address)}/" for address in site.operations()]
        answered = {address: await _ask(site.owner, method, address) for address in addresses}
        documentation = await _ask(site.owner, "GET", "/docs/")
    assert "/api/v1/validations/" in addresses
    for address, answer in {**answered, "/docs/": documentation}.items():
        assert (answer.status, answer.headers.get("location")) == (404, None), address


@both_installations
async def test_the_page_never_answers_for_an_api_with_another_prefix(
    tmp_path: Path, serves_page: bool
) -> None:
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'prefix.db').as_posix()}",
        api_prefix="/service/v2",
        static_dir=str(_build_page(tmp_path)) if serves_page else None,
    )
    application = create_app(settings)
    async with (
        application.router.lifespan_context(application),
        AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client,
    ):
        assert (await _ask(client, "HEAD", "/service/v2/health")).status == 200
        assert (await _ask(client, "POST", "/service/v1/health")).status == 404


@both_installations
@pytest.mark.parametrize("method", ["GET", "HEAD"])
async def test_head_deletes_expired_runs_as_get_does(
    tmp_path: Path,
    clean_csv: bytes,
    monkeypatch: pytest.MonkeyPatch,
    serves_page: bool,
    method: str,
) -> None:
    async with _site(tmp_path, serves_page, clean_csv, demo_retention_minutes=30) as site:

        def stored_runs() -> list[int | None]:
            with site.application.state.session_factory() as session:
                return [
                    session.scalar(select(func.count()).select_from(runs))
                    for runs in (ValidationRun, ComparisonRun)
                ]

        assert (await _ask(site.owner, method, "/api/v1/health")).status == 200
        assert stored_runs() == [1, 1]
        future = utc_now() + timedelta(minutes=31)
        monkeypatch.setattr(retention, "utc_now", lambda: future)
        await _ask(site.owner, method, "/api/v1/health")
        assert stored_runs() == [0, 0]


@pytest.mark.parametrize("method", ["GET", "HEAD", "POST"])
async def test_the_files_of_the_page_are_answered_as_plain_files(
    tmp_path: Path, clean_csv: bytes, method: str
) -> None:
    addresses = [
        *("/", "/index.html", "/licenses.md", "/assets/index.js", "/assets", "/absent.js"),
        # Neither is the API: one only begins as its addresses do, and the documentation is off.
        *("/apiary", "/docs"),
    ]
    async with _site(tmp_path, True, clean_csv, docs_enabled=False) as site:
        plain = FastAPI(docs_url=None)
        plain.mount("/", StaticFiles(directory=tmp_path / "dist", html=True))
        async with AsyncClient(
            transport=ASGITransport(app=plain), base_url="http://testserver"
        ) as files:
            for address in addresses:
                expected = await files.request(method, address)
                answered = await site.owner.request(method, address)
                assert answered.status_code == expected.status_code, address
                assert answered.content == expected.content, address
                # The list of allowed origins adds this header to every answer of the server.
                assert answered.headers.pop("vary") == "Origin", address
                assert answered.headers == expected.headers, address


@both_installations
async def test_the_documentation_answers_head_and_does_not_list_it(
    tmp_path: Path, clean_csv: bytes, serves_page: bool
) -> None:
    async with _site(tmp_path, serves_page, clean_csv, docs_enabled=True) as site:
        for address in ("/docs", "/redoc", "/openapi.json"):
            got = await _ask(site.owner, "GET", address)
            assert got.status == 200, address
            assert await _ask(site.owner, "HEAD", address) == got, address
        assert not [path for path, methods in site.operations().items() if "head" in methods]
