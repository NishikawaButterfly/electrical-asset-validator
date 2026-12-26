from __future__ import annotations

import pytest

from electrical_asset_validator.services import validation as validation_service
from electrical_asset_validator.services.ingest import CANONICAL_COLUMNS, parse_dataset
from electrical_asset_validator.services.validation import (
    MAX_ASSET_TAG_CHARACTERS,
    Finding,
    validate_dataset,
)
from tests.conftest import csv_bytes, rows_located_in


def test_clean_register_scores_100(clean_rows: list[dict[str, object]]) -> None:
    dataset = parse_dataset("clean.csv", csv_bytes(clean_rows))

    outcome = validate_dataset(dataset)

    assert outcome.quality_score == 100
    assert outcome.valid_rows == 2
    assert outcome.findings == []


def test_core_data_quality_rules_are_reported(
    clean_rows: list[dict[str, object]],
) -> None:
    rows = [
        *clean_rows,
        {
            "asset_tag": "mtr_001",
            "asset_name": "Backup Motor",
            "asset_type": "motor",
            "location": "Plant 1",
            "panel_tag": "PNL-X",
            "circuit_ref": "c 1",
            "voltage_v": -10,
            "power_kw": "large",
            "status": "activ",
        },
    ]
    dataset = parse_dataset("bad.csv", csv_bytes(rows))

    outcome = validate_dataset(dataset)
    rules = {finding.rule for finding in outcome.findings}

    assert {
        "ASSET_TAG_FORMAT",
        "DUPLICATE_ASSET_TAG",
        "INVALID_NUMBER",
        "VALUE_OUT_OF_RANGE",
        "INVALID_STATUS",
        "UNKNOWN_PANEL_REFERENCE",
        "CIRCUIT_REFERENCE_FORMAT",
    } <= rules
    assert outcome.valid_rows == 1
    assert outcome.quality_score < 100
    assert all(finding.severity in {"error", "warning", "info"} for finding in outcome.findings)
    status_finding = next(
        finding for finding in outcome.findings if finding.rule == "INVALID_STATUS"
    )
    assert status_finding.suggestion == "active"


def test_missing_schema_and_reference_fields_are_distinguished() -> None:
    content = (
        b"asset_tag,asset_name,asset_type,location,voltage_v,power_kw,status\n"
        b"MTR-001,Motor,motor,Plant 1,400,10,active\n"
    )

    outcome = validate_dataset(parse_dataset("missing.csv", content))
    rules_by_field = {(finding.rule, finding.field) for finding in outcome.findings}

    assert ("MISSING_COLUMN", "panel_tag") in rules_by_field
    assert ("MISSING_COLUMN", "circuit_ref") in rules_by_field
    assert ("MISSING_PANEL_REFERENCE", "panel_tag") in rules_by_field
    assert ("MISSING_CIRCUIT_REFERENCE", "circuit_ref") in rules_by_field
    assert outcome.valid_rows == 0
    assert outcome.quality_score == 0


def test_inconsistent_panel_metadata_is_reported() -> None:
    rows = [
        {
            "asset_tag": "PNL-A",
            "asset_name": "Panel",
            "asset_type": "motor",
            "location": "Room A",
            "panel_tag": "",
            "circuit_ref": "",
            "voltage_v": 400,
            "power_kw": 1,
            "status": "decommissioned",
        },
        {
            "asset_tag": "MTR-001",
            "asset_name": "Motor",
            "asset_type": "motor",
            "location": "Room B",
            "panel_tag": "PNL-A",
            "circuit_ref": "C-01",
            "voltage_v": 400,
            "power_kw": 10,
            "status": "active",
        },
    ]

    outcome = validate_dataset(parse_dataset("references.csv", csv_bytes(rows)))
    rules = {finding.rule for finding in outcome.findings}

    assert "INVALID_PANEL_REFERENCE" in rules
    assert "PANEL_LOCATION_MISMATCH" in rules


def test_information_findings_do_not_reduce_quality_score() -> None:
    content = (
        ",".join([*CANONICAL_COLUMNS, "review_note"])
        + "\n"
        + "PNL-A,Panel A,panel,Plant 1,,,400,0,active,fictional\n"
    ).encode()

    outcome = validate_dataset(parse_dataset("extra.csv", content))

    assert outcome.info_count == 1
    assert outcome.error_count == 0
    assert outcome.warning_count == 0
    assert outcome.quality_score == 100


def test_blank_lines_preserve_finding_source_rows() -> None:
    content = (
        ",".join(CANONICAL_COLUMNS)
        + "\n"
        + "PNL-A,Panel A,panel,Plant 1,,,400,0,active\n"
        + "\n"
        + "MTR-001,Motor,motor,Plant 1,PNL-A,C-01,400,-1,active\n"
    ).encode()

    outcome = validate_dataset(parse_dataset("rows.csv", content))
    power_finding = next(
        finding
        for finding in outcome.findings
        if finding.rule == "VALUE_OUT_OF_RANGE" and finding.field == "power_kw"
    )

    assert power_finding.row == 4


def test_overlong_asset_tags_are_blocking_errors() -> None:
    tag = "A" * (MAX_ASSET_TAG_CHARACTERS + 1)
    content = (
        ",".join(CANONICAL_COLUMNS) + "\n" + f"{tag},Panel A,panel,Plant 1,,,400,0,active\n"
    ).encode()

    outcome = validate_dataset(parse_dataset("long-tag.csv", content))

    assert any(finding.rule == "ASSET_TAG_LENGTH" for finding in outcome.findings)
    assert outcome.valid_rows == 0


def test_score_cannot_round_to_100_when_a_blocking_error_exists() -> None:
    rows = [
        {
            "asset_tag": f"PNL-{index:04d}",
            "asset_name": "" if index == 0 else f"Panel {index}",
            "asset_type": "panel",
            "location": "Plant 1",
            "panel_tag": "",
            "circuit_ref": "",
            "voltage_v": 400,
            "power_kw": 0,
            "status": "active",
        }
        for index in range(2_000)
    ]

    outcome = validate_dataset(parse_dataset("large.csv", csv_bytes(rows)))

    assert outcome.error_count == 1
    assert outcome.valid_rows == 1_999
    assert outcome.quality_score == 99.9


def test_finding_output_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
    clean_rows: list[dict[str, object]],
) -> None:
    monkeypatch.setattr(validation_service, "MAX_FINDINGS", 5)
    invalid_rows = [dict(row) for row in clean_rows]
    for row in invalid_rows:
        row.update(
            {
                "asset_name": "",
                "asset_type": "",
                "location": "",
                "panel_tag": "",
                "circuit_ref": "",
                "voltage_v": -1,
                "power_kw": "not-a-number",
                "status": "unknown",
            }
        )

    outcome = validate_dataset(parse_dataset("many-findings.csv", csv_bytes(invalid_rows)))

    assert len(outcome.findings) == 5
    assert outcome.findings[-1].rule == "FINDING_LIMIT_REACHED"
    assert outcome.valid_rows == 0
    assert outcome.error_count > 4
    assert outcome.issue_count > len(outcome.findings)
    assert outcome.returned_issue_count == 5
    assert outcome.issues_truncated is True


@pytest.mark.parametrize(
    ("location", "message"),
    [
        ("Plant  Room   A", "Remove repeated whitespace from 'location'."),
        ("plant room a", "Use a consistent spelling for 'location'."),
        ("plant  room a", "Use a consistent spelling for 'location'."),
    ],
)
def test_a_cell_gets_one_warning_whose_suggestion_corrects_it(location: str, message: str) -> None:
    rows = rows_located_in(["Plant Room A", "Plant Room A", location])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert outcome.findings == [
        Finding(
            severity="warning",
            rule="NAMING_NORMALIZATION",
            row=4,
            asset_tag="AST-00002",
            field="location",
            message=message,
            suggestion="Plant Room A",
            value=location,
        )
    ]
    # One warning costs three points, and three rows can lose thirty.
    assert outcome.quality_score == 90


def test_repeated_whitespace_does_not_hide_a_possible_typo() -> None:
    rows = rows_located_in(["Plant Room A", "Plant Room A", "Plant  Roon A"])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert [(finding.rule, finding.suggestion) for finding in outcome.findings] == [
        ("NAMING_NORMALIZATION", "Plant Roon A"),
        ("POSSIBLE_TYPO", "Plant Room A"),
    ]


def test_repeated_whitespace_in_a_name_is_reported() -> None:
    rows = rows_located_in(["Plant Room A"])
    rows[0]["asset_name"] = "Main   panel"

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert [(finding.field, finding.suggestion) for finding in outcome.findings] == [
        ("asset_name", "Main panel")
    ]


def test_numbered_rooms_are_not_typos_of_each_other() -> None:
    # Half the rooms hold one load and half hold two. Four of the eight blocks
    # have no room with two.
    locations = [
        f"Block {'ABCDEFGH'[room % 8]} Level {room % 5:02d} Room {room:05d}"
        for room in range(400)
        for _ in range(1 + room % 2)
    ]

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows_located_in(locations))))

    assert outcome.findings == []
    assert outcome.quality_score == 100


@pytest.mark.parametrize(
    ("repeated", "single"),
    [
        ("Plant Room 101", "Plant Room 102"),
        ("Plant Room 9", "Plant Room 1012"),
        ("Plant Room Level 1", "Plant Room Level -1"),
        ("Plant Room 2.14", "Plant Room 2"),
        ("Plant Room 3-07", "Plant Room 3-07-1"),
        ("Plant Room 3/07", "Plant Room 3"),
        ("Plant Room Level 1", "Plant Room Level +1"),
        ("Transformer 1.5 MVA", "Transformer 1,5 MVA"),
        ("Block 1 Level 3 Room 12", "Block 2 Level 4 Room 15"),
    ],
)
def test_values_that_differ_only_in_numbers_are_not_typos(repeated: str, single: str) -> None:
    rows = rows_located_in([repeated, repeated, single])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert outcome.findings == []


@pytest.mark.parametrize(
    ("repeated", "single"),
    [
        ("Plant Room A", "Plant Roon A"),
        ("Plant Room A", "Plant Room B"),
        ("Plant Room 101", "Plant Rom 101"),
        ("Plant Room 101", "Plant Room 1O1"),
        ("Plant Room 1", "Plant Room-1"),
        ("Plant Room 1", "Plant Room"),
        ("Plant Room-1", "Plant Room1"),
        ("Plant Room A", "Plant Rooom A"),
        # 44 of 50 characters match, which is 88 %.
        ("Plant Room North Annex Lower", "Plant Room North Annex"),
    ],
)
def test_values_that_differ_in_other_characters_are_possible_typos(
    repeated: str, single: str
) -> None:
    rows = rows_located_in([repeated, repeated, single])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert outcome.findings == [
        Finding(
            severity="warning",
            rule="POSSIBLE_TYPO",
            row=4,
            asset_tag="AST-00002",
            field="location",
            message=f"'{single}' may be a typo or naming variant.",
            suggestion=repeated,
            value=single,
        )
    ]


@pytest.mark.parametrize(
    ("repeated", "single"),
    [
        # 14 of 16 characters match, which is 87.5 %.
        ("Room ABC", "Room ABD"),
        ("Plant Room A", "Slant Room A"),
    ],
)
def test_values_that_are_less_alike_are_not_typos(repeated: str, single: str) -> None:
    rows = rows_located_in([repeated, repeated, single])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert outcome.findings == []


def test_the_result_says_that_a_long_value_was_not_checked_for_typos() -> None:
    note = "See the note on the drawing of the plant room. " * 3
    rows = rows_located_in([note, note, note.replace("drawing", "draving")])

    outcome = validate_dataset(parse_dataset("notes.csv", csv_bytes(rows)))

    assert outcome.findings == [
        Finding(
            severity="info",
            rule="TYPO_CHECK_INCOMPLETE",
            row=None,
            asset_tag=None,
            field=None,
            message=(
                "1 value was not checked for typos. The check makes at most 250,000 "
                "comparisons, on values of up to 128 characters."
            ),
        )
    ]
    assert outcome.quality_score == 100


def loops(suppliers: dict[str, str]) -> list[Finding]:
    """Return the findings about loops in a register of boards and what each names as its panel."""
    rows = [
        {
            "asset_tag": tag,
            "asset_name": "Board",
            "asset_type": "panel",
            "location": "Plant 1",
            "panel_tag": supplier,
            "circuit_ref": "",
            "voltage_v": 400,
            "power_kw": 0,
            "status": "active",
        }
        for tag, supplier in suppliers.items()
    ]
    outcome = validate_dataset(parse_dataset("boards.csv", csv_bytes(rows)))
    return [finding for finding in outcome.findings if finding.rule == "SUPPLY_LOOP"]


def test_a_board_that_names_itself_is_an_error() -> None:
    assert loops({"DB-1": "DB-1", "DB-2": "DB-1"}) == [
        Finding(
            severity="error",
            rule="SUPPLY_LOOP",
            row=2,
            asset_tag="DB-1",
            field="panel_tag",
            message="The asset names itself as its panel.",
            value="DB-1",
        )
    ]


def test_a_loop_is_one_warning_with_its_path_from_the_first_row_on() -> None:
    # DB-9 hangs from the loop and is not a part of it.
    boards = {"DB-9": "DB-2", "DB-1": "db 3", "DB-2": "DB-1", "DB-3": "DB-2"}
    assert loops(boards) == [
        Finding(
            severity="warning",
            rule="SUPPLY_LOOP",
            row=3,
            asset_tag="DB-1",
            field="panel_tag",
            message=(
                "The supply goes round in a loop, each asset fed from the next: "
                "DB-1 (row 3) → DB-3 (row 5) → DB-2 (row 4) → DB-1."
            ),
            value="db 3",
        )
    ]


def test_each_loop_has_its_finding_and_a_tree_has_none() -> None:
    two = {"DB-1": "DB-2", "DB-2": "DB-1", "DB-3": "DB-4", "DB-4": "DB-3", "DB-5": "DB-5"}
    assert [(finding.row, finding.severity) for finding in loops(two)] == [
        (2, "warning"),
        (4, "warning"),
        (6, "error"),
    ]
    assert (
        loops({"DB-1": "", "DB-2": "DB-1", "DB-3": "DB-2", "DB-4": "DB-1", "DB-5": "XX-1"}) == []
    )


def test_a_loop_through_a_whole_register_is_named_in_part() -> None:
    size = 1_010
    boards = {f"DB-{number}": f"DB-{(number + 1) % size}" for number in range(size)}
    (finding,) = loops(boards)
    assert finding.message.endswith("DB-8 (row 10) → DB-9 (row 11) → 1,000 more → DB-0.")
