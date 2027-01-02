"""Which findings a result lists when it has more than it may return.

A result holds at most MAX_FINDINGS details, the last of them the notice
FINDING_LIMIT_REACHED. The large registers here have one board with an error
among thousands of boards with a warning each.

A test here reduces a result to a few values before it asserts anything, so
that the report of a failure does not print ten thousand findings.
"""

from __future__ import annotations

import weakref
from collections import Counter
from collections.abc import Sequence
from io import BytesIO
from itertools import groupby, islice
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook

from electrical_asset_validator.services import reports
from electrical_asset_validator.services import validation as validation_service
from electrical_asset_validator.services.ingest import parse_dataset
from electrical_asset_validator.services.validation import (
    MAX_FINDINGS,
    Finding,
    FindingCollector,
    Severity,
    ValidationOutcome,
    validate_dataset,
)

from .pdf_reader import read_pdf

HEADER = "asset_tag,asset_name,asset_type,location,panel_tag,circuit_ref,voltage_v,power_kw,status"
LIMIT_RULE = "FINDING_LIMIT_REACHED"
ADVICE = "Correct the listed findings and run validation again."
# A board with an error, as the row of a register, and the finding that it gives.
ERRORS = {
    "SUPPLY_LOOP": (
        "DB-00001,Board,panel,Room A,DB-00001,C-1,400,0,active",
        "The asset names itself as its panel.",
    ),
    "VALUE_OUT_OF_RANGE": (
        "DB-00001,Board,panel,Room A,,C-1,-5,0,active",
        "'voltage_v' must be greater than 0 and no greater than 1,000,000.",
    ),
}


def boards(count: int, row: str = "400,0,ACTIVE") -> list[str]:
    """Return that many boards whose status is in capitals, which is a warning on each."""
    return [
        f"DB-{number:05d},Board,panel,Room A,,C-{number},{row}" for number in range(2, count + 2)
    ]


def judged(rows: list[str], header: str = HEADER) -> ValidationOutcome:
    content = "\n".join([header, *rows]).encode("utf-8")
    return validate_dataset(parse_dataset("register.csv", content))


def parted(findings: Sequence[Finding]) -> tuple[list[Finding], str | None]:
    """Return the details before the notice of the limit, and the message of that notice."""
    if findings and findings[-1].rule == LIMIT_RULE:
        return list(findings[:-1]), findings[-1].message
    return list(findings), None


def order_of(details: Sequence[Finding]) -> list[tuple[str, int]]:
    """Return the first severities of a list, each with the number of details in a row."""
    groups = groupby(finding.severity for finding in details)
    return [(severity, len(list(group))) for severity, group in islice(groups, 4)]


def summary(outcome: ValidationOutcome) -> dict[str, object]:
    return {
        "errors": outcome.error_count,
        "warnings": outcome.warning_count,
        "information": outcome.info_count,
        "rows": outcome.total_rows,
        "valid rows": outcome.valid_rows,
        "score": outcome.quality_score,
        "cut": outcome.issues_truncated,
        "returned": outcome.returned_issue_count,
        "listed": len(outcome.findings),
    }


def notice_of(found: str, shown: str, limit: int = MAX_FINDINGS) -> str:
    return (
        f"The validation found {found}. A result holds at most {limit:,} details, so this "
        f"one lists {shown}, errors first, and this notice. {ADVICE}"
    )


def one(severity: Severity, number: int = 0) -> Finding:
    return Finding(severity, "A_RULE", number, None, None, "A detail.")


def collected(limit: int, monkeypatch: pytest.MonkeyPatch) -> FindingCollector:
    monkeypatch.setattr(validation_service, "MAX_FINDINGS", limit)
    return FindingCollector()


@pytest.mark.parametrize("rule", list(ERRORS))
@pytest.mark.parametrize("error_is_first", [True, False])
@pytest.mark.parametrize("warnings", [9_998, 9_999, 10_000])
def test_the_only_error_is_listed_among_thousands_of_warnings(
    rule: str, error_is_first: bool, warnings: int
) -> None:
    row, message = ERRORS[rule]
    rows = [row, *boards(warnings)] if error_is_first else [*boards(warnings), row]

    outcome = judged(rows)

    details, notice = parted(outcome.findings)
    errors = [
        (finding.rule, finding.row, finding.asset_tag, finding.message)
        for finding in details
        if finding.severity == "error"
    ]
    rules = {finding.rule for finding in details}
    order = order_of(details)
    counted = summary(outcome)
    is_cut = warnings + 1 >= MAX_FINDINGS
    assert errors == [(rule, 2 if error_is_first else warnings + 2, "DB-00001", message)]
    assert rules == {rule, "NAMING_NORMALIZATION"}
    # The counts and the score are those of every finding, listed or not.
    assert counted == {
        "errors": 1,
        "warnings": warnings,
        "information": 0,
        "rows": warnings + 1,
        "valid rows": warnings,
        "score": 70.0,
        "cut": is_cut,
        "returned": MAX_FINDINGS if is_cut else MAX_FINDINGS - 1,
        "listed": MAX_FINDINGS if is_cut else MAX_FINDINGS - 1,
    }
    if is_cut:
        assert order == [("error", 1), ("warning", MAX_FINDINGS - 2)]
        assert notice == notice_of(
            f"1 error, {warnings:,} warnings and 0 information findings",
            "1 error, 9,998 warnings and 0 information findings",
        )
    else:
        # A result that fits is in the order of the rules: a rule that reads one
        # row runs before the rule that follows the supply of every board.
        with_the_rows = rule == "VALUE_OUT_OF_RANGE" and error_is_first
        warned = ("warning", warnings)
        assert order == ([("error", 1), warned] if with_the_rows else [warned, ("error", 1)])
        assert notice is None


def test_errors_beyond_the_limit_leave_no_room_for_a_warning() -> None:
    outcome = judged(boards(MAX_FINDINGS, row="-5,0,ACTIVE"))

    details, notice = parted(outcome.findings)
    found = (outcome.error_count, outcome.warning_count)
    severities = Counter(finding.severity for finding in details)
    first_rows = [finding.row for finding in details[:3]]
    last = outcome.findings[-1]
    about_the_limit = (last.rule, last.severity, last.row)
    assert found == (MAX_FINDINGS, MAX_FINDINGS)
    assert severities == {"error": MAX_FINDINGS - 1}
    # The errors that are listed are the first ones, in the order of the rows.
    assert first_rows == [2, 3, 4]
    assert about_the_limit == (LIMIT_RULE, "warning", None)
    assert notice == notice_of(
        "10,000 errors, 10,000 warnings and 0 information findings",
        "9,999 errors, 0 warnings and 0 information findings",
    )


def test_a_warning_is_kept_before_a_detail_of_information() -> None:
    """A column that the program does not know is information, found before any row is read."""
    outcome = judged(
        [f"{row},spare" for row in boards(MAX_FINDINGS - 1)], header=f"{HEADER},notes"
    )

    details, notice = parted(outcome.findings)
    found = (outcome.warning_count, outcome.info_count)
    severities = Counter(finding.severity for finding in details)
    assert found == (MAX_FINDINGS - 1, 1)
    assert severities == {"warning": MAX_FINDINGS - 1}
    assert notice == notice_of(
        "0 errors, 9,999 warnings and 1 information finding",
        "0 errors, 9,999 warnings and 0 information findings",
    )


def test_a_cut_list_is_in_the_order_of_severity(monkeypatch: pytest.MonkeyPatch) -> None:
    findings = collected(6, monkeypatch)
    arrived: list[Severity] = ["info", "warning", "info", "error", "warning", "error", "info"]
    for number, severity in enumerate(arrived):
        findings.append(one(severity, number))

    findings.finalize()

    assert [(finding.severity, finding.row) for finding in findings[:-1]] == [
        ("error", 3),
        ("error", 5),
        ("warning", 1),
        ("warning", 4),
        ("info", 0),
    ]
    assert findings[-1].message == notice_of(
        "2 errors, 2 warnings and 3 information findings",
        "2 errors, 2 warnings and 1 information finding",
        limit=6,
    )


def test_the_notice_counts_one_of_each_in_the_singular(monkeypatch: pytest.MonkeyPatch) -> None:
    findings = collected(3, monkeypatch)
    for severity in ("info", "warning", "error"):
        findings.append(one(severity))

    findings.finalize()

    assert [finding.severity for finding in findings[:-1]] == ["error", "warning"]
    assert findings[-1].message == notice_of(
        "1 error, 1 warning and 1 information finding",
        "1 error, 1 warning and 0 information findings",
        limit=3,
    )


def test_the_notice_stays_short_for_the_largest_register(monkeypatch: pytest.MonkeyPatch) -> None:
    findings = collected(3, monkeypatch)
    for severity in ("error", "warning", "info"):
        findings.append(one(severity))
    # More findings than the largest register that is accepted can have.
    findings.total_count = 9_000_000
    findings.error_count = findings.warning_count = findings.info_count = 3_000_000

    findings.finalize()

    message = findings[-1].message
    assert message.startswith("The validation found 3,000,000 errors, 3,000,000 warnings and")
    assert message.endswith(ADVICE)
    assert len(message) <= 300


@pytest.mark.parametrize("details", [0, 1, 5, 6])
def test_a_result_that_is_not_cut_keeps_the_order_of_the_rules(
    monkeypatch: pytest.MonkeyPatch, details: int
) -> None:
    findings = collected(7, monkeypatch)
    severities: list[Severity] = ["info", "warning", "error", "warning", "info", "error"]
    arrived = [one(severity, number) for number, severity in enumerate(severities[:details])]
    for finding in arrived:
        if finding.row == 4:
            findings.append_notice(finding)
        else:
            findings.append(finding)

    findings.finalize()

    assert list(findings) == arrived
    assert findings.truncated is False


def test_a_register_with_few_findings_lists_them_as_the_rules_find_them() -> None:
    rows = [
        "DB-00001,Board,panel,Room A,DB-00001,C-1,400,0,active,spare",
        "DB-00002,Board,panel,Room A,,C-2,400,0,ACTIVE,spare",
        "DB-00003,Board,panel,Room A,,C-3,-5,0,active,spare",
        "DB-00004,Board,panel,Room  A,,C-4,400,0,active,spare",
    ]

    outcome = judged(rows, header=f"{HEADER},notes")

    assert [(finding.severity, finding.rule, finding.row) for finding in outcome.findings] == [
        ("info", "UNEXPECTED_COLUMN", None),
        ("warning", "NAMING_NORMALIZATION", 3),
        ("error", "VALUE_OUT_OF_RANGE", 4),
        ("error", "SUPPLY_LOOP", 2),
        ("warning", "NAMING_NORMALIZATION", 5),
    ]
    assert outcome.issues_truncated is False


@pytest.mark.parametrize("place", [0, 4, 8])
def test_a_finding_about_the_run_is_listed_in_a_cut_result(
    monkeypatch: pytest.MonkeyPatch, place: int
) -> None:
    """It stands with the details of its severity, at the place where it was found."""
    findings = collected(5, monkeypatch)
    about_the_run = Finding("info", "TYPO_CHECK_INCOMPLETE", None, None, None, "A notice.")
    for number in range(10):
        if number == place:
            findings.append_notice(about_the_run)
        else:
            findings.append(one("error" if number % 2 else "info", number))

    findings.finalize()

    errors = [("error", 1), ("error", 3), ("error", 5)]
    assert [(finding.severity, finding.row) for finding in findings[:-1]] == [
        *errors,
        ("info", None),
    ]
    assert findings[3] is about_the_run
    assert findings[-1].message == notice_of(
        "5 errors, 0 warnings and 5 information findings",
        "3 errors, 0 warnings and 1 information finding",
        limit=5,
    )


def test_findings_about_the_run_stand_in_their_severity_where_they_were_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    findings = collected(6, monkeypatch)
    findings.append(one("info", 0))
    findings.append_notice(one("info", 1))
    findings.append_notice(one("warning", 2))
    findings.append(one("info", 3))
    for number in range(4, 8):
        findings.append(one("warning", number))

    findings.finalize()

    assert [(finding.severity, finding.row) for finding in findings[:-1]] == [
        ("warning", 2),
        ("warning", 4),
        ("warning", 5),
        ("warning", 6),
        ("info", 1),
    ]


@pytest.mark.parametrize(
    "severities",
    [("error",), ("warning",), ("info",), ("info", "warning", "error")],
)
def test_the_collector_holds_a_bounded_number_of_findings(
    severities: tuple[Severity, ...],
) -> None:
    """Whatever the size of the register, it holds less than the limit for each severity."""
    findings = FindingCollector()
    made: list[weakref.ref[Finding]] = []
    for number in range(100_000):
        for severity in severities:
            finding = one(severity, number)
            made.append(weakref.ref(finding))
            findings.append(finding)
    del finding

    held = sum(reference() is not None for reference in made)
    findings.finalize()
    listed, counted = len(findings), findings.total_count
    held_at_the_end = sum(reference() is not None for reference in made)
    assert held <= len(severities) * (MAX_FINDINGS - 1)
    assert (listed, counted) == (MAX_FINDINGS, 100_000 * len(severities))
    assert held_at_the_end == MAX_FINDINGS - 1


async def validated(client: AsyncClient, rows: list[str]) -> dict[str, Any]:
    content = "\n".join([HEADER, *rows]).encode("utf-8")
    upload = {"file": ("register.csv", content, "text/csv")}
    created = await client.post("/api/v1/validations", files=upload)
    assert created.status_code == 201
    run: dict[str, Any] = created.json()
    return run


def described(issue: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(issue[key] for key in ("severity", "rule", "row", "asset_tag", "message"))


@pytest.mark.anyio
async def test_the_api_the_stored_run_and_the_workbook_list_the_error(client: AsyncClient) -> None:
    row, message = ERRORS["SUPPLY_LOOP"]

    run = await validated(client, [row, *boards(MAX_FINDINGS - 1)])

    metrics = run["metrics"]
    issues = run["issues"]
    first, last, returned = described(issues[0]), issues[-1]["rule"], len(issues)
    assert (metrics["error_count"], metrics["warning_count"]) == (1, MAX_FINDINGS - 1)
    assert (metrics["returned_issue_count"], metrics["issues_truncated"]) == (MAX_FINDINGS, True)
    assert returned == MAX_FINDINGS
    assert first == ("error", "SUPPLY_LOOP", 2, "DB-00001", message)
    assert last == LIMIT_RULE

    stored = (await client.get(f"/api/v1/validations/{run['id']}")).json()["issues"]
    changed = [pair for pair in zip(issues, stored, strict=False) if pair[0] != pair[1]][:3]
    assert (len(stored), changed) == (MAX_FINDINGS, [])

    excel = await client.get(run["download_urls"]["excel"])
    sheet = load_workbook(BytesIO(excel.content), read_only=True)["Issues"]
    top, *others, bottom = sheet.iter_rows(min_row=2, values_only=True)
    assert top[:6] == ("error", "SUPPLY_LOOP", 2, "DB-00001", "panel_tag", message)
    assert bottom[1] == LIMIT_RULE
    assert len(others) == MAX_FINDINGS - 2


@pytest.mark.anyio
async def test_both_reports_list_the_error_of_the_last_row_first(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit is lower here, because a PDF of 10,000 findings takes long to build."""
    limit = 40
    monkeypatch.setattr(validation_service, "MAX_FINDINGS", limit)
    row, message = ERRORS["SUPPLY_LOOP"]

    run = await validated(client, [*boards(MAX_FINDINGS - 1), row])

    error = ("error", "SUPPLY_LOOP", MAX_FINDINGS + 1, "DB-00001", message)
    issues = run["issues"]
    errors = [described(issue) for issue in issues if issue["severity"] == "error"]
    in_the_answer = [issue["rule"] for issue in issues]
    excel = await client.get(run["download_urls"]["excel"])
    sheet = load_workbook(BytesIO(excel.content), read_only=True)["Issues"]
    in_the_workbook = [cells[1] for cells in sheet.iter_rows(min_row=2, values_only=True)]
    pdf = await client.get(run["download_urls"]["pdf"])
    texts = read_pdf(pdf.content).blocks
    named = {"SUPPLY_LOOP", "NAMING_NORMALIZATION", LIMIT_RULE}
    in_the_pdf = [text for text in texts if text in named]
    messages = (message in texts, issues[-1]["message"] in texts)

    assert errors == [error]
    assert in_the_answer == ["SUPPLY_LOOP", *["NAMING_NORMALIZATION"] * (limit - 2), LIMIT_RULE]
    # Each report lists every detail of the result, in the order of the result.
    assert in_the_workbook == in_the_answer
    assert in_the_pdf == in_the_answer
    assert messages == (True, True)


@pytest.mark.anyio
async def test_both_reports_say_how_many_errors_were_found_and_how_many_are_listed(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The table of the findings is left out of the PDF: of 10,000 it takes long to build.
    monkeypatch.setattr(reports._PdfReport, "details", lambda *_: None)

    run = await validated(client, boards(MAX_FINDINGS, row="-5,0,active"))

    listed = sum(issue["severity"] == "error" for issue in run["issues"])
    assert (run["metrics"]["error_count"], listed) == (MAX_FINDINGS, MAX_FINDINGS - 1)
    excel = await client.get(run["download_urls"]["excel"])
    rows = list(load_workbook(BytesIO(excel.content), read_only=True)["Summary"].values)
    metrics = [metric for metric, _ in rows]
    summary = {metric: value for metric, value in rows}
    assert summary.get("Can be accepted") is False
    assert metrics.index("Can be accepted") < metrics.index("Quality score")
    assert summary["Errors"] == MAX_FINDINGS
    assert summary.get("Errors listed") == MAX_FINDINGS - 1
    assert metrics.index("Errors listed") == metrics.index("Errors") + 1
    pdf = await client.get(run["download_urls"]["pdf"])
    decisions = [text for text in read_pdf(pdf.content).blocks if "be accepted" in text]
    assert decisions == [
        "Cannot be accepted: the rules found 10,000 errors. "
        "Errors found: 10,000. Errors listed: 9,999."
    ]


@pytest.mark.anyio
async def test_the_errors_listed_are_counted_in_the_findings_of_the_run(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not worked out from the limit: a finding about the run takes the place of an error."""
    monkeypatch.setattr(validation_service, "MAX_FINDINGS", 4)
    fed_from_no_known_panel = [
        "BRD-1,Board,busbar section,Room A,,,400,0,active",
        "MTR-1,Motor,motor,Room A,BRD-1,C-1,400,5,active",
    ]

    run = await validated(client, [*fed_from_no_known_panel, *boards(5, row="-5,0,active")])

    listed = [issue["severity"] for issue in run["issues"]]
    assert run["metrics"]["error_count"] == 5
    assert listed == ["error", "error", "info", "warning"]
    excel = await client.get(run["download_urls"]["excel"])
    sheet = load_workbook(BytesIO(excel.content))["Summary"]
    summary = {metric: value for metric, value in sheet.values}
    assert (summary["Errors"], summary.get("Errors listed")) == (5, 2)
    pdf = await client.get(run["download_urls"]["pdf"])
    assert (
        "Cannot be accepted: the rules found 5 errors. Errors found: 5. Errors listed: 2."
        in read_pdf(pdf.content).blocks
    )
