"""What may be saved as a column mapping, and under which name."""

from __future__ import annotations

import json
import unicodedata
from typing import Any

from .ingest import MappingError, check_column_mapping

MAX_NAME_CHARACTERS = 100
# name_key makes up to three characters of one.
MAX_KEY_CHARACTERS = 3 * MAX_NAME_CHARACTERS
# For each owner. Without tokens anyone may save, so there is an end to it.
MAX_SAVED_MAPPINGS = 50
# Control characters, line and paragraph separators, and halves of a surrogate
# pair, which are no text and cannot be sent back.
REFUSED_CATEGORIES = {"Cc", "Zl", "Zp", "Cs"}


def check_name(raw: Any) -> str:
    """Return the name without the space around it, or refuse it."""
    name = raw.strip() if isinstance(raw, str) else ""
    if not 1 <= len(name) <= MAX_NAME_CHARACTERS:
        raise MappingError(
            f"The name of a mapping must have 1 to {MAX_NAME_CHARACTERS} characters."
        )
    if any(unicodedata.category(character) in REFUSED_CATEGORIES for character in name):
        raise MappingError(
            "The name of a mapping cannot contain a control character or a line break."
        )
    return name


def name_key(name: str) -> str:
    """Return what two spellings of one name have in common.

    It is made here and not by the database, because PostgreSQL and SQLite
    lower the case of letters outside ASCII differently.
    """
    return unicodedata.normalize("NFC", name.casefold())


def check_saved_columns(columns: Any) -> dict[str, str]:
    """Refuse what an upload would refuse as its mapping, and return the rest as it was sent."""
    try:
        json.dumps(columns, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise MappingError("The column mapping must be valid Unicode text.") from exc
    if not check_column_mapping(columns):
        raise MappingError("A saved mapping must map at least one column.")
    checked: dict[str, str] = columns
    return checked
