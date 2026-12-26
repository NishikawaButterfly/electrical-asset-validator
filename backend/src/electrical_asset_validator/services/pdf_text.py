"""The fonts of the PDF report, and what it prints for a text.

reportlab gives each character the glyph that the font's table of characters
names, one after the other from left to right. It does not reorder, join or
place glyphs, so having the glyph is not enough for every script.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache
from pathlib import Path
from threading import Lock

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfdoc import PDFDocument
from reportlab.pdfbase.ttfonts import TTFont

FONTS = Path(__file__).resolve().parents[1] / "fonts"
REPLACEMENT = "\N{REPLACEMENT CHARACTER}"

COMBINING_GRAPHEME_JOINER = "\N{COMBINING GRAPHEME JOINER}"
LAST_OF_BASIC_PLANE = 0xFFFF
# The bidirectional classes of the text that runs from right to left: Hebrew
# and others, Arabic and others, and the digits used with Arabic.
RIGHT_TO_LEFT = {"R", "AL", "AN"}
# Canonical combining classes. The marks that Latin, Greek and Cyrillic share
# have class 1, over the letter, or one from 200 up, above or below it. A mark
# below 200 belongs to one script, which has rules of its own to place it.
OVERLAY = 1
FIRST_SHARED_CLASS = 200


class SharedFont(TTFont):
    """A font that reports built at the same time can share.

    reportlab keeps the characters of each document apart. Writing them out
    moves one reading position in the font file, so that takes turns.
    """

    def __init__(self, name: str) -> None:
        super().__init__(name, str(FONTS / f"{name}.ttf"))
        self._turn = Lock()

    def addObjects(self, doc: PDFDocument) -> None:
        with self._turn:
            super().addObjects(doc)


REGULAR = SharedFont("DejaVuSans")
BOLD = SharedFont("DejaVuSans-Bold")
pdfmetrics.registerFont(REGULAR)
pdfmetrics.registerFont(BOLD)


def _is_invisible(character: str) -> bool:
    """Tell whether a character only says how the text around it is set.

    The signs that Arabic writes around a number are format characters too,
    and are visible.
    """
    if unicodedata.category(character) == "Cf":
        return unicodedata.bidirectional(character) != "AN"
    name = unicodedata.name(character, "")
    return name.startswith("VARIATION SELECTOR") or character == COMBINING_GRAPHEME_JOINER


def _can_be_set(character: str) -> bool:
    # reportlab writes a wrong Unicode value for a character outside the
    # basic plane, so a reader could not search for it or copy it.
    if ord(character) > LAST_OF_BASIC_PLANE or ord(character) not in REGULAR.face.charToGlyph:
        return False
    category = unicodedata.category(character)
    if category.startswith("M"):
        combining = unicodedata.combining(character)
        return combining == OVERLAY or combining >= FIRST_SHARED_CLASS
    # A private use character means what its author says, not what the font has.
    return category != "Co" and unicodedata.bidirectional(character) not in RIGHT_TO_LEFT


@lru_cache(maxsize=4096)
def _printed_character(character: str) -> str:
    if character.isspace():
        return " "
    if _is_invisible(character):
        return ""
    return character if _can_be_set(character) else REPLACEMENT


def compose(text: str) -> str:
    """Join each letter with the marks written after it, Unicode form NFC."""
    return unicodedata.normalize("NFC", text)


def printed(text: str) -> str:
    """Return a composed text with REPLACEMENT for what the PDF cannot show."""
    if text.isascii() and text.isprintable():
        return text
    return "".join(map(_printed_character, text))
