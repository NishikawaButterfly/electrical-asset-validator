"""The text of the PDF report, read back from the file."""

# ruff: noqa: RUF001 -- letters of other scripts are what these tests are about

from __future__ import annotations

import hashlib
import sys
import tomllib
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from time import sleep
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from electrical_asset_validator.models import ValidationIssue, ValidationRun
from electrical_asset_validator.services.reports import build_excel_report, build_pdf_report

from .conftest import csv_bytes, rows_located_in
from .pdf_reader import read_pdf

BACKEND = Path(__file__).resolve().parents[1]
PACKAGE = BACKEND / "src" / "electrical_asset_validator"
FONTS = PACKAGE / "fonts"
CHAPTER = BACKEND.parent / "docs" / "user-guide" / "14-pdf-report.md"

NOTE = (
    "This PDF cannot show some characters of the register and prints \N{REPLACEMENT CHARACTER} "
    "in their place; the XLSX report preserves the accepted source values."
)
NAMES = {
    "Polish": "Rozdzielnia główna żółta",
    "Czech": "Rozvaděč č. 3 příruční",
    "Romanian": "Stație pompe încălzire",
    "Turkish": "Ana dağıtım ışık şalter",
    "Vietnamese": "Tủ điện tổng",
    "Greek": "Κύριος πίνακας",
    "Russian": "Главный щит",
    "Ukrainian": "Щит освітлення ґанку",
}


def validation(
    *suggestions: str,
    filename: str = "register.csv",
    asset_tag: str = "PNL-A",
    created_at: datetime = datetime(2026, 1, 1, tzinfo=UTC),
    **stored: Any,
) -> ValidationRun:
    """Return a stored run with one finding for each suggestion."""
    return ValidationRun(
        id="0a0b7205-fa0b-44be-b575-9bcb44fb51af",
        filename=filename,
        created_at=created_at,
        quality_score=100,
        total_rows=1,
        valid_rows=1,
        issue_count=len(suggestions),
        returned_issue_count=len(suggestions),
        issues_truncated=False,
        error_count=0,
        warning_count=len(suggestions),
        info_count=0,
        records=[],
        issues=[
            ValidationIssue(
                severity="warning",
                rule="NAMING_NORMALIZATION",
                row_number=number,
                asset_tag=asset_tag,
                field="location",
                message="Remove repeated whitespace from 'location'.",
                suggestion=suggestion,
            )
            for number, suggestion in enumerate(suggestions, start=2)
        ],
        **stored,
    )


def blocks(*suggestions: str, filename: str = "register.csv") -> list[str]:
    return read_pdf(build_pdf_report(validation(*suggestions, filename=filename))).blocks


def test_a_text_that_needs_more_than_a_page_goes_on_over_the_next() -> None:
    """The column of the tag is narrow, so a long one without a space makes a high row."""
    pages = read_pdf(build_pdf_report(validation("Shorten it.", asset_tag="W" * 500))).pages

    tag = [sum(block.count("W") for block in page if set(block) == {"W", " "}) for page in pages]
    assert sum(tag) == 500
    assert sum(letters > 0 for letters in tag) == 2


@pytest.mark.parametrize("findings", [0, 1, 150])
def test_each_page_says_when_the_run_was_made_by_which_version_and_its_number(
    findings: int,
) -> None:
    rooms = [f"Room {number}" for number in range(findings)]
    run = validation(
        *rooms, created_at=datetime(2026, 12, 26, 14, 5, 59, tzinfo=UTC), software_version="0.1.9"
    )

    pages = read_pdf(build_pdf_report(run)).pages

    assert len(pages) > 2 if findings == 150 else len(pages) == 1
    assert [page[-2:] for page in pages] == [
        ["Run at 2026-12-26 14:05 UTC, software version 0.1.9", f"Page {number} of {len(pages)}"]
        for number in range(1, len(pages) + 1)
    ]
    assert [block for page in pages for block in page if block.startswith("Room ")] == rooms


@pytest.mark.parametrize(
    ("errors", "warnings", "decision"),
    [
        (1, 0, "Cannot be accepted: the rules found 1 error."),
        (7, 5, "Cannot be accepted: the rules found 7 errors."),
        (0, 1, "Can be accepted: the rules found no error and 1 warning."),
        (0, 5, "Can be accepted: the rules found no error and 5 warnings."),
        (0, 0, "Can be accepted: the rules found no error and no warning."),
    ],
)
def test_the_pdf_says_first_whether_the_register_can_be_accepted(
    errors: int, warnings: int, decision: str
) -> None:
    run = validation()
    run.error_count, run.warning_count = errors, warnings
    run.quality_score = 99.9

    report = read_pdf(build_pdf_report(run)).blocks

    assert decision in report
    assert report.count(decision) == 1
    # Under the line of the source, and before everything else about the result.
    (source,) = [at for at, block in enumerate(report) if block.startswith("Source: ")]
    assert report.index(decision) == source + 1
    for other in ("Panel types named: not recorded", "Quality score", "99.9", "Findings"):
        assert report.index(other) > report.index(decision), other
    # The list is whole, so nothing is said of a part of it.
    assert [block for block in report if "Errors listed" in block] == []


@pytest.mark.parametrize(
    "created_at",
    [
        # SQLite gives the time back without its zone.
        datetime(2026, 12, 31, 20, 35),
        datetime(2027, 1, 1, 2, 5, tzinfo=timezone(timedelta(hours=5, minutes=30))),
    ],
)
def test_the_time_of_the_run_is_in_utc(created_at: datetime) -> None:
    report = build_pdf_report(validation(created_at=created_at, software_version="0.1.9"))

    assert "Run at 2026-12-31 20:35 UTC, software version 0.1.9" in read_pdf(report).blocks
    assert b"/CreationDate (D:20261231203500+00'00')" in report


def test_a_run_without_a_version_says_that_it_is_not_recorded() -> None:
    run = validation()

    assert "Run at 2026-01-01 00:00 UTC, software version not recorded" in blocks()
    summary = load_workbook(BytesIO(build_excel_report(run)))["Summary"]
    assert ("Software version", "not recorded") in list(summary.values)


def test_the_pdf_of_a_run_does_not_depend_on_when_it_is_exported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = validation("Main panel")
    reports = []
    for moment in (datetime(2026, 1, 2, tzinfo=UTC), datetime(2027, 7, 3, tzinfo=UTC)):
        monkeypatch.setattr("time.time", moment.timestamp)
        reports.append(build_pdf_report(run))

    assert reports[0] == reports[1]


@pytest.mark.anyio
async def test_every_export_names_the_version_that_made_the_run(
    client: AsyncClient, clean_csv: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as earlier:
        earlier.setattr("electrical_asset_validator.api.__version__", "0.1.9", raising=False)
        upload = {"file": ("register.csv", clean_csv, "text/csv")}
        created = (await client.post("/api/v1/validations", files=upload)).json()

    detail = (await client.get(f"/api/v1/validations/{created['id']}")).json()
    (listed,) = (await client.get("/api/v1/validations")).json()
    pdf = await client.get(created["download_urls"]["pdf"])
    xlsx = await client.get(created["download_urls"]["excel"])
    sheet = load_workbook(BytesIO(xlsx.content))["Summary"]
    summary = {metric: value for metric, value in sheet.values}

    stated = [answer.get("software_version") for answer in (created, detail, listed)]
    assert stated == ["0.1.9"] * 3
    assert summary["Software version"] == "0.1.9"
    assert summary["Created at"] == created["created_at"]
    time = datetime.fromisoformat(created["created_at"]).strftime("%Y-%m-%d %H:%M UTC")
    assert f"Run at {time}, software version 0.1.9" in read_pdf(pdf.content).blocks


@pytest.mark.anyio
async def test_names_in_each_script_can_be_read_back_from_the_pdf(client: AsyncClient) -> None:
    rows = rows_located_in([name.replace(" ", "  ", 1) for name in NAMES.values()])
    created = await client.post(
        "/api/v1/validations",
        files={"file": ("Główny щит.csv", csv_bytes(rows), "text/csv")},
    )
    report = await client.get(created.json()["download_urls"]["pdf"])

    text = read_pdf(report.content)

    assert [name for name in NAMES.values() if name not in text.blocks] == []
    assert any(block.startswith("Source: Główny щит.csv ") for block in text.blocks)
    assert NOTE not in text.blocks


@pytest.mark.parametrize("suggestions", [(), ("Главный щит", "配电室")])
def test_every_font_that_the_pdf_names_is_in_the_file(suggestions: tuple[str, ...]) -> None:
    fonts = read_pdf(build_pdf_report(validation(*suggestions))).fonts

    assert {font.name.partition("+")[2] for font in fonts} == {"DejaVuSans", "DejaVuSans-Bold"}
    assert [font.name for font in fonts if not font.file] == []


@pytest.mark.parametrize(
    ("text", "printed"),
    [
        ("Hall 配电室", "Hall \ufffd\ufffd\ufffd"),
        ("Hall のカ", "Hall \ufffd\ufffd"),
        ("Hall 전기실", "Hall \ufffd\ufffd\ufffd"),
        # The font has letters for these two, and they would come out in
        # reverse and, in Arabic, not joined.
        ("Hall לוח", "Hall \ufffd\ufffd\ufffd"),
        ("Hall لوحة ٣", "Hall \ufffd\ufffd\ufffd\ufffd \ufffd"),
        # A sign that Arabic writes around a number.
        ("Hall \u0600 1", "Hall \ufffd 1"),
        ("Hall कमरा", "Hall \ufffd\ufffd\ufffd\ufffd"),
        # The font has the letters and the marks of Lao, not a place for the marks.
        ("Hall ຕູ", "Hall ຕ\ufffd"),
        # The font has this face and this letter, and reportlab writes a wrong
        # Unicode value for a character outside the basic plane.
        ("Hall 😀 𝔸", "Hall \ufffd \ufffd"),
        ("Hall 🏭", "Hall \ufffd"),
        ("Hall\x07 A", "Hall\ufffd A"),
        # Private use: the font gives the code a glyph of its own.
        ("Hall \uf400", "Hall \ufffd"),
    ],
)
def test_text_that_the_pdf_cannot_show_is_marked_and_noted(text: str, printed: str) -> None:
    report = blocks("Main panel", text)

    assert printed in report
    assert report.count(NOTE) == 1


def test_an_asset_tag_is_shown_or_marked_like_any_other_text() -> None:
    shown = read_pdf(build_pdf_report(validation("Main panel", asset_tag="ЩИТ-1"))).blocks
    marked = read_pdf(build_pdf_report(validation("Main panel", asset_tag="配电-1"))).blocks

    assert "ЩИТ-1" in shown
    assert NOTE not in shown
    assert "\ufffd\ufffd-1" in marked
    assert marked.count(NOTE) == 1


def test_a_name_that_the_pdf_cannot_show_stays_in_the_xlsx_report() -> None:
    workbook = load_workbook(BytesIO(build_excel_report(validation("配电室", "لوحة"))))

    assert [workbook["Issues"][f"G{row}"].value for row in (2, 3)] == ["配电室", "لوحة"]


def test_the_note_covers_the_file_name_of_a_clean_register() -> None:
    report = blocks(filename="配电室.csv")

    assert "No issues were found." in report
    assert report.count(NOTE) == 1


@pytest.mark.parametrize(
    ("text", "printed"),
    [
        ("Größe 20 °C ±5 % – 3×16 mm² Ω €", "Größe 20 °C ±5 % – 3×16 mm² Ω €"),
        ("Գլխավոր მთავარი", "Գլխավոր მთავარი"),
        # What only says how the text around it is set has nothing to show.
        ("⚡\ufe0f Room", "⚡ Room"),
        ("Haupt\u00adver\u034fteiler\u200b 1\ufeff", "Hauptverteiler 1"),
        ("Hall\u00a01\u3000A\tB\x85C", "Hall 1 A B C"),
        ("Bad \ufffd byte", "Bad \ufffd byte"),
        # There is no single letter for this vowel with a stress mark, nor for
        # this letter with a stroke.
        ("Гла\u0301вный", "Гла\u0301вный"),
        ("k\u0335 factor", "k\u0335 factor"),
    ],
)
def test_text_that_the_font_covers_gets_no_note(text: str, printed: str) -> None:
    report = blocks(text)

    assert printed in report
    assert NOTE not in report


@pytest.mark.parametrize("name", NAMES.values())
def test_a_letter_and_its_mark_are_drawn_as_one_letter(name: str) -> None:
    decomposed = unicodedata.normalize("NFD", name)
    run = validation(decomposed)

    assert name in read_pdf(build_pdf_report(run)).blocks
    workbook = load_workbook(BytesIO(build_excel_report(run)))
    assert workbook["Issues"]["G2"].value == decomposed
    assert run.issues[0].suggestion == decomposed


def test_a_long_value_is_cut_at_500_letters_and_not_at_500_codes() -> None:
    letters = "é" * 500

    (cell,) = [block for block in blocks(unicodedata.normalize("NFD", letters)) if "ééé" in block]
    assert cell.replace(" ", "") == letters

    (cell,) = [block for block in blocks(letters + "é") if "ééé" in block]
    assert cell.replace(" ", "") == "é" * 499 + "…"


def test_reports_built_at_the_same_time_hold_the_same_glyphs() -> None:
    """The API builds each report in a thread, and the threads share the fonts."""
    runs = [validation(*(name[start:] for name in NAMES.values())) for start in range(4)]
    alone = [[font.file for font in read_pdf(build_pdf_report(run)).fonts] for run in runs]
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        with ThreadPoolExecutor(max_workers=len(runs)) as threads:
            reports = list(threads.map(build_pdf_report, runs * 5))
    finally:
        sys.setswitchinterval(interval)

    assert [[font.file for font in read_pdf(report).fonts] for report in reports] == alone * 5


@pytest.mark.parametrize("name", ["DejaVuSans", "DejaVuSans-Bold"])
def test_one_report_at_a_time_reads_glyphs_from_a_font(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """reportlab reads them from one position in the font file, so two reports
    that read at once get the glyphs of each other, or an error."""
    font = pdfmetrics.getFont(name)
    assert isinstance(font, TTFont)
    face = font.face
    make_subset = face.makeSubset
    reading: list[int] = []
    at_once: list[int] = []

    def slow_subset(subset: list[int]) -> bytes:
        reading.append(1)
        at_once.append(len(reading))
        sleep(0.02)
        reading.pop()
        content: bytes = make_subset(subset)
        return content

    monkeypatch.setattr(face, "makeSubset", slow_subset)
    with ThreadPoolExecutor(max_workers=4) as threads:
        list(threads.map(build_pdf_report, [validation("Główny щит")] * 8))

    assert set(at_once) == {1}


def test_the_fonts_are_the_ones_that_the_package_states() -> None:
    lines = (FONTS / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    stated = {name: digest for digest, name in (line.split() for line in lines)}

    assert stated == {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in FONTS.glob("*.ttf")
    }
    assert stated.keys() == {"DejaVuSans.ttf", "DejaVuSans-Bold.ttf"}
    for name in stated:
        assert "Version 2.37".encode("utf-16-be") in (FONTS / name).read_bytes()
    assert "Bitstream" in (FONTS / "LICENSE").read_text(encoding="utf-8")
    origin = (FONTS / "README.md").read_text(encoding="utf-8")
    assert "dejavu-fonts/dejavu-fonts/releases/download/version_2_37/" in origin


def test_the_wheel_takes_the_fonts_and_their_licence() -> None:
    """setuptools leaves out a file that is not Python unless it is asked for."""
    pyproject = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    (patterns,) = pyproject["tool"]["setuptools"]["package-data"].values()
    taken = {path.name for pattern in patterns for path in PACKAGE.glob(pattern)}

    assert taken == {"DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "LICENSE", "README.md", "SHA256SUMS"}


def test_the_manual_says_which_scripts_the_pdf_shows() -> None:
    chapter = CHAPTER.read_text(encoding="utf-8")
    _, heading, section = chapter.partition("\n## Which scripts it shows\n")
    section = " ".join(section.partition("\n## ")[0].replace("\n>", "\n").split())

    assert heading
    assert "Latin, Greek and Cyrillic" in section
    assert "Chinese" in section
    assert NOTE in section
