"""Read the text of a PDF report back, as a PDF reader does to copy it.

It reads the files that reportlab writes, and only those: a cross-reference
table, one content stream per page, and fonts of at most 256 characters, each
with the map from its codes to Unicode.
"""

from __future__ import annotations

import base64
import re
import zlib
from dataclasses import dataclass
from itertools import pairwise

TOKEN = re.compile(rb"/(\S+) [\d.]+ Tf|\(((?:\\.|[^\\()])*)\) Tj|(T\*)|(ET)", flags=re.DOTALL)
ESCAPE = re.compile(rb"\\([0-7]{1,3}|.)", flags=re.DOTALL)


@dataclass(frozen=True)
class PdfFont:
    name: str
    # The TrueType file inside the PDF, or None for a font the reader has to have.
    file: bytes | None
    characters: dict[int, str]


@dataclass(frozen=True)
class PdfText:
    # For each page, in the order of the page tree, one text for each title,
    # paragraph, table cell and line of the footer, its lines joined by a space.
    pages: list[list[str]]
    # The fonts that the pages name, whether or not a text is set in them.
    fonts: list[PdfFont]

    @property
    def blocks(self) -> list[str]:
        return [block for page in self.pages for block in page]


def _objects(content: bytes) -> dict[int, bytes]:
    start = int(content[content.rindex(b"startxref") :].split()[1])
    table = content[start : content.index(b"trailer", start)]
    offsets = [int(offset) for offset in re.findall(rb"(\d{10}) \d{5} n", table)]
    ends = dict(pairwise([*sorted(offsets), start]))
    return {number: content[at : ends[at]] for number, at in enumerate(offsets, start=1)}


def _stream(entry: bytes) -> bytes:
    head, _, rest = entry.partition(b"stream\n")
    length = re.search(rb"/Length (\d+)", head)
    assert length is not None
    data = rest[: int(length[1])]
    if b"/ASCII85Decode" in head:
        data = base64.a85decode(data.strip().removesuffix(b"~>"))
    return zlib.decompress(data) if b"/FlateDecode" in head else data


def _reference(entry: bytes, key: bytes) -> int | None:
    found = re.search(rb"/" + key + rb" (\d+) 0 R", entry)
    return int(found[1]) if found else None


def _font(objects: dict[int, bytes], number: int) -> PdfFont:
    entry = objects[number]
    name = re.search(rb"/BaseFont /(\S+)", entry)
    assert name is not None
    descriptor = _reference(entry, b"FontDescriptor")
    file = None if descriptor is None else _reference(objects[descriptor], b"FontFile2")
    unicode_map = _reference(entry, b"ToUnicode")
    if unicode_map is None:
        characters = {code: bytes([code]).decode("cp1252", "replace") for code in range(256)}
    else:
        # The codes of a character are UTF-16BE, ISO 32000-1, 9.10.3.
        pairs = re.findall(rb"<([0-9A-F]{2})> <([0-9A-F]+)>\n", _stream(objects[unicode_map]))
        characters = {
            int(code, 16): bytes.fromhex(text.decode()).decode("utf-16-be")
            for code, text in pairs
            if len(text) % 4 == 0
        }
    return PdfFont(
        name=name[1].decode(),
        file=None if file is None else _stream(objects[file]),
        characters=characters,
    )


def _character(escape: re.Match[bytes]) -> bytes:
    value = escape[1]
    if value.isdigit():
        return bytes([int(value, 8)])
    return {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}.get(value, value)


def read_pdf(content: bytes) -> PdfText:
    objects = _objects(content)
    (tree,) = [entry for entry in objects.values() if b"/Type /Pages" in entry]
    kids = re.findall(rb"(\d+) 0 R", tree[tree.index(b"/Kids") : tree.index(b"]")])
    assert kids
    fonts: dict[str, PdfFont] = {}
    pages: list[list[str]] = []
    for page in (objects[int(kid)] for kid in kids):
        blocks: list[str] = []
        pages.append(blocks)
        shared = _reference(page, b"Font")
        assert shared is not None
        for name, number in re.findall(rb"/(\S+) (\d+) 0 R", objects[shared]):
            if name.decode() not in fonts:
                fonts[name.decode()] = _font(objects, int(number))

        contents = _reference(page, b"Contents")
        assert contents is not None
        font: PdfFont | None = None
        text = ""
        for font_name, string, new_line, end in TOKEN.findall(_stream(objects[contents])):
            if font_name:
                font = fonts[font_name.decode()]
            elif new_line:
                text += " "
            elif end:
                blocks.append(" ".join(text.split()))
                text = ""
            else:
                assert font is not None
                codes = ESCAPE.sub(_character, string)
                text += "".join(font.characters.get(code, "\0") for code in codes)
    return PdfText(pages=pages, fonts=list(fonts.values()))
