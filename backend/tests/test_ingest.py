from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from io import BytesIO
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart
from openpyxl.drawing.image import Image as Picture
from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH
from PIL import Image

from electrical_asset_validator.services import ingest
from electrical_asset_validator.services.ingest import (
    CANONICAL_COLUMNS,
    DatasetError,
    parse_dataset,
)
from electrical_asset_validator.services.validation import validate_dataset
from tests.conftest import (
    EMPTY_FORMULA,
    FORMULA_RESULTS,
    FORMULA_ROWS,
    edit_parts,
    edit_sheet,
    replace_in_sheet,
    with_cached_values,
    with_stated_size,
    xlsx_bytes,
)

PANEL: list[Any] = ["PNL-A", "Main Panel", "panel", "Plant 1", None, None, 400, 0, "active"]
MOTOR: list[Any] = ["MTR-1", "Motor", "motor", "Plant 1", "PNL-A", "C-01", 400, 15, "active"]


def test_csv_headers_are_safely_normalized() -> None:
    content = (
        b"Asset Tag,Asset Name,Asset Type,Location,Panel Tag,Circuit Ref,"
        b"Voltage V,Power KW,Status\n"
        b"PNL-A,Main Panel,panel,Plant 1,,,400,0,active\n"
    )

    dataset = parse_dataset("assets.csv", content)

    assert dataset.present_columns == set(CANONICAL_COLUMNS)
    assert dataset.records[0]["asset_tag"] == "PNL-A"
    assert dataset.records[0]["panel_tag"] is None
    assert dataset.records[0]["voltage_v"] == 400
    assert dataset.records[0]["power_kw"] == 0


def test_xlsx_first_worksheet_is_supported() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(CANONICAL_COLUMNS)
    sheet.append(["PNL-A", "Main Panel", "panel", "Plant 1", None, None, 400, 0, "active"])
    output = BytesIO()
    workbook.save(output)

    dataset = parse_dataset("assets.xlsx", output.getvalue())

    assert len(dataset.records) == 1
    assert dataset.records[0]["voltage_v"] == 400


def test_xlsx_formulas_are_read_as_the_result_the_workbook_stores() -> None:
    content = with_cached_values(xlsx_bytes(FORMULA_ROWS), FORMULA_RESULTS)

    dataset = parse_dataset("assets.xlsx", content)

    assert [record["voltage_v"] for record in dataset.records] == [400, 400]
    assert [record["power_kw"] for record in dataset.records] == [0, 15]
    # The register is sound, so it must validate as one rather than as a wall
    # of invalid-number findings.
    assert validate_dataset(dataset).quality_score == 100


def test_xlsx_formulas_with_no_stored_result_are_refused_once_for_the_file() -> None:
    content = xlsx_bytes(FORMULA_ROWS)

    with pytest.raises(DatasetError) as excinfo:
        parse_dataset("assets.xlsx", content)

    assert str(excinfo.value) == (
        "The XLSX workbook has 3 formulas with no stored result, the first in "
        "cell G2. Open it in Excel or LibreOffice and save it so the results "
        "are stored, or replace the formulas with their values, then upload it "
        "again."
    )


def test_a_single_uncalculated_formula_is_named_by_its_cell() -> None:
    content = xlsx_bytes(FORMULA_ROWS)
    # Every formula but one now carries the result a spreadsheet would cache.
    content = with_cached_values(content, {"G2": "400", "G3": "400"})

    with pytest.raises(DatasetError) as excinfo:
        parse_dataset("assets.xlsx", content)

    assert str(excinfo.value).startswith(
        "The XLSX workbook has a formula in cell H3 with no stored result."
    )


def _with_pictures(chart_at: int) -> bytes:
    """A register, a sheet of notes and a chart sheet, and a picture on each of those two."""
    picture = BytesIO()
    Image.new("RGB", (2, 2)).save(picture, "PNG")
    workbook = load_workbook(BytesIO(xlsx_bytes([PANEL, MOTOR])))
    notes = workbook.create_sheet("Notes")
    notes.append(["Not a register"])
    notes.add_image(Picture(picture), "B2")
    workbook.create_chartsheet("Chart", chart_at).add_chart(BarChart())
    output = BytesIO()
    workbook.save(output)
    # openpyxl puts no picture on a chart sheet, so the chart sheet gets the drawing of the notes.
    drawing_of_chart = "xl/chartsheets/_rels/sheet1.xml.rels"
    return edit_parts(
        output.getvalue(),
        {drawing_of_chart: lambda rels: rels.replace("drawing2.xml", "drawing1.xml")},
    )


@pytest.mark.parametrize("chart_at", [0, 2])
def test_no_picture_in_a_workbook_is_opened(
    chart_at: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = _with_pictures(chart_at)
    opened: list[object] = []
    monkeypatch.setattr(Image, "open", lambda *args, **_: opened.append(args))

    dataset = parse_dataset("assets.xlsx", content)

    assert opened == []
    assert dataset == parse_dataset("assets.xlsx", xlsx_bytes([PANEL, MOTOR]))


def test_only_the_parts_that_hold_the_register_are_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """openpyxl writes each text into its sheet, so no list of shared texts is among them."""
    content = _with_pictures(chart_at=2)
    opened: set[str] = set()
    open_part = ZipFile.open

    def note_and_open(archive: ZipFile, part: str, *args: Any, **kwargs: Any) -> Any:
        opened.add(part)
        return open_part(archive, part, *args, **kwargs)

    monkeypatch.setattr(ZipFile, "open", note_and_open)

    parse_dataset("assets.xlsx", content)

    assert opened == {
        "[Content_Types].xml",
        "xl/_rels/workbook.xml.rels",
        "xl/styles.xml",
        "xl/workbook.xml",
        "xl/worksheets/sheet1.xml",
    }


@pytest.mark.parametrize(
    ("part", "old", "new"),
    [
        # The first sheet names a part that is not in the file.
        ("xl/_rels/workbook.xml.rels", "worksheets/sheet1.xml", "worksheets/gone.xml"),
        # It names no part.
        ("xl/workbook.xml", ' r:id="rId1"', ""),
    ],
)
def test_a_later_sheet_is_not_read_in_place_of_a_first_one_that_is_missing(
    part: str, old: str, new: str
) -> None:
    def lose_the_first_sheet(xml: str) -> str:
        assert xml.count(old) == 1, f"{old} occurs {xml.count(old)} times"
        return xml.replace(old, new)

    content = edit_parts(_with_pictures(chart_at=2), {part: lose_the_first_sheet})

    with pytest.raises(DatasetError, match="could not be read"):
        parse_dataset("assets.xlsx", content)


def test_a_workbook_with_no_worksheet_is_refused() -> None:
    workbook = Workbook()
    workbook.remove(workbook.worksheets[0])
    workbook.create_chartsheet("Chart").add_chart(BarChart())
    output = BytesIO()
    workbook.save(output)

    with pytest.raises(DatasetError, match="does not contain a worksheet"):
        parse_dataset("assets.xlsx", output.getvalue())


def test_text_that_merely_looks_like_a_formula_is_left_alone() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(CANONICAL_COLUMNS)
    sheet.append(["PNL-A", "Main Panel", "panel", "Plant 1", None, None, 400, 0, "active"])
    name_cell = sheet.cell(row=2, column=2)
    name_cell.value = "=200*2"
    name_cell.data_type = "s"
    output = BytesIO()
    workbook.save(output)

    dataset = parse_dataset("assets.xlsx", output.getvalue())

    # A text cell is not a formula, so it is neither resolved nor refused.
    assert dataset.records[0]["asset_name"] == "=200*2"


def test_a_formula_the_workbook_stored_as_an_error_is_reported_by_the_rules() -> None:
    content = xlsx_bytes(FORMULA_ROWS)
    content = with_cached_values(content, {"G2": "400", "G3": "400", "H3": "#DIV/0!"})

    dataset = parse_dataset("assets.xlsx", content)

    # The workbook does hold a result; it is the spreadsheet's own error value.
    # That belongs to the row, not to the file, so the numeric rule reports it.
    assert dataset.records[1]["power_kw"] == "#DIV/0!"
    findings = validate_dataset(dataset).findings
    assert [(finding.rule, finding.row, finding.field) for finding in findings] == [
        ("INVALID_NUMBER", 3, "power_kw")
    ]


@pytest.mark.parametrize("no_text", ["<v></v>", "<v/>"])
def test_a_formula_whose_result_is_empty_reads_as_a_blank_cell(no_text: str) -> None:
    panel, motor = FORMULA_ROWS
    blank = xlsx_bytes([panel, [*motor[:5], None, *motor[6:]]])
    formula = xlsx_bytes([panel, [*motor[:5], EMPTY_FORMULA, *motor[6:]]])
    stored = with_cached_values(formula, {**FORMULA_RESULTS, "F3": ""})
    stored = replace_in_sheet(stored, "<v></v>", no_text)

    dataset = parse_dataset("assets.xlsx", stored)

    assert dataset.records[1]["circuit_ref"] is None
    assert dataset == parse_dataset("assets.xlsx", with_cached_values(blank, FORMULA_RESULTS))


def test_rows_whose_formulas_give_nothing_are_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    """A register can carry its formulas on to rows that hold no asset yet."""
    monkeypatch.setattr(ingest, "MAX_ROWS", 2)
    unused = [EMPTY_FORMULA] * len(CANONICAL_COLUMNS)
    nothing = {f"{column}{row}": "" for row in (3, 5) for column in "ABCDEFGHI"}
    spaces = {f"{column}6": " " for column in "ABCDEFGHI"}
    content = xlsx_bytes([PANEL, unused, MOTOR, unused, unused])
    content = with_cached_values(content, {**nothing, **spaces})

    dataset = parse_dataset("assets.xlsx", content)

    assert dataset.row_numbers == [2, 4]
    assert dataset.records == parse_dataset("assets.xlsx", xlsx_bytes([PANEL, MOTOR])).records


def test_a_header_whose_formula_gives_nothing_adds_no_column() -> None:
    rows = [[*row, EMPTY_FORMULA] for row in FORMULA_ROWS]
    content = xlsx_bytes(rows, header=[*CANONICAL_COLUMNS, EMPTY_FORMULA])
    content = with_cached_values(content, {**FORMULA_RESULTS, "J1": "", "J2": "", "J3": ""})

    dataset = parse_dataset("assets.xlsx", content)

    plain = with_cached_values(xlsx_bytes(FORMULA_ROWS), FORMULA_RESULTS)
    assert dataset == parse_dataset("assets.xlsx", plain)


def test_a_text_formula_without_a_result_is_refused() -> None:
    """The type alone is no result: a program can write it for a formula that it never ran."""
    content = with_cached_values(xlsx_bytes(FORMULA_ROWS), {**FORMULA_RESULTS, "H3": ""})
    content = replace_in_sheet(content, "<v></v>", "")

    with pytest.raises(DatasetError, match="a formula in cell H3 with no stored result"):
        parse_dataset("assets.xlsx", content)


def test_a_header_of_formulas_that_were_never_calculated_is_refused_as_such() -> None:
    content = xlsx_bytes(FORMULA_ROWS, header=[f'="{name}"' for name in CANONICAL_COLUMNS])

    message = "has 12 formulas with no stored result, the first in cell A1"
    with pytest.raises(DatasetError, match=message):
        parse_dataset("assets.xlsx", content)


@pytest.mark.parametrize("size", [None, "A1", "A1:I2", "A1:C3", "A1:XFD1048576"])
def test_a_sheet_is_read_whole_whatever_size_the_workbook_states(size: str | None) -> None:
    """A workbook may state no size, or a wrong one: a program that writes the rows as they
    come cannot know it at the start, and one that adds rows may leave the old one in place.
    """
    content = with_cached_values(xlsx_bytes(FORMULA_ROWS), FORMULA_RESULTS)
    dataset = parse_dataset("assets.xlsx", content)
    assert dataset.row_numbers == [2, 3]

    assert parse_dataset("assets.xlsx", with_stated_size(content, size)) == dataset


@pytest.mark.parametrize("size", ["A1:BM2", "A1:I2", None])
def test_columns_beyond_the_limit_are_refused_whatever_size_the_workbook_states(
    size: str | None,
) -> None:
    extra = [f"extra_{number}" for number in range(ingest.MAX_COLUMNS + 1 - len(PANEL))]
    content = xlsx_bytes([PANEL], header=[*CANONICAL_COLUMNS, *extra])

    with pytest.raises(DatasetError, match="no more than 64 columns"):
        parse_dataset("assets.xlsx", with_stated_size(content, size))


@pytest.mark.parametrize("size", ["A1:I4", "A1:I3", None])
def test_cells_below_the_last_supported_row_are_refused_whatever_size_the_workbook_states(
    size: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ingest, "MAX_SCANNED_XLSX_ROWS", 3)
    content = xlsx_bytes([PANEL, [None] * len(PANEL), PANEL])

    with pytest.raises(DatasetError, match="beyond the supported 3 source rows"):
        parse_dataset("assets.xlsx", with_stated_size(content, size))


def test_a_sheet_may_reach_the_last_supported_row_and_column(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingest, "MAX_SCANNED_XLSX_ROWS", 4)
    extra = [f"extra_{number}" for number in range(ingest.MAX_COLUMNS - len(PANEL))]
    content = xlsx_bytes([PANEL, [None], MOTOR], header=[*CANONICAL_COLUMNS, *extra])

    dataset = parse_dataset("assets.xlsx", content)

    assert dataset.row_numbers == [2, 4]
    assert dataset.unexpected_columns == extra


@pytest.mark.parametrize("first_row", ["", '<row r="1"/>', '<row r="1"><c r="A1"/></row>'])
def test_a_sheet_with_a_blank_first_row_has_no_header(first_row: str) -> None:
    content = xlsx_bytes([CANONICAL_COLUMNS, PANEL], header=[None])
    content = replace_in_sheet(content, '<row r="1"></row>', first_row)

    with pytest.raises(DatasetError, match="does not contain a header row"):
        parse_dataset("assets.xlsx", content)


def test_a_row_may_end_before_the_last_column() -> None:
    content = xlsx_bytes([PANEL[:2], PANEL[:1]])

    records = parse_dataset("assets.xlsx", content).records

    assert [record["asset_name"] for record in records] == ["Main Panel", None]
    assert [record["status"] for record in records] == [None, None]


def test_a_value_to_the_right_of_the_header_is_refused() -> None:
    with pytest.raises(DatasetError, match="row 3 contains data beyond the header columns"):
        parse_dataset("assets.xlsx", xlsx_bytes([PANEL, [*MOTOR, "a note"]]))


def test_a_stored_result_is_read_from_the_cell_of_its_formula() -> None:
    """Also when a blank row comes before it."""
    rows = [PANEL, [None], FORMULA_ROWS[1]]
    content = with_cached_values(xlsx_bytes(rows), {"G4": "690", "H4": "15"})

    dataset = parse_dataset("assets.xlsx", content)

    assert dataset.row_numbers == [2, 4]
    assert dataset.records[1]["voltage_v"] == 690
    assert dataset.records[1]["power_kw"] == 15


@pytest.mark.parametrize("epoch", [WINDOWS_EPOCH, MAC_EPOCH], ids=["1900", "1904"])
def test_a_date_is_read_by_the_calendar_of_its_workbook(epoch: datetime) -> None:
    workbook = load_workbook(BytesIO(xlsx_bytes([PANEL])))
    workbook.epoch = epoch
    workbook.worksheets[0]["B2"] = datetime(2026, 1, 2)
    output = BytesIO()
    workbook.save(output)

    records = parse_dataset("assets.xlsx", output.getvalue()).records

    assert records[0]["asset_name"] == "2026-01-02T00:00:00"


def test_a_text_is_read_from_the_table_that_cells_share() -> None:
    """Excel keeps texts there. openpyxl, which writes the workbooks of these tests, does not."""
    content = xlsx_bytes([PANEL])
    shared = replace_in_sheet(
        content, 't="inlineStr"><is><t>Main Panel</t></is>', 't="s"><v>1</v>'
    )
    table = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<si><t>Another</t></si><si><t>Main Panel</t></si></sst>"
    )
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
    listed = f'<Override PartName="/xl/sharedStrings.xml" ContentType="{kind}"/></Types>'
    shared = edit_parts(
        shared,
        {
            "xl/sharedStrings.xml": lambda _: table,
            "[Content_Types].xml": lambda types: types.replace("</Types>", listed),
        },
    )

    assert parse_dataset("assets.xlsx", shared) == parse_dataset("assets.xlsx", content)


def test_only_the_first_sheet_is_read() -> None:
    content = xlsx_bytes([PANEL])
    workbook = load_workbook(BytesIO(content))
    workbook.create_sheet("Notes").append(["Checked on site"])
    output = BytesIO()
    workbook.save(output)

    assert parse_dataset("assets.xlsx", output.getvalue()) == parse_dataset("assets.xlsx", content)


@pytest.mark.parametrize("number", [1_048_576, 99_999_999_999])
def test_a_row_without_cells_far_below_the_register_is_no_data(number: int) -> None:
    """A workbook can keep the height of the last row of the grid."""
    content = xlsx_bytes([PANEL])
    dataset = parse_dataset("assets.xlsx", content)

    row = f'<row r="{number}" ht="12.8"/></sheetData>'
    assert parse_dataset("assets.xlsx", replace_in_sheet(content, "</sheetData>", row)) == dataset


def test_a_row_with_cells_far_below_the_register_is_refused() -> None:
    row = '<row r="250001"><c r="A250001"><v>1</v></c></row></sheetData>'
    content = replace_in_sheet(xlsx_bytes([PANEL]), "</sheetData>", row)

    with pytest.raises(DatasetError, match="beyond the supported 250,000 source rows"):
        parse_dataset("assets.xlsx", content)


def test_rows_without_cells_count_towards_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """They take time to read, and a small file can hold many."""
    monkeypatch.setattr(ingest, "MAX_SCANNED_XLSX_ROWS", 4)
    rows = "".join(f'<row r="{number}" ht="12.8"/>' for number in (3, 4, 5))
    content = replace_in_sheet(xlsx_bytes([PANEL]), "</sheetData>", f"{rows}</sheetData>")

    with pytest.raises(DatasetError, match="beyond the supported 4 source rows"):
        parse_dataset("assets.xlsx", content)


def _backwards(sheet_xml: str) -> str:
    """Write the cells of each row from the last column to the first."""

    def turn(row: re.Match[str]) -> str:
        return row[1] + "".join(reversed(re.findall(r"<c .*?</c>", row[2]))) + "</row>"

    return re.sub(r"(<row [^>]*>)(.*?)</row>", turn, sheet_xml)


def test_the_cells_of_a_row_are_read_in_any_order() -> None:
    content = xlsx_bytes([PANEL, MOTOR])
    dataset = parse_dataset("assets.xlsx", content)
    assert parse_dataset("assets.xlsx", edit_sheet(content, _backwards)) == dataset

    with_a_note = edit_sheet(xlsx_bytes([PANEL, [*MOTOR, "a note"]]), _backwards)
    with pytest.raises(DatasetError, match="row 3 contains data beyond the header columns"):
        parse_dataset("assets.xlsx", with_a_note)


def _swap_the_last_rows(sheet_xml: str) -> str:
    second, third = re.findall(r'<row r="[23]">.*?</row>', sheet_xml)
    return sheet_xml.replace(second + third, third + second)


@pytest.mark.parametrize(
    ("row", "edit"),
    [
        (2, _swap_the_last_rows),
        (2, lambda sheet_xml: re.sub(r'(r="[A-I]?)3"', r'\g<1>2"', sheet_xml)),
        (3, lambda sheet_xml: sheet_xml.replace('r="B3"', 'r="A3"')),
        (3, lambda sheet_xml: sheet_xml.replace('r="A3"', 'r="A4"')),
        (0, lambda sheet_xml: sheet_xml.replace('<row r="1">', '<row r="0">')),
    ],
    ids=["a lower row later", "a row twice", "a cell twice", "a cell of another row", "row 0"],
)
def test_a_row_or_a_cell_out_of_place_is_refused(row: int, edit: Callable[[str], str]) -> None:
    """openpyxl would leave out one of the two, or put it where it is not."""
    content = edit_sheet(xlsx_bytes([PANEL, MOTOR]), edit)

    with pytest.raises(DatasetError, match=f"out of place at row {row}[.]"):
        parse_dataset("assets.xlsx", content)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("</sheetData>", "<row"),
        ('r="A2"', 'r="??"'),
        (' t="n"><v>400</v>', ' t="s"><v>99</v>'),
        (' t="n"><v>400</v>', ' t="b"><v>yes</v>'),
        ("<v>400</v>", "<v>NaN</v>"),
    ],
    ids=["XML cut short", "no such cell", "no such text", "no boolean", "no number"],
)
def test_a_sheet_that_cannot_be_read_is_refused(old: str, new: str) -> None:
    """The workbook opens and its sheet does not: openpyxl reads the rows later."""
    content = replace_in_sheet(xlsx_bytes([PANEL]), old, new)

    with pytest.raises(DatasetError, match="could not be read"):
        parse_dataset("assets.xlsx", content)


def test_a_stored_result_that_cannot_be_read_is_refused() -> None:
    content = with_cached_values(xlsx_bytes(FORMULA_ROWS), {**FORMULA_RESULTS, "G3": "NaN"})

    with pytest.raises(DatasetError, match="could not be read"):
        parse_dataset("assets.xlsx", content)


@pytest.mark.parametrize(
    ("stored", "read"),
    [("1e999", "inf"), ("-1e999", "-inf"), ("9" * 400, "9" * 400)],
    ids=["infinity", "minus infinity", "400 digits"],
)
def test_a_number_out_of_range_is_reported_by_the_rules(stored: str, read: object) -> None:
    content = replace_in_sheet(xlsx_bytes([PANEL]), "<v>400</v>", f"<v>{stored}</v>")

    dataset = parse_dataset("assets.xlsx", content)

    assert dataset.records[0]["voltage_v"] == read
    # The database stores the rows as JSON, which has no infinity.
    json.dumps(dataset.records, allow_nan=False)
    findings = validate_dataset(dataset).findings
    assert [(item.rule, item.field) for item in findings] == [("INVALID_NUMBER", "voltage_v")]


def test_a_whole_number_keeps_its_digits() -> None:
    """A float holds about sixteen of them."""
    content = replace_in_sheet(xlsx_bytes([PANEL]), "<v>400</v>", "<v>12345678901234567890</v>")

    records = parse_dataset("assets.xlsx", content).records

    assert records[0]["voltage_v"] == 12345678901234567890


def test_a_duration_in_a_numeric_column_is_reported_by_the_rules() -> None:
    """A cell formatted as [h]:mm holds a duration."""
    content = xlsx_bytes([[*PANEL[:6], timedelta(hours=30), *PANEL[7:]]])

    dataset = parse_dataset("assets.xlsx", content)

    assert dataset.records[0]["voltage_v"] == "1 day, 6:00:00"
    findings = validate_dataset(dataset).findings
    assert [(item.rule, item.field) for item in findings] == [("INVALID_NUMBER", "voltage_v")]


def test_a_logical_cell_is_read_as_excel_shows_it() -> None:
    content = xlsx_bytes([["PNL-A", True, "panel", False, None, None, True, False, "active"]])

    dataset = parse_dataset("assets.xlsx", content)

    record = dataset.records[0]
    assert [record["asset_name"], record["location"]] == ["TRUE", "FALSE"]
    assert [record["voltage_v"], record["power_kw"]] == ["TRUE", "FALSE"]
    findings = validate_dataset(dataset).findings
    assert [(item.rule, item.field) for item in findings] == [
        ("INVALID_NUMBER", "voltage_v"),
        ("INVALID_NUMBER", "power_kw"),
    ]


def test_blank_csv_lines_do_not_shift_source_row_numbers() -> None:
    content = (
        ",".join(CANONICAL_COLUMNS)
        + "\n"
        + "PNL-A,Main Panel,panel,Plant 1,,,400,0,active\n"
        + "\n"
        + "MTR-001,Motor,motor,Plant 1,PNL-A,C-01,400,-1,active\n"
    ).encode()

    dataset = parse_dataset("assets.csv", content)

    assert dataset.row_numbers == [2, 4]
    assert dataset.records[1]["power_kw"] == -1


def test_literal_na_text_is_not_coerced_to_missing() -> None:
    content = (",".join(CANONICAL_COLUMNS) + "\n" + "PNL-A,NA,panel,N/A,,,400,0,active\n").encode()

    dataset = parse_dataset("assets.csv", content)

    assert dataset.records[0]["asset_name"] == "NA"
    assert dataset.records[0]["location"] == "N/A"


def test_exact_duplicate_xlsx_headers_are_rejected() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["asset_tag", "asset_tag"])
    sheet.append(["PNL-A", "PNL-B"])
    output = BytesIO()
    workbook.save(output)

    with pytest.raises(DatasetError, match="Duplicate columns"):
        parse_dataset("assets.xlsx", output.getvalue())


def test_row_limit_is_enforced_before_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingest, "MAX_ROWS", 1)
    content = (
        ",".join(CANONICAL_COLUMNS)
        + "\n"
        + "PNL-A,Panel A,panel,Plant 1,,,400,0,active\n"
        + "PNL-B,Panel B,panel,Plant 1,,,400,0,active\n"
    ).encode()

    with pytest.raises(DatasetError, match="no more than 1 data rows"):
        parse_dataset("assets.csv", content)


def test_xlsx_row_limit_counts_non_empty_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingest, "MAX_ROWS", 1)
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(CANONICAL_COLUMNS)
    sheet.append([None] * len(CANONICAL_COLUMNS))
    sheet.append(["PNL-A", "Main Panel", "panel", "Plant 1", None, None, 400, 0, "active"])
    output = BytesIO()
    workbook.save(output)

    dataset = parse_dataset("sparse.xlsx", output.getvalue())

    assert dataset.row_numbers == [3]
    assert len(dataset.records) == 1


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("assets.txt", b"anything", "Only .csv and .xlsx"),
        ("assets.csv", b"", "empty"),
        ("assets.csv", b"asset_tag\n", "data rows"),
        (
            "assets.csv",
            b"Asset Tag,asset_tag\nA,B\n",
            "Duplicate columns",
        ),
        (
            "assets.csv",
            b"asset_tag,asset_tag\nA,B\n",
            "Duplicate columns",
        ),
    ],
)
def test_malformed_datasets_are_rejected(filename: str, content: bytes, message: str) -> None:
    with pytest.raises(DatasetError, match=message):
        parse_dataset(filename, content)
