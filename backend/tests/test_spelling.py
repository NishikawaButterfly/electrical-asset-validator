from __future__ import annotations

from pathlib import Path

import pytest

from electrical_asset_validator.services import spelling
from electrical_asset_validator.services import validation as validation_service
from electrical_asset_validator.services.ingest import parse_dataset
from electrical_asset_validator.services.spelling import character_positions, shared_characters
from electrical_asset_validator.services.validation import (
    Finding,
    FindingCollector,
    validate_dataset,
)
from tests.conftest import csv_bytes, rows_located_in


@pytest.fixture
def compared_lengths(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record the longer length of every pair of values that is compared."""
    lengths: list[int] = []

    def recorded(positions: dict[str, int], length: int, other: str) -> int:
        lengths.append(max(length, len(other)))
        return shared_characters(positions, length, other)

    monkeypatch.setattr(spelling, "shared_characters", recorded)
    return lengths


def _halls(start: int, count: int) -> list[str]:
    """Return different names of nine letters, without a number in them."""
    return [
        "Hall " + "".join("abcdefghij"[int(digit)] for digit in f"{number:04d}")
        for number in range(start, start + count)
    ]


@pytest.mark.parametrize(
    ("value", "other", "shared"),
    [
        ("plant room a", "plant roon a", 11),
        ("plant room", "room plant", 5),
        ("abcbdab", "bdcaba", 4),
        ("aaaa", "aa", 2),
        ("room", "123", 0),
        ("ab" * 64, "ba" * 64, 127),
    ],
)
def test_shared_characters_is_the_longest_common_subsequence(
    value: str, other: str, shared: int
) -> None:
    assert shared_characters(character_positions(value), len(value), other) == shared
    assert shared_characters(character_positions(other), len(other), value) == shared


def test_the_closest_repeated_value_is_suggested() -> None:
    rooms = ["Plant Room 11", "Plant Room 12", "Plant Room 13"]
    rows = rows_located_in([*rooms, *rooms, "Plant Rom 12"])

    (finding,) = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows))).findings

    assert finding.suggestion == "Plant Room 12"


def test_the_last_of_equally_close_values_is_suggested() -> None:
    rows = rows_located_in(["Plant Room A", "Plant Room C"] * 2 + ["Plant Room B"])

    (finding,) = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows))).findings

    assert finding.suggestion == "Plant Room C"


def test_numbered_rooms_are_not_compared(compared_lengths: list[int]) -> None:
    rooms = [f"Level {room % 5} Room {room}" for room in range(100)]
    rows = rows_located_in([*rooms, *rooms[:50]])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert outcome.findings == []
    assert compared_lengths == []


def test_values_of_the_greatest_length_are_compared() -> None:
    name = "Plant Room ".ljust(spelling.MAX_COMPARED_CHARACTERS, "A")
    rows = rows_located_in([name, name, name.replace("Room", "Roon")])

    (finding,) = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows))).findings

    assert (finding.rule, finding.suggestion) == ("POSSIBLE_TYPO", name)


def test_the_wording_of_a_long_value_is_not_split() -> None:
    longest = "a1" * (spelling.MAX_COMPARED_CHARACTERS // 2)

    assert len(spelling.wording(longest)) == 65
    assert spelling.wording(longest + "a") == (longest + "a",)


def test_long_values_are_not_compared(compared_lengths: list[int]) -> None:
    note = "See the note on the drawing. " * 1_100
    rows = rows_located_in([note, note, note.replace("the", "a")])

    validate_dataset(parse_dataset("notes.csv", csv_bytes(rows)))

    assert compared_lengths == []


def test_a_value_is_not_checked_when_a_repeated_one_is_too_long(
    compared_lengths: list[int],
) -> None:
    # The note is 140 characters long and the single value 127.
    note = "See the note on the drawing of the plant room. " * 3
    rows = rows_located_in([note, note, note[:127]])

    outcome = validate_dataset(parse_dataset("notes.csv", csv_bytes(rows)))

    assert compared_lengths == []
    assert [finding.rule for finding in outcome.findings] == ["TYPO_CHECK_INCOMPLETE"]


def test_nothing_is_left_out_when_no_value_is_repeated() -> None:
    note = "See the note on the drawing of the plant room. " * 3
    rows = rows_located_in(["Plant Room A", note])

    assert validate_dataset(parse_dataset("notes.csv", csv_bytes(rows))).findings == []


def test_one_validation_stays_within_its_limits(compared_lengths: list[int]) -> None:
    # 1,000 names on two rows and 1,000 on one row would take a million
    # comparisons, and the asset types share the limit with the locations.
    repeated = _halls(0, 1_000)
    rows = rows_located_in([*repeated, *repeated, *_halls(1_000, 1_000)])
    for row, asset_type in zip(rows, [*_halls(0, 1_500), *_halls(0, 1_500)], strict=True):
        row["asset_type"] = asset_type
    rows[0]["asset_type"] = "Hall of panels"

    outcome = validate_dataset(parse_dataset("halls.csv", csv_bytes(rows)))

    assert 0 < len(compared_lengths) <= spelling.MAX_COMPARISONS
    assert max(compared_lengths) <= spelling.MAX_COMPARED_CHARACTERS
    assert outcome.findings[-1].rule == "TYPO_CHECK_INCOMPLETE"


@pytest.mark.parametrize("limit", [8, 11])
def test_a_value_is_compared_with_every_candidate_or_with_none(
    monkeypatch: pytest.MonkeyPatch, compared_lengths: list[int], limit: int
) -> None:
    monkeypatch.setattr(spelling, "MAX_COMPARISONS", limit)
    repeated = ["Plant Room A", "Plant Room C", "Plant Room D", "Plant Room E"]
    single = ["Plant Roon A", "Plant Roon C", "Plant Roon D", "Plant Roon E"]
    rows = rows_located_in([*repeated, *repeated, *single])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert [(finding.rule, finding.suggestion) for finding in outcome.findings] == [
        ("POSSIBLE_TYPO", "Plant Room A"),
        ("POSSIBLE_TYPO", "Plant Room C"),
        ("TYPO_CHECK_INCOMPLETE", None),
    ]
    assert outcome.findings[-1].message == (
        f"2 values were not checked for typos. The check makes at most {limit} comparisons, "
        "on values of up to 128 characters."
    )
    assert (outcome.info_count, outcome.warning_count) == (1, 2)
    assert len(compared_lengths) == 8


def test_a_result_that_is_cut_still_says_that_the_check_is_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(validation_service, "MAX_FINDINGS", 4)
    note = "See the note on the drawing of the plant room. " * 3
    singles = [f"Plant Room {letter}" for letter in "BCDEF"]
    rows = rows_located_in(["Plant Room A", "Plant Room A", *singles, note])

    outcome = validate_dataset(parse_dataset("rooms.csv", csv_bytes(rows)))

    assert [finding.rule for finding in outcome.findings] == [
        "POSSIBLE_TYPO",
        "POSSIBLE_TYPO",
        "TYPO_CHECK_INCOMPLETE",
        "FINDING_LIMIT_REACHED",
    ]


@pytest.mark.parametrize("details", [0, 3, 4, 5, 9])
def test_the_notice_is_returned_even_when_the_details_are_cut(
    monkeypatch: pytest.MonkeyPatch, details: int
) -> None:
    monkeypatch.setattr(validation_service, "MAX_FINDINGS", 5)
    detail = Finding("warning", "POSSIBLE_TYPO", 2, "LGT-001", "location", "A detail.")
    notice = Finding("info", "TYPO_CHECK_INCOMPLETE", None, None, None, "A notice.")
    findings = FindingCollector()

    for _ in range(details):
        findings.append(detail)
    findings.append_notice(notice)
    findings.finalize()

    kept = findings.count(detail)
    assert findings.count(notice) == 1
    assert findings.total_count == details + 1
    assert findings.truncated is (kept < details)
    assert (findings[-1].rule == "FINDING_LIMIT_REACHED") is findings.truncated
    assert len(findings) == kept + 1 + findings.truncated <= 5


def test_the_manual_states_the_limits() -> None:
    chapter = Path(__file__).resolve().parents[2] / "docs" / "user-guide" / "19-limits.md"
    text = chapter.read_text(encoding="utf-8")

    assert f"| Comparisons in one validation | {spelling.MAX_COMPARISONS:,} |" in text
    assert (
        f"| Characters in a name that is compared | {spelling.MAX_COMPARED_CHARACTERS} |" in text
    )
