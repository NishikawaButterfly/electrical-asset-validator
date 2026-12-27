from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import partial
from io import BytesIO
from typing import Any, cast
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell import Cell, WriteOnlyCell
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
    Flowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..models import ValidationIssue, ValidationRun
from .finding_value import escaped, missing_value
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
NO_BREAK_SPACE = "\N{NO-BREAK SPACE}"
PDF_REPLACEMENT_NOTE = (
    f"This PDF cannot show some characters of the register and prints {REPLACEMENT} "
    "in their place; the XLSX report preserves the accepted source values."
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _utc_isoformat(value: datetime) -> str:
    return _utc(value).isoformat().replace("+00:00", "Z")


def _text_cell(sheet: Worksheet, text: str) -> Cell:
    """Return a cell that shows this text, whatever it starts with."""
    text = NOT_IN_A_WORKBOOK.sub(lambda found: escaped(found[0]), text)
    cell = WriteOnlyCell(sheet, value=text)
    if text.startswith(("=", "+", "-", "@")):
        # Preserve the exact source text while forcing Excel to display it as a
        # literal. Prefixing an apostrophe would exceed Excel's 32,767-character
        # cell limit for the longest accepted value and silently lose data.
        cell.data_type = "s"
        cell.quotePrefix = True
    return cell


def _remark_cell(sheet: Worksheet, remark: str) -> Cell:
    """Return a cell with something that the report says, and not the register."""
    cell = _text_cell(sheet, remark)
    cell.font = REMARK_FONT
    return cell


def _append_excel_row(sheet: Worksheet, values: Iterable[Any]) -> None:
    # Each cell is ready before it goes in. Looking for the row afterwards, with
    # sheet.max_row, goes through every cell of the sheet each time.
    sheet.append(
        [_text_cell(sheet, value) if isinstance(value, str) else value for value in values]
    )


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


def build_excel_report(validation: ValidationRun) -> bytes:
    workbook = Workbook()
    # The stubs mark .active as optional and possibly read-only; a Workbook
    # created in write mode always starts with one writable worksheet.
    summary = cast(Worksheet, workbook.active)
    summary.title = "Summary"
    _append_excel_row(summary, ["Metric", "Value"])
    for label, value in (
        ("Validation ID", validation.id),
        ("Source file", validation.filename),
        ("Created at", _utc_isoformat(validation.created_at)),
        ("Quality score", validation.quality_score),
        ("Total rows", validation.total_rows),
        ("Valid rows", validation.valid_rows),
        ("Issues", validation.issue_count),
        ("Returned issue details", validation.returned_issue_count),
        ("Issue details truncated", validation.issues_truncated),
        ("Errors", validation.error_count),
        ("Warnings", validation.warning_count),
        ("Information", validation.info_count),
        ("Software version", validation.software_version or VERSION_NOT_RECORDED),
    ):
        _append_excel_row(summary, [label, value])
    _style_sheet(summary)

    issues = workbook.create_sheet("Issues")
    # The value is last, so that the other columns stay where they were.
    _append_excel_row(
        issues,
        ["severity", "rule", "row", "asset_tag", "field", "message", "suggestion", "value"],
    )
    for issue in validation.issues:
        _append_excel_row(
            issues,
            [
                issue.severity,
                issue.rule,
                issue.row_number,
                issue.asset_tag,
                issue.field,
                issue.message,
                issue.suggestion,
                _remark_cell(issues, missing_value(issue.rule))
                if issue.value is None
                else issue.value,
            ],
        )
    _style_sheet(issues)

    data = workbook.create_sheet("Data")
    _append_excel_row(data, CANONICAL_COLUMNS)
    for record in validation.records:
        _append_excel_row(
            data,
            [record.get(column) for column in CANONICAL_COLUMNS],
        )
    _style_sheet(data)

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


class _PdfText:
    """Prepares the texts of one PDF report and records whether it can show them all."""

    def __init__(self) -> None:
        self.complete = True

    def __call__(self, value: Any) -> str:
        text = "" if value is None else compose(str(value))
        if len(text) > MAX_PDF_TEXT_CHARACTERS:
            text = text[: MAX_PDF_TEXT_CHARACTERS - 1] + "…"
        shown = printed(text)
        if shown.count(REPLACEMENT) > text.count(REPLACEMENT):
            self.complete = False
        return escape(shown)


def _pdf_value(issue: ValidationIssue, pdf_text: _PdfText) -> str:
    if issue.value is None:
        return f'<font color="#{REMARK_COLOR}">{missing_value(issue.rule)}</font>'
    # reportlab joins repeated spaces, which can be what the finding is about.
    return re.sub(
        " {2,}", lambda run: " " + NO_BREAK_SPACE * (len(run[0]) - 1), pdf_text(issue.value)
    )


class _ReportCanvas(Canvas):
    """A canvas that ends each page with the run and with "Page x of y".

    The number of pages is known after the last one, so each page stays open
    until then.
    """

    def __init__(self, *args: Any, validation: ValidationRun, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        created_at = _utc(validation.created_at)
        version = validation.software_version or VERSION_NOT_RECORDED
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


class _FindingsTable(Table):
    """A table that cuts a row in two only when an empty page is not enough for it."""

    def split(self, availWidth: float, availHeight: float) -> list[Flowable]:
        # reportlab gives this mark to what it moves to the next page because it does not fit.
        self.splitInRow = int(hasattr(self, "_postponed"))
        return super().split(availWidth, availHeight)


def build_pdf_report(validation: ValidationRun) -> bytes:
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=PDF_MARGIN,
        rightMargin=PDF_MARGIN,
        topMargin=PDF_MARGIN,
        bottomMargin=PDF_MARGIN,
        title=f"Validation report {validation.id}",
        author="Electrical Asset Validator",
        # A page names the font it starts with even when no text is set in it.
        initialFontName=REGULAR.fontName,
        # Keep the time of the export out of the identifier of the file.
        invariant=1,
    )
    styles = getSampleStyleSheet()
    for name in ("Title", "Heading2"):
        styles[name].fontName = BOLD.fontName
    styles["BodyText"].fontName = REGULAR.fontName
    body = ParagraphStyle(
        "ReportBody",
        parent=styles["BodyText"],
        fontSize=7,
        leading=9,
        alignment=TA_LEFT,
    )
    pdf_text = _PdfText()
    story: list[Any] = [
        Paragraph("Electrical Asset Validation Report", styles["Title"]),
        Paragraph(
            f"Source: {pdf_text(validation.filename)} &nbsp;&nbsp; "
            f"Validation ID: {escape(validation.id)}",
            styles["BodyText"],
        ),
    ]
    after_source = len(story)
    story.append(Spacer(1, 5 * mm))

    summary_data = [
        ["Quality score", "Rows", "Valid rows", "Errors", "Warnings", "Information"],
        [
            f"{validation.quality_score:.1f}",
            str(validation.total_rows),
            str(validation.valid_rows),
            str(validation.error_count),
            str(validation.warning_count),
            str(validation.info_count),
        ],
    ]
    summary_table = Table(summary_data, repeatRows=1)
    summary_table.setStyle(_table_style())
    story.extend([summary_table, Spacer(1, 6 * mm)])

    story.append(Paragraph("Findings", styles["Heading2"]))
    story.append(
        Paragraph(
            "Long values are truncated in this PDF for readability; "
            "the XLSX report preserves the accepted source values.",
            styles["BodyText"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    if validation.issues:
        issue_data: list[list[Any]] = [
            ["Severity", "Rule", "Row", "Asset tag", "Field", "Value", "Message", "Suggestion"]
        ]
        for issue in validation.issues:
            issue_data.append(
                [
                    Paragraph(pdf_text(issue.severity), body),
                    Paragraph(pdf_text(issue.rule), body),
                    Paragraph(pdf_text(issue.row_number), body),
                    Paragraph(pdf_text(issue.asset_tag), body),
                    Paragraph(pdf_text(issue.field), body),
                    Paragraph(_pdf_value(issue, pdf_text), body),
                    Paragraph(pdf_text(issue.message), body),
                    Paragraph(pdf_text(issue.suggestion), body),
                ]
            )
        issue_table = _FindingsTable(
            issue_data,
            repeatRows=1,
            colWidths=[width * mm for width in (17, 36, 12, 24, 24, 35, 86, 34)],
        )
        issue_table.setStyle(_table_style())
        story.append(issue_table)
    else:
        story.append(Paragraph("No issues were found.", styles["BodyText"]))

    if not pdf_text.complete:
        story.insert(after_source, Paragraph(PDF_REPLACEMENT_NOTE, styles["BodyText"]))

    document.build(story, canvasmaker=partial(_ReportCanvas, validation=validation))
    return output.getvalue()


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
