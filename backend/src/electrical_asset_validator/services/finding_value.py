"""The value that a finding shows, and what is shown when it has none."""

from __future__ import annotations

MAX_VALUE_CHARACTERS = 200
NO_VALUE = "no value"
VALUE_NOT_RECORDED = "not recorded"
# A finding of these rules can be without a value: it is about a value that is
# missing, about the whole file, or about a panel type that cannot be named. A
# finding of another rule without a value belongs to a run made before the
# value was stored. The page has the same list in IssueTable.tsx.
RULES_WITHOUT_VALUE = frozenset(
    {
        "MISSING_COLUMN",
        "REQUIRED_FIELD",
        "MISSING_PANEL_REFERENCE",
        "MISSING_CIRCUIT_REFERENCE",
        "UNNAMED_PANEL_TYPE",
        "TYPO_CHECK_INCOMPLETE",
        "FINDING_LIMIT_REACHED",
    }
)


def escaped(character: str) -> str:
    """Return the escape of a character in a Python string, such as \\x07."""
    return character.encode("unicode_escape").decode("ascii")


def visible(text: str) -> str:
    """Return a text with the escape of each character that would not be seen in it.

    Those are the ones that Python does not count as printable: the control and
    format characters, and every space but the common one.
    """
    return "".join(
        character if character.isprintable() else escaped(character) for character in text
    )


def shown_value(value: str | None) -> str | None:
    """Return a value as a finding stores it, short and with nothing invisible in it.

    A character that Python does not count as printable is written as its
    escape. Those are the control and format characters, and every space but
    the common one.
    """
    if value is None:
        return None
    # No character takes less than one, so the rest cannot be shown.
    start = value[: MAX_VALUE_CHARACTERS + 1]
    parts = [character if character.isprintable() else escaped(character) for character in start]
    text = "".join(parts)
    if len(text) <= MAX_VALUE_CHARACTERS:
        return text
    while len(text) >= MAX_VALUE_CHARACTERS:
        text = text.removesuffix(parts.pop())
    return text + "…"


def missing_value(rule: str) -> str:
    """Return what the reports say for a finding that has no value."""
    return NO_VALUE if rule in RULES_WITHOUT_VALUE else VALUE_NOT_RECORDED
