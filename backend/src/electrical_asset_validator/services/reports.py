from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from functools import partial
from io import BytesIO
from itertools import chain
from typing import Any, cast
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..models import ComparisonRun, ValidationIssue, ValidationRun
from .finding_value import escaped, missing_value, visible
from .ingest import CANONICAL_COLUMNS
from .pdf_text import BOLD, REGULAR, REPLACEMENT, compose, printed

# XML does not allow these characters, so a workbook cannot hold them.
NOT_IN_A_WORKBOOK = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
HEADER_FILL = PatternFill("solid", fgColor="123B5D")
HEADER_FONT = Font(color="FFFFFF", bold=True)
# Tells what a report says from what a register says.
REMARK_COLOR = "5F6E7A"
REMARK_FONT = Font(color=REMARK_COLOR, italic=True)
MAX_PDF_TEXT_CHARACTERS = 500
PDF_MARGIN = 12 * mm
# reportlab keeps this distance between the margin and the text.
PDF_PADDING = 6
VERSION_NOT_RECORDED = "not recorded"
PANEL_TYPES_LABEL = "Panel types named"
# What a comparison shows for a blank cell, on the page too.
EMPTY = "Empty"
# How much of what two long values have in common is shown before they differ.
PDF_COMMON_CHARACTERS = 50
NO_BREAK_SPACE = "\N{NO-BREAK SPACE}"
PDF_TRUNCATION_NOTE = (
    "Long values are truncated in this PDF for readability; "
    "the XLSX report preserves the accepted source values."
)
PDF_REPLACEMENT_NOTE = (
    f"This PDF cannot show some characters of the register and prints {REPLACEMENT} "
    "in their place; the XLSX report preserves the accepted source values."
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _utc_isoformat(value: datetime) -> str:
    return _utc(value).isoformat().replace("+00:00", "Z")


class _Remark(str):
    """Something that a report says, and not the register."""

    __slots__ = ()


def _excel_cell(sheet: Worksheet, value: Any) -> Any:
    """Return what to append for a value, so that a text stays that text."""
    if not isinstance(value, str):
        return value
    text = NOT_IN_A_WORKBOOK.sub(lambda found: escaped(found[0]), value)
    cell = WriteOnlyCell(sheet, value=text)
    if isinstance(value, _Remark):
        cell.font = REMARK_FONT
    if text.startswith(("=", "+", "-", "@")):
        # Preserve the exact source text while forcing Excel to display it as a
        # literal. Prefixing an apostrophe would exceed Excel's 32,767-character
        # cell limit for the longest accepted value and silently lose data.
        cell.data_type = "s"
        cell.quotePrefix = True
    return cell


def _fill_sheet(sheet: Worksheet, header: Iterable[str], rows: Iterable[Iterable[Any]]) -> None:
    for values in chain([header], rows):
        # Each cell is ready before it goes in. Looking for the row afterwards,
        # with sheet.max_row, goes through every cell of the sheet each time.
        sheet.append([_excel_cell(sheet, value) for value in values])
    _style_sheet(sheet)


def _style_sheet(sheet: Worksheet) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
    # Both report sheets are built from cell A1, so enumerating the columns
    # yields their real positions without reading the stub-optional Cell.column.
    for column_number, column_cells in enumerate(sheet.columns, start=1):
        width = max(len(str(cell.value)) if cell.value is not None else 0 for cell in column_cells)
        sheet.column_dimensions[get_column_letter(column_number)].width = min(
            max(width + 2, 10), 45
        )


def _workbook(
    summary: Iterable[tuple[str, Any]],
    sheets: Iterable[tuple[str, Iterable[str], Iterable[Iterable[Any]]]],
) -> bytes:
    """Return a workbook with a Summary sheet and one for each title, header and rows."""
    workbook = Workbook()
    # The stubs mark .active as optional and possibly read-only; a Workbook
    # created in write mode always starts with one writable worksheet.
    first = cast(Worksheet, workbook.active)
    first.title = "Summary"
    _fill_sheet(first, ["Metric", "Value"], summary)
    for title, header, rows in sheets:
        _fill_sheet(workbook.create_sheet(title), header, rows)

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def _shown(issue: ValidationIssue) -> str:
    return _Remark(missing_value(issue.rule)) if issue.value is None else issue.value


def _panel_types(validation: ValidationRun, shown: Callable[[str], str] = str) -> str:
    """Return the panel types that the register named for itself, as the reports state them.

    `shown` prepares one type for the report, so that a long list loses none.
    """
    if validation.panel_types is None:
        return "not recorded"
    return ", ".join(shown(one) for one in validation.panel_types) or "none"


def _errors_listed(validation: ValidationRun) -> int:
    """Count the errors in the list of the run, which can be cut, and not in its counts."""
    return sum(issue.severity == "error" for issue in validation.issues)


def _count_of(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}" if count else f"no {noun}"


def _decision(validation: ValidationRun) -> str:
    """Say whether the register can be accepted, and what that rests on."""
    errors = _count_of(validation.error_count, "error")
    if validation.can_be_accepted:
        warnings = _count_of(validation.warning_count, "warning")
        decision = f"Can be accepted: the rules found {errors} and {warnings}."
    else:
        decision = f"Cannot be accepted: the rules found {errors}."
    if validation.issues_truncated:
        decision += (
            f" Errors found: {validation.error_count:,}."
            f" Errors listed: {_errors_listed(validation):,}."
        )
    return decision


def build_excel_report(validation: ValidationRun) -> bytes:
    return _workbook(
        [
            ("Validation ID", validation.id),
            ("Source file", validation.filename),
            ("Created at", _utc_isoformat(validation.created_at)),
            ("Can be accepted", validation.can_be_accepted),
            ("Quality score", validation.quality_score),
            ("Total rows", validation.total_rows),
            ("Valid rows", validation.valid_rows),
            ("Issues", validation.issue_count),
            ("Returned issue details", validation.returned_issue_count),
            ("Issue details truncated", validation.issues_truncated),
            ("Errors", validation.error_count),
            ("Errors listed", _errors_listed(validation)),
            ("Warnings", validation.warning_count),
            ("Information", validation.info_count),
            ("Software version", validation.software_version or VERSION_NOT_RECORDED),
            (PANEL_TYPES_LABEL, _panel_types(validation)),
        ],
        [
            (
                "Issues",
                # The value is last, so that the other columns stay where they were.
                [
                    "severity",
                    "rule",
                    "row",
                    "asset_tag",
                    "field",
                    "message",
                    "suggestion",
                    "value",
                ],
                (
                    [
                        issue.severity,
                        issue.rule,
                        issue.row_number,
                        issue.asset_tag,
                        issue.field,
                        issue.message,
                        issue.suggestion,
                        _shown(issue),
                    ]
                    for issue in validation.issues
                ),
            ),
            (
                "Data",
                CANONICAL_COLUMNS,
                (
                    [record.get(column) for column in CANONICAL_COLUMNS]
                    for record in validation.records
                ),
            ),
        ],
    )


class _PdfText:
    """Prepares the texts of one PDF report and records whether it can show them all."""

    def __init__(self) -> None:
        self.complete = True

    def __call__(self, value: Any) -> str:
        if isinstance(value, _Remark):
            return f'<font color="#{REMARK_COLOR}">{escape(value)}</font>'
        text = "" if value is None else compose(str(value))
        if len(text) > MAX_PDF_TEXT_CHARACTERS:
            text = text[: MAX_PDF_TEXT_CHARACTERS - 1] + "…"
        shown = printed(text)
        if shown.count(REPLACEMENT) > text.count(REPLACEMENT):
            self.complete = False
        return escape(shown)

    def exact(self, value: Any) -> str:
        """Prepare a value whose spaces can be what the report is about."""
        # reportlab joins repeated spaces.
        return re.sub(" {2,}", lambda run: " " + NO_BREAK_SPACE * (len(run[0]) - 1), self(value))


class _ReportCanvas(Canvas):
    """A canvas that ends each page with the run and with "Page x of y".

    The number of pages is known after the last one, so each page stays open
    until then.
    """

    def __init__(self, *args: Any, run: ValidationRun | ComparisonRun, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        created_at = _utc(run.created_at)
        version = run.software_version or VERSION_NOT_RECORDED
        self._run = printed(
            compose(f"Run at {created_at:%Y-%m-%d %H:%M} UTC, software version {version}")
        )
        self._open_pages: list[dict[str, Any]] = []
        # reportlab would state the time of the export.
        self.setDateFormatter(lambda *_: f"D:{created_at:%Y%m%d%H%M%S}+00'00'")

    def showPage(self) -> None:
        self._open_pages.append(dict(self.__dict__))
        self._startPage()  # type: ignore[attr-defined]  # The stubs leave it out.

    def save(self) -> None:
        total = len(self._open_pages)
        left = PDF_MARGIN + PDF_PADDING
        right = landscape(A4)[0] - left
        for number, page in enumerate(self._open_pages, start=1):
            self.__dict__.update(page)
            self.setFont(REGULAR.fontName, 7)
            self.drawString(left, 8 * mm, self._run)
            self.drawRightString(right, 8 * mm, f"Page {number} of {total}")
            super().showPage()
        super().save()


class _DetailTable(Table):
    """A table that cuts a row in two only when an empty page is not enough for it."""

    def split(self, availWidth: float, availHeight: float) -> list[Flowable]:
        # reportlab gives this mark to what it moves to the next page because it does not fit.
        self.splitInRow = int(hasattr(self, "_postponed"))
        return super().split(availWidth, availHeight)


class _PdfReport:
    """The parts of a PDF report, one under the other."""

    def __init__(self, run: ValidationRun | ComparisonRun) -> None:
        self._run = run
        self._styles = getSampleStyleSheet()
        for name in ("Title", "Heading2"):
            self._styles[name].fontName = BOLD.fontName
        self._styles["BodyText"].fontName = REGULAR.fontName
        self._styles.add(
            ParagraphStyle(
                "Decision",
                parent=self._styles["BodyText"],
                fontName=BOLD.fontName,
                fontSize=12,
                leading=16,
            )
        )
        self._cell = ParagraphStyle(
            "ReportBody",
            parent=self._styles["BodyText"],
            fontSize=7,
            leading=9,
            alignment=TA_LEFT,
        )
        self._parts: list[Flowable] = []
        self.text = _PdfText()

    def paragraph(self, markup: str, style: str = "BodyText") -> None:
        self._parts.append(Paragraph(markup, self._styles[style]))

    def heading(self, text: str) -> None:
        # Not at the end of a page, away from what it is about.
        self._parts.append(CondPageBreak(30 * mm))
        self.paragraph(text, "Heading2")

    def space(self, millimetres: float) -> None:
        self._parts.append(Spacer(1, millimetres * mm))

    def summary(self, values: dict[str, str]) -> None:
        table = Table([list(values), list(values.values())], repeatRows=1)
        table.setStyle(_table_style())
        self._parts.append(table)

    def details(self, columns: dict[str, int], rows: Iterable[Iterable[str]]) -> None:
        """Add a table with these headings and widths in millimetres, and rows of markup."""
        table = _DetailTable(
            [list(columns), *([Paragraph(cell, self._cell) for cell in row] for row in rows)],
            repeatRows=1,
            colWidths=[width * mm for width in columns.values()],
        )
        table.setStyle(_table_style())
        self._parts.append(table)

    def build(self, title: str) -> bytes:
        output = BytesIO()
        document = SimpleDocTemplate(
            output,
            pagesize=landscape(A4),
            leftMargin=PDF_MARGIN,
            rightMargin=PDF_MARGIN,
            topMargin=PDF_MARGIN,
            bottomMargin=PDF_MARGIN,
            title=title,
            author="Electrical Asset Validator",
            # A page names the font it starts with even when no text is set in it.
            initialFontName=REGULAR.fontName,
            # Keep the time of the export out of the identifier of the file.
            invariant=1,
        )
        if not self.text.complete:
            # Under the title and the line that says what the report is about.
            self._parts.insert(2, Paragraph(PDF_REPLACEMENT_NOTE, self._styles["BodyText"]))
        document.build(self._parts, canvasmaker=partial(_ReportCanvas, run=self._run))
        return output.getvalue()


def build_pdf_report(validation: ValidationRun) -> bytes:
    report = _PdfReport(validation)
    text = report.text
    report.paragraph("Electrical Asset Validation Report", "Title")
    report.paragraph(
        f"Source: {text(validation.filename)} &nbsp;&nbsp; Validation ID: {escape(validation.id)}"
    )
    report.paragraph(_decision(validation), "Decision")
    report.paragraph(f"{PANEL_TYPES_LABEL}: {_panel_types(validation, text)}")
    report.space(5)
    report.summary(
        {
            "Quality score": f"{validation.quality_score:.1f}",
            "Rows": str(validation.total_rows),
            "Valid rows": str(validation.valid_rows),
            "Errors": str(validation.error_count),
            "Warnings": str(validation.warning_count),
            "Information": str(validation.info_count),
        }
    )
    report.space(6)

    report.paragraph("Findings", "Heading2")
    report.paragraph(PDF_TRUNCATION_NOTE)
    report.space(2)
    if validation.issues:
        report.details(
            {
                "Severity": 17,
                "Rule": 36,
                "Row": 12,
                "Asset tag": 24,
                "Field": 24,
                "Value": 35,
                "Message": 86,
                "Suggestion": 34,
            },
            (
                [
                    text(issue.severity),
                    text(issue.rule),
                    text(issue.row_number),
                    text(issue.asset_tag),
                    text(issue.field),
                    text.exact(_shown(issue)),
                    text(issue.message),
                    text(issue.suggestion),
                ]
                for issue in validation.issues
            ),
        )
    else:
        report.paragraph("No issues were found.")
    return report.build(f"Validation report {validation.id}")


def build_comparison_excel_report(comparison: ComparisonRun) -> bytes:
    changes = [
        [asset["asset_tag"], change["field"], change["before"], change["after"]]
        for asset in comparison.changed
        for change in asset["changes"]
    ]
    assets = ["asset_tag", "row"]
    return _workbook(
        [
            ("Comparison ID", comparison.id),
            ("Before file", comparison.before_filename),
            ("After file", comparison.after_filename),
            ("Created at", _utc_isoformat(comparison.created_at)),
            ("Added", comparison.added_count),
            ("Removed", comparison.removed_count),
            ("Changed", comparison.changed_count),
            ("Unchanged", comparison.unchanged_count),
            ("Changed fields", len(changes)),
            ("Software version", comparison.software_version or VERSION_NOT_RECORDED),
        ],
        [
            ("Changed", ["asset_tag", "field", "before", "after"], changes),
            ("Added", assets, ([asset[key] for key in assets] for asset in comparison.added)),
            ("Removed", assets, ([asset[key] for key in assets] for asset in comparison.removed)),
        ],
    )


def _in_common(one: str, other: str) -> int:
    """Count the characters with which both texts start."""
    pairs = enumerate(zip(one, other, strict=False))
    return next((at for at, (a, b) in pairs if a != b), min(len(one), len(other)))


def _both_shown(before: Any, after: Any) -> list[str]:
    """Return both values of a change as a PDF shows them, so that they look different.

    What is invisible is written as its escape. When the values are too long and
    differ only where a cut would hide it, they start shortly before that place.
    """
    values = [
        _Remark(EMPTY) if value is None else visible(str(value)) for value in (before, after)
    ]
    if max(map(len, values)) > MAX_PDF_TEXT_CHARACTERS:
        start = _in_common(*values) - PDF_COMMON_CHARACTERS
        if start + 2 * PDF_COMMON_CHARACTERS > MAX_PDF_TEXT_CHARACTERS:
            return ["…" + value[start:] for value in values]
    return values


def build_comparison_pdf_report(comparison: ComparisonRun) -> bytes:
    report = _PdfReport(comparison)
    text = report.text
    report.paragraph("Electrical Asset Comparison Report", "Title")
    report.paragraph(
        f"Before: {text(comparison.before_filename)} &nbsp;&nbsp; "
        f"After: {text(comparison.after_filename)} &nbsp;&nbsp; "
        f"Comparison ID: {escape(comparison.id)}"
    )
    report.space(5)
    report.summary(
        {
            "Added": str(comparison.added_count),
            "Removed": str(comparison.removed_count),
            "Changed": str(comparison.changed_count),
            "Unchanged": str(comparison.unchanged_count),
        }
    )
    report.space(6)

    report.heading("Changed assets")
    if comparison.changed:
        report.paragraph(PDF_TRUNCATION_NOTE)
        report.space(2)
        report.details(
            {"Asset tag": 40, "Field": 28, "Before": 100, "After": 100},
            (
                [
                    text(asset["asset_tag"]),
                    text(change["field"]),
                    *map(text.exact, _both_shown(change["before"], change["after"])),
                ]
                for asset in comparison.changed
                for change in asset["changes"]
            ),
        )
    else:
        report.paragraph("No asset changed.")
    for change, revision, assets in (
        ("added", "after", comparison.added),
        ("removed", "before", comparison.removed),
    ):
        report.heading(f"{change.capitalize()} assets")
        if assets:
            report.details(
                {"Asset tag": 40, f"Row in the {revision} file": 228},
                ([text(asset["asset_tag"]), text(asset["row"])] for asset in assets),
            )
        else:
            report.paragraph(f"No asset was {change}.")
    return report.build(f"Comparison report {comparison.id}")


def _table_style() -> TableStyle:
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#123B5D")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), BOLD.fontName),
            ("FONTNAME", (0, 1), (-1, -1), REGULAR.fontName),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#B8C4CE")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F5F7")]),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
    )
