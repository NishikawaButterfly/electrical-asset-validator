from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO, StringIO
from math import isfinite
from pathlib import Path
from typing import Any, cast
from zipfile import BadZipFile, ZipFile

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._reader import WorkSheetParser

CANONICAL_COLUMNS = [
    "asset_tag",
    "asset_name",
    "asset_type",
    "location",
    "panel_tag",
    "circuit_ref",
    "voltage_v",
    "power_kw",
    "status",
]
NUMERIC_COLUMNS = {"voltage_v", "power_kw"}

# These limits bound work after the API's compressed upload-size check. They
# protect the synchronous rule engine, database, and JSON response from
# unexpectedly large tabular inputs and highly compressed XLSX workbooks.
MAX_ROWS = 50_000
MAX_COLUMNS = 64
MAX_CELL_CHARACTERS = 32_767
MAX_XLSX_ENTRIES = 2_000
MAX_XLSX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 200
MAX_SCANNED_XLSX_ROWS = 250_000

# openpyxl marks a genuine formula cell with this data type. It is the only
# way to tell =200*2 the calculation from "=200*2" the text somebody typed,
# because both arrive as that same string.
FORMULA_DATA_TYPE = "f"

UNREADABLE_WORKBOOK = "The XLSX workbook could not be read."


class DatasetError(ValueError):
    """Raised when an uploaded register cannot be parsed safely."""


class MappingError(ValueError):
    """Raised when a column mapping cannot be applied to an upload."""


@dataclass(frozen=True)
class Dataset:
    records: list[dict[str, Any]]
    row_numbers: list[int]
    source_columns: list[str]
    present_columns: set[str]
    unexpected_columns: list[str]


def normalize_header(value: object) -> str:
    if value is None:
        return ""
    header = str(value).strip().lower()
    header = re.sub(r"[\s-]+", "_", header)
    return re.sub(r"_+", "_", header)


def clean_scalar(value: Any) -> Any | None:
    if value is None:
        return None
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if hasattr(value, "isoformat") and not isinstance(value, (int, float, bool)):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass
    return value


def _normalize_numeric(value: Any | None) -> Any | None:
    """Return a finite number, or the text of anything else, for the rules to report.

    A record is stored as JSON, which has neither a duration nor an infinity,
    and an XLSX report cannot hold a whole number beyond the range of a float.
    """
    if value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return str(value)
    if not isfinite(parsed):
        return str(value)
    if isinstance(value, int):
        return value
    return int(parsed) if parsed.is_integer() else parsed


def _is_blank_row(row: list[Any] | tuple[Any, ...]) -> bool:
    return all(clean_scalar(value) is None for value in row)


def _check_cell_lengths(rows: list[list[Any]]) -> None:
    for row in rows:
        for value in row:
            if isinstance(value, str) and len(value) > MAX_CELL_CHARACTERS:
                raise DatasetError(
                    "A cell exceeds the maximum supported length of "
                    f"{MAX_CELL_CHARACTERS:,} characters."
                )


def _read_csv(content: bytes) -> tuple[list[Any], list[list[Any]], list[int]]:
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DatasetError("CSV files must use UTF-8 encoding.") from exc

    reader = csv.reader(StringIO(decoded, newline=""), strict=True)
    try:
        header = next(reader)
    except StopIteration as exc:
        raise DatasetError("The uploaded file does not contain a header row.") from exc
    except csv.Error as exc:
        raise DatasetError(f"The CSV header could not be read: {exc}.") from exc

    rows: list[list[Any]] = []
    row_numbers: list[int] = []
    try:
        while True:
            source_row = reader.line_num + 1
            row = next(reader)
            if _is_blank_row(row):
                continue
            if len(row) != len(header):
                raise DatasetError(
                    f"CSV row {source_row} has {len(row)} fields; the header has {len(header)}."
                )
            rows.append(row)
            row_numbers.append(source_row)
            if len(rows) > MAX_ROWS:
                raise DatasetError(f"Files may contain no more than {MAX_ROWS:,} data rows.")
    except StopIteration:
        pass
    except csv.Error as exc:
        raise DatasetError(f"The CSV file could not be read: {exc}.") from exc

    return list(header), rows, row_numbers


def _preflight_xlsx(content: bytes) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
    except BadZipFile as exc:
        raise DatasetError("The XLSX file is not a valid workbook archive.") from exc

    if len(entries) > MAX_XLSX_ENTRIES:
        raise DatasetError(f"XLSX workbooks may contain no more than {MAX_XLSX_ENTRIES:,} files.")
    uncompressed_bytes = sum(entry.file_size for entry in entries)
    compressed_bytes = max(1, sum(entry.compress_size for entry in entries))
    if uncompressed_bytes > MAX_XLSX_UNCOMPRESSED_BYTES:
        raise DatasetError(
            "The expanded XLSX workbook exceeds the "
            f"{MAX_XLSX_UNCOMPRESSED_BYTES // (1024 * 1024)} MB safety limit."
        )
    if (
        uncompressed_bytes > 5 * 1024 * 1024
        and uncompressed_bytes / compressed_bytes > MAX_XLSX_COMPRESSION_RATIO
    ):
        raise DatasetError("The XLSX workbook has an unsafe compression ratio.")


def _load_xlsx(content: bytes, *, data_only: bool) -> Workbook:
    try:
        return load_workbook(
            BytesIO(content),
            read_only=True,
            data_only=data_only,
            keep_links=False,
        )
    except Exception as exc:
        raise DatasetError(UNREADABLE_WORKBOOK) from exc


def _first_sheet_rows(workbook: Workbook) -> Iterator[tuple[int, dict[int, dict[str, Any]]]]:
    """Yield each row of the first worksheet that has cells: its number, and its cells by column.

    openpyxl's own ``iter_rows`` leaves out cells without a word: those beyond
    the size that a workbook may state for a sheet, which can be wrong, and
    those of a row that comes after one with a higher number. So the rows come
    from its parser instead, and a sheet is read whole or refused. Loading a
    workbook does not read its sheets, so a damaged one shows only here.
    """
    book = cast("Any", workbook)
    sheet = book.worksheets[0]
    row_before = 0
    try:
        with sheet._get_source() as source:
            parser = WorkSheetParser(
                source,
                sheet._shared_strings,
                data_only=book.data_only,
                epoch=book.epoch,
                date_formats=book._date_formats,
                timedelta_formats=book._timedelta_formats,
            )
            for count, (source_row, cells) in enumerate(parser.parse(), start=1):
                by_column = {cell["column"]: cell for cell in cells if cell["row"] == source_row}
                if source_row <= row_before or len(by_column) < len(cells):
                    raise DatasetError(
                        "The first XLSX worksheet has a row or a cell out of place at row "
                        f"{source_row}. Open it in Excel or LibreOffice, check that nothing is "
                        "missing, and save it again."
                    )
                row_before = source_row
                # A row can have a height and no cells, also far below the data.
                if count > MAX_SCANNED_XLSX_ROWS or (cells and source_row > MAX_SCANNED_XLSX_ROWS):
                    raise DatasetError(
                        "The first XLSX worksheet extends beyond the supported "
                        f"{MAX_SCANNED_XLSX_ROWS:,} source rows."
                    )
                if max(by_column, default=0) > MAX_COLUMNS:
                    raise DatasetError(f"Files may contain no more than {MAX_COLUMNS} columns.")
                if by_column:
                    yield source_row, by_column
    except DatasetError:
        raise
    except Exception as exc:
        raise DatasetError(UNREADABLE_WORKBOOK) from exc


def _row_values(cells: dict[int, dict[str, Any]]) -> list[Any]:
    """The values of a row from column A to its last cell."""
    values: list[Any] = [None] * max(cells, default=0)
    for column, cell in cells.items():
        values[column - 1] = cell["value"]
    return values


def _formula_positions(source_row: int, cells: dict[int, dict[str, Any]]) -> list[tuple[int, int]]:
    return [
        (source_row, column)
        for column, cell in sorted(cells.items())
        if cell["data_type"] == FORMULA_DATA_TYPE
    ]


def _scan_xlsx(
    content: bytes,
) -> tuple[list[Any], list[list[Any]], list[int], list[tuple[int, int]]]:
    """Read the worksheet as it was written, noting where its formulas are.

    Rows arrive as cells rather than bare values so that a formula can be told
    apart by its data type.
    """
    workbook = _load_xlsx(content, data_only=False)
    try:
        if not workbook.worksheets:
            raise DatasetError("The XLSX workbook does not contain a worksheet.")
        iterator = _first_sheet_rows(workbook)
        first_row, header_cells = next(iterator, (None, {}))
        header_values = _row_values(header_cells)
        while header_values and clean_scalar(header_values[-1]) is None:
            header_values.pop()
        if first_row != 1 or not header_values:
            raise DatasetError("The uploaded file does not contain a header row.")
        width = len(header_values)
        formula_cells = _formula_positions(1, header_cells)

        rows: list[list[Any]] = []
        row_numbers: list[int] = []
        for source_row, cells in iterator:
            row = _row_values(cells)
            if _is_blank_row(row):
                continue
            overflow = row[width:]
            if any(clean_scalar(value) is not None for value in overflow):
                raise DatasetError(
                    f"XLSX row {source_row} contains data beyond the header columns."
                )
            row = row[:width]
            if len(row) < width:
                row.extend([None] * (width - len(row)))
            formula_cells.extend(_formula_positions(source_row, cells))
            rows.append(row)
            row_numbers.append(source_row)
            if len(rows) > MAX_ROWS:
                raise DatasetError(f"Files may contain no more than {MAX_ROWS:,} data rows.")
    finally:
        workbook.close()

    return header_values, rows, row_numbers, formula_cells


def _read_cached_values(
    content: bytes,
    formula_cells: list[tuple[int, int]],
) -> dict[tuple[int, int], Any]:
    """Read the results the spreadsheet application stored for those cells.

    A workbook cannot be read for its formulas and for their results at once,
    so this is a second pass over the same bytes. Only a workbook that holds a
    formula pays for it, and the pass stops at the last row that needs one.
    Both passes go through the same cells, so each one is there again.
    """
    wanted: dict[int, list[int]] = {}
    for source_row, column in formula_cells:
        wanted.setdefault(source_row, []).append(column)

    last_row = max(wanted)

    cached: dict[tuple[int, int], Any] = {}
    workbook = _load_xlsx(content, data_only=True)
    try:
        for source_row, cells in _first_sheet_rows(workbook):
            for column in wanted.get(source_row, ()):
                cached[(source_row, column)] = cells[column]["value"]
            if source_row == last_row:
                break
    finally:
        workbook.close()
    return cached


def _uncalculated_message(uncalculated: list[tuple[int, int]]) -> str:
    source_row, column = uncalculated[0]
    reference = f"{get_column_letter(column)}{source_row}"
    count = len(uncalculated)
    detail = (
        f"a formula in cell {reference} with no stored result"
        if count == 1
        else f"{count:,} formulas with no stored result, the first in cell {reference}"
    )
    return (
        f"The XLSX workbook has {detail}. Open it in Excel or LibreOffice and "
        "save it so the results are stored, or replace the formulas with their "
        "values, then upload it again."
    )


def _resolve_formula_cells(
    content: bytes,
    formula_cells: list[tuple[int, int]],
    targets: dict[int, list[Any]],
) -> None:
    """Put each formula's stored result in its place, or refuse the workbook.

    A workbook no spreadsheet application has ever saved -- one written by
    openpyxl or pandas -- stores no results at all. Reading those cells as
    empty would report a defect on every row that says nothing about the data,
    so the file is refused once instead, as a fact about the upload.
    """
    cached = _read_cached_values(content, formula_cells)
    uncalculated = [position for position in formula_cells if cached[position] is None]
    if uncalculated:
        raise DatasetError(_uncalculated_message(uncalculated))
    for position in formula_cells:
        source_row, column = position
        targets[source_row][column - 1] = cached[position]


def _read_xlsx(content: bytes) -> tuple[list[Any], list[list[Any]], list[int]]:
    _preflight_xlsx(content)
    header_values, rows, row_numbers, formula_cells = _scan_xlsx(content)
    if formula_cells:
        targets = {1: header_values, **dict(zip(row_numbers, rows, strict=True))}
        _resolve_formula_cells(content, formula_cells, targets)
    return header_values, rows, row_numbers


def _build_dataset(
    raw_headers: list[Any],
    rows: list[list[Any]],
    row_numbers: list[int],
    mapping: dict[str, str] | None = None,
) -> Dataset:
    if not raw_headers:
        raise DatasetError("The uploaded file does not contain a header row.")
    if len(raw_headers) > MAX_COLUMNS:
        raise DatasetError(f"Files may contain no more than {MAX_COLUMNS} columns.")
    if not rows:
        raise DatasetError("The uploaded file does not contain any data rows.")

    _check_cell_lengths([raw_headers, *rows])
    source_columns = ["" if value is None else str(value) for value in raw_headers]
    normalized_columns = [normalize_header(column) for column in raw_headers]
    if any(not column for column in normalized_columns):
        raise DatasetError("Column names cannot be blank.")
    duplicates = sorted(
        {column for column in normalized_columns if normalized_columns.count(column) > 1}
    )
    if duplicates:
        joined = ", ".join(duplicates)
        raise DatasetError(f"Duplicate columns after normalization: {joined}.")

    if mapping:
        missing_sources = sorted(set(mapping) - set(normalized_columns))
        if missing_sources:
            joined = ", ".join(missing_sources)
            raise MappingError(f"Mapped source headers are not present in the file: {joined}.")
        normalized_columns = [mapping.get(column, column) for column in normalized_columns]
        mapped_duplicates = sorted(
            {column for column in normalized_columns if normalized_columns.count(column) > 1}
        )
        if mapped_duplicates:
            joined = ", ".join(mapped_duplicates)
            raise MappingError(f"Applying the mapping produces duplicate columns: {joined}.")

    frame = pd.DataFrame(rows, columns=normalized_columns, dtype=object)
    present_columns = set(normalized_columns) & set(CANONICAL_COLUMNS)
    unexpected_columns = [
        column for column in normalized_columns if column not in CANONICAL_COLUMNS
    ]

    records: list[dict[str, Any]] = []
    for raw_record in frame.to_dict(orient="records"):
        record: dict[str, Any] = {}
        for column in CANONICAL_COLUMNS:
            value = clean_scalar(raw_record.get(column))
            if column in NUMERIC_COLUMNS:
                value = _normalize_numeric(value)
            elif value is not None and not isinstance(value, str):
                value = str(value)
            record[column] = value
        records.append(record)

    return Dataset(
        records=records,
        row_numbers=row_numbers,
        source_columns=source_columns,
        present_columns=present_columns,
        unexpected_columns=unexpected_columns,
    )


def parse_column_mapping(raw: str) -> dict[str, str]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MappingError(
            "The column mapping must be a valid JSON object of source headers to canonical fields."
        ) from exc
    if not isinstance(parsed, dict) or not all(
        isinstance(target, str) for target in parsed.values()
    ):
        raise MappingError(
            "The column mapping must be a JSON object of source headers to canonical fields."
        )

    mapping: dict[str, str] = {}
    for source, target in parsed.items():
        normalized_source = normalize_header(source)
        if not normalized_source:
            raise MappingError("Mapped source headers cannot be blank.")
        if target not in CANONICAL_COLUMNS:
            raise MappingError(
                f"'{target}' is not a canonical field. Canonical fields "
                "are: " + ", ".join(CANONICAL_COLUMNS) + "."
            )
        if normalized_source in mapping:
            raise MappingError(
                f"Duplicate mapped source headers after normalization: {normalized_source}."
            )
        mapping[normalized_source] = target

    targets = list(mapping.values())
    duplicate_targets = sorted({target for target in targets if targets.count(target) > 1})
    if duplicate_targets:
        joined = ", ".join(duplicate_targets)
        raise MappingError(f"Multiple source headers map to the same canonical field: {joined}.")
    return mapping


def parse_dataset(
    filename: str,
    content: bytes,
    mapping: dict[str, str] | None = None,
) -> Dataset:
    extension = Path(filename).suffix.lower()
    if extension not in {".csv", ".xlsx"}:
        raise DatasetError("Only .csv and .xlsx files are supported.")
    if not content:
        raise DatasetError("The uploaded file is empty.")

    if extension == ".csv":
        headers, rows, row_numbers = _read_csv(content)
    else:
        headers, rows, row_numbers = _read_xlsx(content)
    return _build_dataset(headers, rows, row_numbers, mapping)
