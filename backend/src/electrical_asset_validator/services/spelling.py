"""Find single values that look like a misspelling of a repeated one."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache

# Together the two limits bound the work of the check, whatever the file holds:
# the time of a comparison depends on the lengths alone.
MAX_COMPARISONS = 250_000
MAX_COMPARED_CHARACTERS = 128
MIN_SIMILARITY = 0.88

# 12, -1, 2.14 and 3-07 are numbers. The hyphen of "Room-1" belongs to the word.
NUMBER = re.compile(r"(?:(?<!\S)[-+])?\d+(?:[-.,/]\d+)*")

RepeatedValues = Mapping[tuple[str, int], Sequence[str]]


def wording(value: str) -> tuple[str, ...]:
    """Return the text around the numbers of a value.

    A value too long to be compared is returned whole. Its wording is not
    needed, and splitting a cell of 32,767 characters takes time.
    """
    if len(value) > MAX_COMPARED_CHARACTERS:
        return (value,)
    return tuple(NUMBER.split(value))


def index_repeated_values(values: Iterable[str]) -> RepeatedValues:
    """Group values by first letter and length, by which candidates are looked up."""
    index: dict[tuple[str, int], list[str]] = defaultdict(list)
    for value in values:
        index[value[0], len(value)].append(value)
    return dict(index)


def character_positions(value: str) -> dict[str, int]:
    """Return, for each character, an integer with a bit set at each of its positions."""
    positions: dict[str, int] = defaultdict(int)
    for index, character in enumerate(value):
        positions[character] |= 1 << index
    return dict(positions)


def shared_characters(positions: Mapping[str, int], length: int, other: str) -> int:
    """Return how many characters two values share in the same order.

    This is the length of their longest common subsequence. A zero bit in
    ``row`` marks each position of the first value where that length grows, so
    one step per character of the other value updates a whole row of the usual
    table (Hyyrö, 2004).
    """
    full = (1 << length) - 1
    row = full
    for character in other:
        matches = row & positions.get(character, 0)
        row = ((row + matches) | (row - matches)) & full
    return length - row.bit_count()


def similarity(shared: int, length: int, other_length: int) -> float:
    """Return the part of the characters of two values that they share, from 0 to 1."""
    return 2.0 * shared / (length + other_length)


@cache
def close_lengths(length: int) -> tuple[int, ...]:
    """Return the lengths a value may have to be close to one of the given length."""
    return tuple(
        other
        for other in range(1, 2 * length)
        if similarity(min(length, other), length, other) >= MIN_SIMILARITY
    )


@dataclass
class SpellingCheck:
    """Compare single values with repeated ones, within one limit for a whole file."""

    comparisons: int = 0
    unchecked_values: int = 0

    def closest(self, value: str, repeated: RepeatedValues) -> str | None:
        """Return the repeated value that a single one resembles, if there is one.

        A value is compared with every repeated value it could resemble or, when
        a limit does not allow it, with none of them.
        """
        length = len(value)
        if length > MAX_COMPARED_CHARACTERS:
            self.unchecked_values += 1
            return None
        lengths = [other for other in close_lengths(length) if (value[0], other) in repeated]
        groups = [repeated[value[0], other] for other in lengths]
        needed = sum(len(group) for group in groups)
        if (
            max(lengths, default=0) > MAX_COMPARED_CHARACTERS
            or self.comparisons + needed > MAX_COMPARISONS
        ):
            self.unchecked_values += 1
            return None
        self.comparisons += needed
        positions = character_positions(value)
        best, closest = max(
            (
                (
                    similarity(
                        shared_characters(positions, length, candidate), length, len(candidate)
                    ),
                    candidate,
                )
                for group in groups
                for candidate in group
            ),
            default=(0.0, None),
        )
        return closest if best >= MIN_SIMILARITY else None

    def unchecked_message(self) -> str:
        """Say how many values were not checked, and the limits that stopped the check."""
        count = self.unchecked_values
        return (
            f"{count:,} {'value was' if count == 1 else 'values were'} not checked for typos. "
            f"The check makes at most {MAX_COMPARISONS:,} comparisons, on values of up to "
            f"{MAX_COMPARED_CHARACTERS} characters."
        )
