"""A register names the type words of its own panels."""

from __future__ import annotations

import json
from collections import Counter
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook

from electrical_asset_validator.services import validation as rules
from electrical_asset_validator.services.ingest import (
    CANONICAL_COLUMNS,
    Dataset,
    MappingError,
    parse_column_mapping,
    parse_dataset,
)

from .pdf_reader import read_pdf

CORRECTED = Path(__file__).resolve().parents[2] / "sample-data/case-study/register-corrected.csv"
MAPPING = json.dumps(
    {
        "Tag": "asset_tag",
        "Panel": "panel_tag",
        "Voltage (V)": "voltage_v",
        "Power (kW)": "power_kw",
    }
)
# What the retyped sample gives while its word is not named.
WARNINGS = {
    "INVALID_PANEL_REFERENCE": 17,
    "MISSING_PANEL_REFERENCE": 7,
    "MISSING_CIRCUIT_REFERENCE": 7,
}
NEW_RULE = "UNNAMED_PANEL_TYPE"
UNPRINTABLE = (
    "A panel type cannot contain a character that cannot be printed, such as a zero-width space."
)


def retyped(word: str, *changes: tuple[str, str]) -> bytes:
    """Return the corrected sample with another type word in its seven panel rows."""
    text = CORRECTED.read_text(encoding="utf-8")
    assert text.count(",panel,") == 7
    text = text.replace(",panel,", f",{word},")
    for old, new in changes:
        assert text.count(old) == 1
        text = text.replace(old, new)
    return text.encode("utf-8")


def dataset(content: bytes) -> Dataset:
    return parse_dataset("register.csv", content, parse_column_mapping(MAPPING))


def judged(content: bytes, *panel_types: str) -> Any:
    return rules.validate_dataset(dataset(content), panel_types=list(panel_types))


def upload(content: bytes) -> dict[str, Any]:
    return {"file": ("register.csv", content, "text/csv")}


@pytest.mark.parametrize("word", ["DB", "MCC", "SWBD"])
def test_the_retyped_sample_starts_with_31_warnings(word: str) -> None:
    outcome = rules.validate_dataset(dataset(retyped(word)))

    assert outcome.quality_score == 61.2
    assert (outcome.error_count, outcome.warning_count) == (0, 31)
    assert {rule: count for rule, count in WARNINGS.items()} == {
        rule: count
        for rule, count in Counter(finding.rule for finding in outcome.findings).items()
        if rule in WARNINGS
    }


@pytest.mark.parametrize(
    ("word", "named"),
    [
        ("DB", "DB"),
        ("MCC", "mcc"),
        ("SWBD", "  Swbd "),
        ("Motor Control Centre", "motor-control_centre"),
    ],
)
def test_the_retyped_sample_is_clean_once_its_word_is_named(word: str, named: str) -> None:
    outcome = judged(retyped(word), named)

    assert outcome.findings == []
    assert outcome.quality_score == 100.0


@pytest.mark.parametrize("named", [["D"], ["B", "DBX", "D B"], ["motor"]])
def test_a_named_word_is_the_whole_type_and_not_a_part_of_it(named: list[str]) -> None:
    outcome = judged(retyped("DB"), *named)

    assert outcome.quality_score == 61.2
    assert outcome.warning_count == 31


@pytest.mark.parametrize(
    "asset_type",
    ["panel", "Sub-panel", "Main Switchboard", "distribution board", "Distribution_Board 2"],
)
def test_the_four_words_mean_a_panel_with_or_without_named_words(asset_type: str) -> None:
    assert rules.is_panel_asset(asset_type)
    assert rules.is_panel_asset(asset_type, frozenset({"db"}))
    assert not rules.is_panel_asset("motor", frozenset({"db"}))
    assert not rules.is_panel_asset(None, frozenset({"db"}))


def test_a_panel_that_no_row_has_is_still_reported() -> None:
    content = retyped("DB", (",PNL-C-ROOF,C01,", ",PNL-C-X9,C01,"))

    outcome = judged(content, "DB")

    assert [(finding.rule, finding.value) for finding in outcome.findings] == [
        ("UNKNOWN_PANEL_REFERENCE", "PNL-C-X9")
    ]


def test_one_finding_names_the_word_whose_rows_are_used_as_panels() -> None:
    outcome = judged(retyped("DB"))

    [finding] = [finding for finding in outcome.findings if finding.rule == NEW_RULE]
    assert (finding.severity, finding.row, finding.asset_tag, finding.field) == (
        "info",
        None,
        None,
        "asset_type",
    )
    assert finding.value == "DB"
    # Six of the seven are named by another row. The main switchboard is not.
    assert finding.message == (
        "Other rows name as their panel rows of this type, which is not a panel type: "
        "6 rows, named by 17 rows."
    )
    assert finding.suggestion is not None
    assert "panel_types" in finding.suggestion


def test_the_new_finding_leaves_the_warnings_and_the_score_as_they_were() -> None:
    outcome = judged(retyped("DB"))

    counts = Counter(finding.rule for finding in outcome.findings)
    assert counts == {**WARNINGS, NEW_RULE: 1}
    assert (outcome.error_count, outcome.warning_count, outcome.info_count) == (0, 31, 1)
    assert outcome.quality_score == 61.2


def test_each_word_has_its_own_finding_in_the_order_of_the_register() -> None:
    content = retyped(
        "DB",
        ("PNL-C-SVR,Server Room Panel,DB,", "PNL-C-SVR,Server Room Panel,mcc,"),
        ("PNL-C-ROOF,Roof Plant Panel,DB,", "PNL-C-ROOF,Roof Plant Panel,M.C.C.,"),
    )

    outcome = judged(content, "M.C.C.")

    found = [finding for finding in outcome.findings if finding.rule == NEW_RULE]
    assert [(finding.value, finding.message.partition(": ")[2]) for finding in found] == [
        ("DB", "4 rows, named by 13 rows."),
        ("mcc", "1 row, named by 3 rows."),
    ]
    assert outcome.info_count == 2


# Types that a register can have: with a comma, a quote, two spaces, the words of a message.
ODD_TYPES = ["Board, main", "Owner's DB", "L-V  board", "x' (1 row, named by 1 row); 'Fake"]


def test_the_value_of_a_finding_names_its_type_when_it_is_sent_back() -> None:
    panels = [
        f'PNL-{n},Board {n},"{word}",Hall,,,400,0,active' for n, word in enumerate(ODD_TYPES)
    ]
    loads = [f"MTR-{n},Motor {n},motor,Hall,PNL-{n},C-{n},400,5,active" for n in range(4)]
    content = "\n".join([",".join(CANONICAL_COLUMNS), *panels, *loads]).encode("utf-8")
    first = rules.validate_dataset(parse_dataset("register.csv", content))
    values = [finding.value for finding in first.findings if finding.rule == NEW_RULE]

    assert values == [*ODD_TYPES[:2], "L-V board", ODD_TYPES[3]]
    for value in values:
        assert value is not None
        assert rules.parse_panel_types(json.dumps([value])) == [value]
    again = rules.validate_dataset(
        parse_dataset("register.csv", content), rules.parse_panel_types(json.dumps(values))
    )
    # What is left is about the two spaces of one cell.
    assert [finding.rule for finding in again.findings] == ["NAMING_NORMALIZATION"]


def test_no_more_than_ten_types_have_a_finding_and_one_more_counts_the_rest() -> None:
    panels = [f"PNL-{n},Board {n},kind {n},Hall,,,400,0,active" for n in range(12)]
    loads = [f"MTR-{n},Motor {n},motor,Hall,PNL-{n},C-{n},400,5,active" for n in range(12)]
    content = "\n".join([",".join(CANONICAL_COLUMNS), *panels, *loads]).encode("utf-8")

    outcome = rules.validate_dataset(parse_dataset("register.csv", content))

    found = [finding for finding in outcome.findings if finding.rule == NEW_RULE]
    assert [finding.value for finding in found] == [*[f"kind {n}" for n in range(10)], None]
    assert found[-1].message == (
        "Other rows name as their panel rows of more types that are not panel types. "
        "Types without a finding: 2."
    )
    assert outcome.info_count == 11


@pytest.mark.parametrize(
    ("word", "shown", "reason"),
    [
        ("T" * 70, "T" * 64 + "…", "Each panel type must have 1 to 64 characters."),
        ("D\u200bB", "D\\u200bB", UNPRINTABLE),
    ],
)
def test_a_type_that_cannot_be_named_has_a_finding_that_says_so_and_no_value(
    word: str, shown: str, reason: str
) -> None:
    rows = [
        f"PNL-1,Board 1,{word},Hall,,,400,0,active",
        "MTR-1,Motor 1,motor,Hall,PNL-1,C-1,400,5,active",
    ]
    content = "\n".join([",".join(CANONICAL_COLUMNS), *rows]).encode("utf-8")

    outcome = rules.validate_dataset(parse_dataset("register.csv", content))

    [finding] = [finding for finding in outcome.findings if finding.rule == NEW_RULE]
    assert finding.value is None
    assert finding.message == (
        "Other rows name as their panel rows of a type that cannot be named in panel_types: "
        f"'{shown}' (1 row, named by 1 row). {reason}"
    )
    assert finding.suggestion is not None
    assert "panel_types" not in finding.suggestion
    with pytest.raises(MappingError):
        rules.parse_panel_types(json.dumps([word]))


def test_a_row_that_names_itself_is_not_counted() -> None:
    content = retyped("panel", ("Block C Roof,PNL-C-ROOF,C01,", "Block C Roof,CHL-C-01,C01,"))

    outcome = judged(content)

    assert "SUPPLY_LOOP" in {finding.rule for finding in outcome.findings}
    assert NEW_RULE not in {finding.rule for finding in outcome.findings}


@pytest.mark.parametrize(
    ("sent", "message"),
    [
        ("DB", "panel_types must be a JSON array of texts."),
        ('{"DB": true}', "panel_types must be a JSON array of texts."),
        ('["DB", 7]', "panel_types must be a JSON array of texts."),
        ('["DB", " "]', "Each panel type must have 1 to 64 characters."),
        (json.dumps(["D" * 65]), "Each panel type must have 1 to 64 characters."),
        (json.dumps(["D\x07B"]), "A panel type cannot contain a control character."),
        ('["D\\ud800B"]', "panel_types must be valid Unicode text."),
        (json.dumps(["DB\u200b"]), UNPRINTABLE),
        (json.dumps(["\ufeffDB"]), UNPRINTABLE),
        (json.dumps(["D\u00adB"]), UNPRINTABLE),
        (json.dumps([f"T{n}" for n in range(21)]), "No more than 20 panel types can be named."),
    ],
)
def test_panel_types_that_cannot_be_used_are_refused(sent: str, message: str) -> None:
    with pytest.raises(MappingError) as refused:
        rules.parse_panel_types(sent)

    assert str(refused.value) == message


def test_a_named_row_without_a_type_is_not_counted() -> None:
    rows = [
        "PNL-1,Board 1,,Hall,,,400,0,active",
        "MTR-1,Motor 1,motor,Hall,PNL-1,C-1,400,5,active",
    ]
    content = "\n".join([",".join(CANONICAL_COLUMNS), *rows]).encode("utf-8")

    outcome = rules.validate_dataset(parse_dataset("register.csv", content))

    found = {finding.rule for finding in outcome.findings}
    assert {"INVALID_PANEL_REFERENCE", "REQUIRED_FIELD"} <= found
    assert NEW_RULE not in found


def test_a_cut_run_returns_the_new_finding_and_the_notice_of_the_typo_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rules, "MAX_FINDINGS", 12)
    unchecked = f"OLD-1,Old pump,pump,{'L' * 141},,,400,5,decommissioned\n"

    outcome = judged(retyped("DB") + unchecked.encode("utf-8"))

    found = [finding.rule for finding in outcome.findings]
    assert len(found) == 12
    assert found[-3:] == [NEW_RULE, "TYPO_CHECK_INCOMPLETE", "FINDING_LIMIT_REACHED"]
    assert set(found[:-3]) <= set(WARNINGS)
    assert outcome.info_count == 2


def test_panel_types_are_kept_as_they_were_sent_and_once_each() -> None:
    assert rules.parse_panel_types('[" DB ", "db", "Dist  Board", "dist-board"]') == [
        "DB",
        "Dist Board",
    ]
    assert rules.parse_panel_types(json.dumps(["D" * 64] + [f"T{n}" for n in range(19)]))
    assert rules.parse_panel_types("[]") == []


@pytest.mark.parametrize("space", ["\t", "\n", "\r\n", "\x1f", "\x85", "\xa0"])
def test_white_space_inside_a_panel_type_counts_as_one_space(space: str) -> None:
    assert rules.parse_panel_types(json.dumps([f"Dist{space}Board"])) == ["Dist Board"]


@pytest.mark.anyio
async def test_a_validation_takes_panel_types_and_its_reports_name_them(
    client: AsyncClient,
) -> None:
    created = await client.post(
        "/api/v1/validations",
        files=upload(retyped("DB")),
        data={"mapping": MAPPING, "panel_types": '["DB", "MCC"]'},
    )

    assert created.status_code == 201
    run = created.json()
    assert (run["quality_score"], run["issues"]) == (100.0, [])
    assert run["panel_types"] == ["DB", "MCC"]
    detail = (await client.get(f"/api/v1/validations/{run['id']}")).json()
    assert detail["panel_types"] == ["DB", "MCC"]
    pdf = await client.get(run["download_urls"]["pdf"])
    assert "Panel types named: DB, MCC" in read_pdf(pdf.content).blocks
    excel = await client.get(run["download_urls"]["excel"])
    summary = list(load_workbook(BytesIO(excel.content))["Summary"].values)
    assert ("Panel types named", "DB, MCC") in summary


@pytest.mark.anyio
async def test_the_pdf_names_each_panel_type_of_a_long_list(client: AsyncClient) -> None:
    named = [f"T{n:02d}{'x' * 61}" for n in range(19)] + ["DB"]
    created = await client.post(
        "/api/v1/validations",
        files=upload(retyped("DB")),
        data={"mapping": MAPPING, "panel_types": json.dumps(named)},
    )

    run = created.json()
    assert (run["quality_score"], run["panel_types"]) == (100.0, named)
    pdf = await client.get(run["download_urls"]["pdf"])
    [line] = [
        "".join(block.split())
        for block in read_pdf(pdf.content).blocks
        if block.startswith("Panel types named")
    ]
    assert line == "Paneltypesnamed:" + ",".join(named)
    excel = await client.get(run["download_urls"]["excel"])
    summary = list(load_workbook(BytesIO(excel.content))["Summary"].values)
    assert ("Panel types named", ", ".join(named)) in summary


@pytest.mark.anyio
async def test_a_validation_without_panel_types_says_that_none_was_named(
    client: AsyncClient,
) -> None:
    created = await client.post(
        "/api/v1/validations", files=upload(retyped("DB")), data={"mapping": MAPPING}
    )

    run = created.json()
    assert run["panel_types"] == []
    assert run["metrics"]["warning_count"] == 31
    assert [issue["value"] for issue in run["issues"] if issue["rule"] == NEW_RULE] == ["DB"]
    pdf = await client.get(run["download_urls"]["pdf"])
    assert "Panel types named: none" in read_pdf(pdf.content).blocks
    excel = await client.get(run["download_urls"]["excel"])
    summary = list(load_workbook(BytesIO(excel.content))["Summary"].values)
    assert ("Panel types named", "none") in summary


@pytest.mark.anyio
async def test_a_validation_refuses_panel_types_that_cannot_be_used(client: AsyncClient) -> None:
    refused = await client.post(
        "/api/v1/validations",
        files=upload(retyped("DB")),
        data={"mapping": MAPPING, "panel_types": '"DB"'},
    )

    assert refused.status_code == 422
    assert refused.json() == {
        "detail": "panel_types must be a JSON array of texts.",
        "field": "panel_types",
    }
    assert (await client.get("/api/v1/validations")).json() == []


@pytest.mark.anyio
async def test_a_saved_mapping_keeps_panel_types_for_a_later_validation(
    client: AsyncClient,
) -> None:
    body = {"name": "Block C", "mapping": json.loads(MAPPING), "panel_types": [" DB ", "db"]}
    saved = await client.post("/api/v1/mappings", json=body)
    plain = await client.post(
        "/api/v1/mappings", json={"name": "Plain", "mapping": json.loads(MAPPING)}
    )

    assert (saved.status_code, plain.status_code) == (201, 201)
    assert saved.json()["panel_types"] == ["DB"]
    assert plain.json()["panel_types"] == []
    listed = (await client.get("/api/v1/mappings")).json()
    assert [(one["name"], one["panel_types"]) for one in listed] == [
        ("Block C", ["DB"]),
        ("Plain", []),
    ]
    again = await client.post(
        "/api/v1/validations",
        files=upload(retyped("DB")),
        data={
            "mapping": json.dumps(listed[0]["mapping"]),
            "panel_types": json.dumps(listed[0]["panel_types"]),
        },
    )
    assert (again.json()["quality_score"], again.json()["issues"]) == (100.0, [])


@pytest.mark.anyio
async def test_replacing_a_saved_mapping_keeps_its_panel_types_unless_it_sends_them(
    client: AsyncClient,
) -> None:
    body = {"name": "Block C", "mapping": json.loads(MAPPING), "replace": True}
    await client.post("/api/v1/mappings", json={**body, "panel_types": ["DB"]})

    kept = await client.post("/api/v1/mappings", json=body)
    cleared = await client.post("/api/v1/mappings", json={**body, "panel_types": []})

    assert (kept.status_code, kept.json()["panel_types"]) == (200, ["DB"])
    assert (cleared.status_code, cleared.json()["panel_types"]) == (200, [])


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("sent", "message"),
    [
        ("DB", "panel_types must be a JSON array of texts."),
        (["DB", None], "panel_types must be a JSON array of texts."),
        ([""], "Each panel type must have 1 to 64 characters."),
        ([f"T{n}" for n in range(21)], "No more than 20 panel types can be named."),
    ],
)
async def test_a_saved_mapping_refuses_panel_types_that_cannot_be_used(
    client: AsyncClient, sent: Any, message: str
) -> None:
    body = {"name": "Block C", "mapping": json.loads(MAPPING), "panel_types": sent}

    refused = await client.post("/api/v1/mappings", json=body)

    assert refused.status_code == 422
    assert refused.json() == {"detail": message, "field": "panel_types"}
    assert (await client.get("/api/v1/mappings")).json() == []


@pytest.mark.anyio
async def test_a_refusal_for_another_reason_names_no_field(client: AsyncClient) -> None:
    body = {"name": "Block C", "mapping": {"Tag": "no_such_field"}, "panel_types": ["DB"]}

    saved = await client.post("/api/v1/mappings", json=body)
    run = await client.post(
        "/api/v1/validations",
        files=upload(retyped("DB")),
        data={"mapping": "[]", "panel_types": '["DB"]'},
    )

    assert (saved.status_code, run.status_code) == (422, 422)
    assert set(saved.json()) == {"detail"}
    assert set(run.json()) == {"detail"}


@pytest.mark.anyio
async def test_the_list_of_validations_says_which_panel_types_each_run_had(
    client: AsyncClient,
) -> None:
    for data in ({"mapping": MAPPING}, {"mapping": MAPPING, "panel_types": '["DB", "MCC"]'}):
        created = await client.post("/api/v1/validations", files=upload(retyped("DB")), data=data)
        assert created.status_code == 201

    listed = (await client.get("/api/v1/validations")).json()

    assert sorted((run["panel_types"] for run in listed), key=len) == [[], ["DB", "MCC"]]
