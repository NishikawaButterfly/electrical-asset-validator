from __future__ import annotations

from io import BytesIO

import pytest
from openpyxl import Workbook

from electrical_asset_validator.services import comparison as comparison_service
from electrical_asset_validator.services.comparison import compare_datasets
from electrical_asset_validator.services.ingest import (
    CANONICAL_COLUMNS,
    Dataset,
    DatasetError,
    parse_dataset,
)
from tests.conftest import csv_bytes, xlsx_bytes


def _row(tag: str, name: str, power: int) -> dict[str, object]:
    return {
        "asset_tag": tag,
        "asset_name": name,
        "asset_type": "motor",
        "location": "Plant 1",
        "panel_tag": "PNL-A",
        "circuit_ref": f"C-{tag[-1]}",
        "voltage_v": 400,
        "power_kw": power,
        "status": "active",
    }


def test_compare_by_asset_tag_reports_all_change_types() -> None:
    before = parse_dataset(
        "before.csv",
        csv_bytes(
            [
                _row("MTR-001", "Motor 1", 10),
                _row("MTR-002", "Motor 2", 20),
                _row("MTR-003", "Motor 3", 30),
            ]
        ),
    )
    after = parse_dataset(
        "after.csv",
        csv_bytes(
            [
                _row("MTR-001", "Motor 1", 10),
                _row("MTR-002", "Motor 2", 25),
                _row("MTR-004", "Motor 4", 40),
            ]
        ),
    )

    outcome = compare_datasets(before, after)

    assert outcome.added == [{"asset_tag": "MTR-004", "row": 4}]
    assert outcome.removed == [{"asset_tag": "MTR-003", "row": 4}]
    assert outcome.unchanged == 1
    assert outcome.changed == [
        {
            "asset_tag": "MTR-002",
            "changes": [{"field": "power_kw", "before": 20, "after": 25}],
        }
    ]


def _workbook_with(field: str, value: object) -> Dataset:
    row = {**_row("MTR-001", "Motor 1", 10), field: value}
    return parse_dataset(
        "assets.xlsx", xlsx_bytes([[row[column] for column in CANONICAL_COLUMNS]])
    )


@pytest.mark.parametrize("field", ["voltage_v", "power_kw"])
@pytest.mark.parametrize(("number", "logical", "shown"), [(1, True, "TRUE"), (0, False, "FALSE")])
def test_a_number_that_becomes_a_logical_value_is_a_change(
    field: str, number: int, logical: bool, shown: str
) -> None:
    """To Python, 1 equals True and 0 equals False."""
    before, after = _workbook_with(field, number), _workbook_with(field, logical)

    there = compare_datasets(before, after).changed
    back = compare_datasets(after, before).changed

    assert there == [
        {"asset_tag": "MTR-001", "changes": [{"field": field, "before": number, "after": shown}]}
    ]
    assert back == [
        {"asset_tag": "MTR-001", "changes": [{"field": field, "before": shown, "after": number}]}
    ]


def test_a_workbook_and_its_csv_export_are_the_same_register() -> None:
    """Excel writes a logical value to a CSV file as it shows it."""
    row = _row("MTR-001", "Motor 1", 10)
    workbook = {**row, "location": False, "voltage_v": 400.0, "power_kw": True}
    export = {**row, "location": "FALSE", "voltage_v": "400", "power_kw": "TRUE"}

    outcome = compare_datasets(
        parse_dataset(
            "assets.xlsx", xlsx_bytes([[workbook[column] for column in CANONICAL_COLUMNS]])
        ),
        parse_dataset("assets.csv", csv_bytes([export])),
    )

    assert outcome.changed == []
    assert outcome.unchanged == 1


def test_comparison_rejects_ambiguous_tags() -> None:
    before = parse_dataset(
        "before.csv",
        csv_bytes(
            [
                _row("MTR-001", "Motor 1", 10),
                _row("mtr_001", "Motor duplicate", 20),
            ]
        ),
    )
    after = parse_dataset("after.csv", csv_bytes([_row("MTR-001", "Motor", 10)]))

    with pytest.raises(DatasetError, match="duplicate asset_tag"):
        compare_datasets(before, after)


def test_comparison_requires_the_complete_canonical_schema() -> None:
    incomplete = parse_dataset(
        "before.csv",
        b"asset_tag,asset_name\nMTR-001,Motor\n",
    )
    complete = parse_dataset(
        "after.csv",
        csv_bytes([_row("MTR-001", "Motor", 10)]),
    )

    with pytest.raises(DatasetError, match="missing canonical columns"):
        compare_datasets(incomplete, complete)


def test_comparison_rejects_a_unique_noncanonical_tag() -> None:
    before = parse_dataset(
        "before.csv",
        csv_bytes([_row("mtr_001", "Motor", 10)]),
    )
    after = parse_dataset(
        "after.csv",
        csv_bytes([_row("MTR-001", "Motor", 10)]),
    )

    with pytest.raises(DatasetError, match="invalid asset_tag"):
        compare_datasets(before, after)


def test_equivalent_csv_and_xlsx_numbers_compare_as_unchanged() -> None:
    row = _row("MTR-001", "Motor", 10)
    before = parse_dataset("before.csv", csv_bytes([row]))

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(CANONICAL_COLUMNS)
    sheet.append([row[column] for column in CANONICAL_COLUMNS])
    output = BytesIO()
    workbook.save(output)
    after = parse_dataset("after.xlsx", output.getvalue())

    outcome = compare_datasets(before, after)

    assert outcome.unchanged == 1
    assert outcome.added == []
    assert outcome.removed == []
    assert outcome.changed == []


def test_equivalent_textual_csv_and_numeric_xlsx_cells_are_unchanged() -> None:
    csv_row = _row("MTR-001", "123", 10)
    csv_row["location"] = "1"
    before = parse_dataset("before.csv", csv_bytes([csv_row]))

    xlsx_row = dict(csv_row)
    xlsx_row["asset_name"] = 123
    xlsx_row["location"] = 1
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(CANONICAL_COLUMNS)
    sheet.append([xlsx_row[column] for column in CANONICAL_COLUMNS])
    output = BytesIO()
    workbook.save(output)
    after = parse_dataset("after.xlsx", output.getvalue())

    outcome = compare_datasets(before, after)

    assert outcome.unchanged == 1
    assert outcome.changed == []


def test_comparison_detail_output_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(comparison_service, "MAX_COMPARISON_DETAILS", 1)
    before = parse_dataset(
        "before.csv",
        csv_bytes([_row("MTR-001", "Motor 1", 10)]),
    )
    after = parse_dataset(
        "after.csv",
        csv_bytes([_row("MTR-001", "Renamed Motor", 20)]),
    )

    with pytest.raises(DatasetError, match="1-detail output limit"):
        compare_datasets(before, after)
