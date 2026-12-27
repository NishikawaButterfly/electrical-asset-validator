"""A finding shows the value that its rule rejected, as the register has it."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook

from electrical_asset_validator.models import ValidationIssue, ValidationRun
from electrical_asset_validator.services import validation as rules
from electrical_asset_validator.services.finding_value import RULES_WITHOUT_VALUE
from electrical_asset_validator.services.ingest import CANONICAL_COLUMNS, parse_dataset
from electrical_asset_validator.services.reports import build_excel_report, build_pdf_report

from .conftest import csv_bytes, rows_located_in, xlsx_bytes
from .pdf_reader import read_pdf

ISSUE_TABLE = Path(__file__).resolve().parents[2] / "frontend/src/components/IssueTable.tsx"

PANEL = ["PNL-A", "Main Panel", "panel", "Plant 1", "", "", "400", "0", "active"]
MOTOR = ["MTR-001", "Motor", "motor", "Plant 1", "PNL-A", "C-01", "400", "15", "active"]


def register(*changes: dict[str, str], extra: str = "", missing: str = "") -> bytes:
    """Return a correct register of a panel and a motor, with one motor for each change."""
    rows = [dict(zip(CANONICAL_COLUMNS, row, strict=True)) for row in (PANEL, *[MOTOR] * 9)]
    rows = rows[: 1 + len(changes)]
    for row, change in zip(rows[1:], changes, strict=True):
        row.update(change)
    content = csv_bytes(rows).decode("utf-8")
    header, body = content.split("\r\n", 1)
    if extra:
        header = f"{header},{extra}"
        body = body.replace("\r\n", ",note\r\n")
    if missing:
        header = header.replace(missing, "other")
    return f"{header}\r\n{body}".encode()


def findings(filename: str, content: bytes) -> list[Any]:
    return rules.validate_dataset(parse_dataset(filename, content)).findings


def rooms(*locations: str) -> bytes:
    return csv_bytes(rows_located_in(list(locations)))


# For each rule, registers that break it and the values that its findings show.
CASES: list[tuple[str, bytes, list[str | None]]] = [
    ("MISSING_COLUMN", register({}, missing="power_kw"), [None]),
    ("UNEXPECTED_COLUMN", register({}, extra=" Serial-No "), ["Serial-No"]),
    ("REQUIRED_FIELD", register({"voltage_v": "  "}), [None]),
    ("ASSET_TAG_FORMAT", register({"asset_tag": "mtr 001"}), ["mtr 001"]),
    ("ASSET_TAG_FORMAT", register({"panel_tag": "pnl a"}), ["pnl a"]),
    ("ASSET_TAG_LENGTH", register({"asset_tag": "M" * 129}), ["M" * 129]),
    ("INVALID_NUMBER", register({"voltage_v": " 400 V"}), ["400 V"]),
    ("VALUE_OUT_OF_RANGE", register({"voltage_v": "-230"}), ["-230"]),
    # The register does not say -230 and 10000000 here.
    (
        "VALUE_OUT_OF_RANGE",
        register({"voltage_v": "-230.0", "power_kw": "1e7"}),
        ["-230.0", "1e7"],
    ),
    ("INVALID_STATUS", register({"status": "in service"}), ["in service"]),
    ("NAMING_NORMALIZATION", register({"status": "Active"}), ["Active"]),
    ("NAMING_NORMALIZATION", register({"asset_name": "Fan  motor"}), ["Fan  motor"]),
    ("NAMING_NORMALIZATION", register({"location": "plant  1"}), ["plant  1"]),
    ("NAMING_NORMALIZATION", register({"location": "Plant  1"}), ["Plant  1"]),
    ("POSSIBLE_TYPO", rooms("Plant Room", "Plant Room", "Plant  Roon"), ["Plant  Roon"]),
    ("MISSING_PANEL_REFERENCE", register({"panel_tag": ""}), [None]),
    ("MISSING_CIRCUIT_REFERENCE", register({"circuit_ref": ""}), [None]),
    ("UNKNOWN_PANEL_REFERENCE", register({"panel_tag": "pnl b"}), ["pnl b"]),
    ("CIRCUIT_REFERENCE_FORMAT", register({"circuit_ref": "c*1"}), ["c*1"]),
    # What ties the rows, in the form that the rule compares.
    (
        "DUPLICATE_ASSET_TAG",
        register({}, {"asset_tag": "mtr 001", "circuit_ref": "C-02"}),
        ["MTR-001", "MTR-001"],
    ),
    (
        "DUPLICATE_CIRCUIT_REFERENCE",
        register({}, {"asset_tag": "MTR-002", "circuit_ref": "c 01"}),
        ["C-01", "C-01"],
    ),
    ("INVALID_PANEL_REFERENCE", register({"panel_tag": "mtr 001"}), ["MTR-001"]),
    ("SUPPLY_LOOP", register({"panel_tag": "mtr 001"}), ["mtr 001"]),
    ("PANEL_LOCATION_MISMATCH", register({"location": "Yard", "panel_tag": "pnl a"}), ["PNL-A"]),
    # The type word of the row that another row names as its panel.
    (
        "UNNAMED_PANEL_TYPE",
        register({"asset_type": "Motor  starter"}, {"asset_tag": "FAN-1", "panel_tag": "mtr 001"}),
        ["Motor starter"],
    ),
    # A type that is too long to be named.
    (
        "UNNAMED_PANEL_TYPE",
        register({"asset_type": "M" * 65}, {"asset_tag": "FAN-1", "panel_tag": "mtr 001"}),
        [None],
    ),
    ("TYPO_CHECK_INCOMPLETE", rooms(*["R" * 140] * 2, "R" * 139 + "S"), [None]),
    ("FINDING_LIMIT_REACHED", rooms(*["  Hall   1"] * 10_001), [None]),
]


@pytest.mark.parametrize(
    ("rule", "content", "values"), CASES, ids=[f"{n}-{case[0]}" for n, case in enumerate(CASES)]
)
def test_each_rule_shows_the_value_that_it_rejected(
    rule: str, content: bytes, values: list[str | None]
) -> None:
    found = [finding for finding in findings("register.csv", content) if finding.rule == rule]

    assert [finding.value for finding in found] == values


def test_the_cases_cover_every_rule() -> None:
    source = Path(rules.__file__).read_text(encoding="utf-8")

    assert {rule for rule, _, _ in CASES} == set(re.findall(r'rule="(\w+)"', source))


def test_the_reports_and_the_page_know_the_rules_whose_findings_have_no_value() -> None:
    """They tell them from the findings of runs made before the value was stored."""
    listed = re.search(
        r"RULES_WITHOUT_VALUE = new Set\(\[(.*?)\]\)",
        ISSUE_TABLE.read_text(encoding="utf-8"),
        flags=re.DOTALL,
    )

    without_value = {rule for rule, _, values in CASES if None in values}
    assert without_value == RULES_WITHOUT_VALUE
    assert listed is not None
    assert set(re.findall(r'"(\w+)"', listed[1])) == without_value


def test_a_number_of_a_workbook_is_shown_as_the_workbook_stores_it() -> None:
    content = xlsx_bytes([[*MOTOR[:6], -230, 2e6, "active"], [*MOTOR[:6], -0.5, True, "active"]])

    found = findings("register.xlsx", content)

    ratings = [finding for finding in found if finding.field in {"voltage_v", "power_kw"}]
    assert [finding.value for finding in ratings] == ["-230", "2000000", "-0.5", "TRUE"]


async def upload(client: AsyncClient, content: bytes) -> dict[str, Any]:
    """Return the run as it is read back, which has what the upload answered."""
    files = {"file": ("register.csv", content, "text/csv")}
    created = await client.post("/api/v1/validations", files=files)
    assert created.status_code == 201
    detail: dict[str, Any] = (
        await client.get(f"/api/v1/validations/{created.json()['id']}")
    ).json()
    assert detail == created.json()
    return detail


async def reports(client: AsyncClient, run: dict[str, Any]) -> tuple[Any, list[str]]:
    """Return the Issues sheet and the texts of the PDF."""
    excel = await client.get(run["download_urls"]["excel"])
    pdf = await client.get(run["download_urls"]["pdf"])
    assert (excel.status_code, pdf.status_code) == (200, 200)
    return load_workbook(BytesIO(excel.content))["Issues"], read_pdf(pdf.content).blocks


@pytest.mark.anyio
@pytest.mark.parametrize(
    "content",
    [register({"asset_tag": "M" * 490}), register({}, extra="m" * 400)],
    ids=["asset tag", "heading"],
)
async def test_the_value_leaves_room_for_a_long_word_in_the_other_columns(
    client: AsyncClient, content: bytes
) -> None:
    """A row that is higher than the page stops the PDF."""
    await reports(client, await upload(client, content))


def value_cells(sheet: Any) -> list[Any]:
    """Return the cells under the heading, which comes after the columns there were."""
    assert [cell.value for cell in sheet[1]][-2:] == ["suggestion", "value"]
    return [row[-1] for row in sheet.iter_rows(min_row=2)]


@pytest.mark.anyio
async def test_the_api_and_both_reports_show_the_value(client: AsyncClient) -> None:
    run = await upload(client, register({"voltage_v": "-230", "circuit_ref": ""}))

    assert [(issue["rule"], issue["value"]) for issue in run["issues"]] == [
        ("VALUE_OUT_OF_RANGE", "-230"),
        ("MISSING_CIRCUIT_REFERENCE", None),
    ]
    sheet, pdf = await reports(client, run)
    assert [cell.value for cell in value_cells(sheet)] == ["-230", "no value"]
    # The heading and the cells, each between its neighbours.
    assert pdf[pdf.index("Value") - 1 : pdf.index("Value") + 2] == ["Field", "Value", "Message"]
    assert pdf[pdf.index("-230") - 1] == "voltage_v"
    assert pdf[pdf.index("no value") - 1] == "circuit_ref"


@pytest.mark.anyio
async def test_both_reports_show_each_unnamed_type_or_that_it_has_no_value(
    client: AsyncClient,
) -> None:
    content = register(
        {"asset_type": "Board, main"},
        {"asset_tag": "MTR-002", "asset_type": "M" * 65, "circuit_ref": "C-02"},
        {"asset_tag": "FAN-1", "panel_tag": "MTR-001", "circuit_ref": "C-03"},
        {"asset_tag": "FAN-2", "panel_tag": "MTR-002", "circuit_ref": "C-04"},
    )

    run = await upload(client, content)

    unnamed = [issue for issue in run["issues"] if issue["rule"] == "UNNAMED_PANEL_TYPE"]
    assert [issue["value"] for issue in unnamed] == ["Board, main", None]
    sheet, pdf = await reports(client, run)
    assert [cell.value for cell in value_cells(sheet)][-2:] == ["Board, main", "no value"]
    assert pdf[pdf.index("Board, main") - 1] == "asset_type"
    assert pdf[pdf.index("no value") - 1] == "asset_type"


@pytest.mark.anyio
@pytest.mark.parametrize("text", ["=1+1", "+1-1", "-1+1", "@SUM(A1)"])
async def test_a_value_that_begins_like_a_formula_stays_text(
    client: AsyncClient, text: str
) -> None:
    sheet, pdf = await reports(client, await upload(client, register({"voltage_v": text})))

    [cell] = value_cells(sheet)
    assert (cell.value, cell.data_type, cell.quotePrefix) == (text, "s", True)
    assert text in pdf


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("text", "stored"),
    [
        ("4\x0700", r"4\x0700"),
        ("4\x0000", r"4\x0000"),
        ("4\x0b0\x0c0\x1f0", r"4\x0b0\x0c0\x1f0"),
        ("4\t0\n0", r"4\t0\n0"),
        ("4\x7f0\x850", r"4\x7f0\x850"),
        # Characters that take space or none, and cannot be seen.
        ("4\u200b00\u00a0V", r"4\u200b00\xa0V"),
        (r"4\x0700", r"4\x0700"),
        ("400 Вольт é 配", "400 Вольт é 配"),
    ],
)
async def test_a_character_that_cannot_be_seen_is_written_as_an_escape(
    client: AsyncClient, text: str, stored: str
) -> None:
    run = await upload(client, register({"voltage_v": text}))

    assert [issue["value"] for issue in run["issues"]] == [stored]
    sheet, pdf = await reports(client, run)
    assert [cell.value for cell in value_cells(sheet)] == [stored]
    assert stored.replace("配", "\ufffd") in pdf


@pytest.mark.anyio
async def test_a_control_character_anywhere_in_the_register_does_not_stop_the_workbook(
    client: AsyncClient,
) -> None:
    run = await upload(client, register({"asset_tag": "MTR\x07-1", "asset_name": "Fan\x01 A\tB"}))

    excel = await client.get(run["download_urls"]["excel"])
    assert excel.status_code == 200
    workbook = load_workbook(BytesIO(excel.content))
    assert workbook["Issues"]["D2"].value == r"MTR\x07-1"
    assert [cell.value for cell in workbook["Data"][3]][:2] == [r"MTR\x07-1", "Fan\\x01 A\tB"]


@pytest.mark.anyio
@pytest.mark.parametrize(("character", "escape"), [("\ufffe", r"\ufffe"), ("\uffff", r"\uffff")])
async def test_the_workbook_opens_with_a_character_that_xml_does_not_allow(
    client: AsyncClient, character: str, escape: str
) -> None:
    run = await upload(client, register({"asset_tag": f"MTR{character}1"}))

    excel = await client.get(run["download_urls"]["excel"])
    workbook = load_workbook(BytesIO(excel.content))
    assert workbook["Issues"]["D2"].value == f"MTR{escape}1"
    assert workbook["Data"]["A3"].value == f"MTR{escape}1"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("text", "stored"),
    [
        ("4" * 199 + "V", "4" * 199 + "V"),
        ("4" * 200 + "V", "4" * 199 + "…"),
        ("V" * 32_767, "V" * 199 + "…"),
        # An escape is kept whole or left out.
        ("V" * 196 + "\x07", "V" * 196 + r"\x07"),
        ("V" * 197 + "\x07", "V" * 197 + "…"),
        ("V" * 196 + "\x07V", "V" * 196 + "…"),
        ("V" * 195 + "\x07V", "V" * 195 + r"\x07V"),
        ("\x07" * 60, r"\x07" * 49 + "…"),
    ],
)
async def test_a_long_value_is_cut_to_200_characters(
    client: AsyncClient, text: str, stored: str
) -> None:
    run = await upload(client, register({"voltage_v": text}))

    assert [issue["value"] for issue in run["issues"]] == [stored]
    assert len(stored) <= 200


def stored_run(rule: str, *values: str | None) -> ValidationRun:
    return ValidationRun(
        id="0a0b7205-fa0b-44be-b575-9bcb44fb51af",
        filename="register.csv",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        quality_score=0,
        total_rows=1,
        valid_rows=0,
        issue_count=len(values),
        returned_issue_count=len(values),
        issues_truncated=False,
        error_count=len(values),
        warning_count=0,
        info_count=0,
        records=[],
        issues=[
            ValidationIssue(
                severity="error",
                rule=rule,
                row_number=2,
                asset_tag="PNL-A",
                field="voltage_v",
                message="A message.",
                value=value,
            )
            for value in values
        ],
    )


@pytest.mark.parametrize(
    ("rule", "text"), [("REQUIRED_FIELD", "no value"), ("INVALID_NUMBER", "not recorded")]
)
def test_the_reports_tell_a_missing_value_from_a_cell_with_the_same_words(
    rule: str, text: str
) -> None:
    missing, present = stored_run(rule, None), stored_run(rule, text)

    [marked], [plain] = (
        value_cells(load_workbook(BytesIO(build_excel_report(run)))["Issues"])
        for run in (missing, present)
    )
    assert (marked.value, plain.value) == (text, text)
    assert (marked.font.italic, plain.font.italic) == (True, False)
    pdfs = [build_pdf_report(run) for run in (missing, present)]
    assert all(text in read_pdf(pdf).blocks for pdf in pdfs)
    assert pdfs[0] != pdfs[1]


def test_the_pdf_keeps_repeated_spaces_and_the_other_columns() -> None:
    """A finding about repeated spaces would otherwise show a value with nothing wrong."""
    run = stored_run("INVALID_NUMBER", "V" * 200, "Plant   Room  A")

    report = read_pdf(build_pdf_report(run))

    assert len(report.pages) == 1
    assert "Plant   Room  A" in report.blocks
    # The long value is whole and on several lines of its own column.
    [long_value] = [block for block in report.blocks if "VVV" in block]
    assert long_value.replace(" ", "") == "V" * 200
    assert long_value.count(" ") >= 2
    assert report.blocks.count("INVALID_NUMBER") == 2
    assert report.blocks.count("voltage_v") == 2
    assert report.blocks.count("A message.") == 2
