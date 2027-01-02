"""The page in a real browser, in each of its languages.

The other tests read the files of the page. These open it: the application serves the built
page on a port of this machine, as the single-container image does, Chromium loads it, and an
uncaught error or a console error that a test did not provoke fails the test.

Two kinds of test are here. The first kind asks for a language file as it is served, so it
fails for a language whose file is missing. The second kind answers the request for a language
file with a pseudo language, the English sentences between two marks. A text of the page that
is neither between the marks nor data did not come from a language file.

The page has to be built first, with ``VITE_PUBLIC_DEMO=true``, so that the notice of the
public demo is one of the views. The tests are marked ``browser`` and left out of the default
run: they need the Chromium that ``playwright install`` downloads. Run them with
``pytest -m browser``.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import threading
import time
import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
import uvicorn

from electrical_asset_validator.config import Settings
from electrical_asset_validator.main import create_app

# Set by the CI job that exists to run this module. Without it, a missing browser or a page
# that is not built skips the module. With it, both fail, because that job must not pass
# without running anything.
REQUIRE_BROWSER = os.environ.get("PAGE_BROWSER_REQUIRED") == "1"
# The folder that takes a picture of each view in each language, for a person to look at. CI
# sets it and uploads the folder. Without it the pictures go to a folder that pytest removes.
SCREENSHOTS = os.environ.get("PAGE_SCREENSHOTS")

try:
    from playwright.sync_api import (
        Browser,
        ConsoleMessage,
        Error,
        Page,
        Response,
        Route,
        sync_playwright,
    )
except ImportError:
    if REQUIRE_BROWSER:
        raise
    raise unittest.SkipTest(
        "playwright is not installed; install the 'browser' group to run the page in a browser"
    ) from None

pytestmark = pytest.mark.browser

REPOSITORY = Path(__file__).resolve().parents[2]
BUILT_PAGE = REPOSITORY / "frontend" / "dist"
LOCALES = REPOSITORY / "frontend" / "src" / "locales"
SAMPLES = REPOSITORY / "sample-data"
REGISTERS = Path(__file__).resolve().parent / "registers"

if not (BUILT_PAGE / "index.html").is_file():
    if REQUIRE_BROWSER:
        raise RuntimeError(f"The page is not built: {BUILT_PAGE} has no index.html.")
    raise unittest.SkipTest("the page is not built; run npm run build in frontend first")

# The languages of the selector in its order, each with its own name and its direction.
LANGUAGES = {
    "en": ("English", "ltr"),
    "es": ("Español", "ltr"),
    "zh-Hans": ("简体中文", "ltr"),
    "ar": ("العربية", "rtl"),
    "de": ("Deutsch", "ltr"),
    "hi": ("हिन्दी", "ltr"),
    "th": ("ไทย", "ltr"),
    "pl": ("Polski", "ltr"),
    "fr": ("Français", "ltr"),
    "ru": ("Русский", "ltr"),
    "ja": ("日本語", "ltr"),
}
CODES = list(LANGUAGES)
OTHERS = [code for code in CODES if code != "en"]
STORAGE_KEY = "eav_language"
# The address of a language file of the built page: its code, and the mark of the build.
LANGUAGE_FILE = re.compile(r"/assets/(" + "|".join(map(re.escape, OTHERS)) + r")(-[\w-]+)?\.json$")

WIDE = {"width": 1280, "height": 900}
NARROW = {"width": 375, "height": 800}
# The narrowest window that the page is laid out for.
NARROWEST = {"width": 320, "height": 800}
# Where the outcome of a run in the list of the runs stands below its file, and beside it from the
# next pixel on.
STACKED = 720
# The widths at which the list of the runs is measured: the windows above, and both sides of each
# width at which its layout changes.
RECENT_WIDTHS = [320, 375, 520, 521, STACKED, STACKED + 1, 1280]
TIMEOUT_MS = 10_000
# The server of these tests keeps runs for this long and takes a megabyte for a file.
RETENTION_MINUTES = 30
MAX_UPLOAD_MB = 1
# What the second server of these tests asks for, which answers only with a token.
API_TOKEN = secrets.token_urlsafe(16)
# A type that reads as a panel and is not known as one, and more types than a run may name.
UNNAMED_TYPE = "busbar section"
TOO_MANY_TYPES = [f"type {number}" for number in range(1, 22)]

# A register for each look of the decision, and the entry of its wording: one with errors, one
# with a warning and no error, and one without a finding.
DECISIONS = {
    "error": (SAMPLES / "invalid-register.csv", "result.decision.no"),
    "warning": (REGISTERS / "warnings-only.csv", "result.decision.yes"),
    "success": (REGISTERS / "no-finding.csv", "result.decision.yes"),
}

OPEN, CLOSE = "\u27e6", "\u27e7"
PLACEHOLDER = re.compile(r"\{[A-Za-z][A-Za-z0-9]*\}")
# A count on the page: the digits 0 to 9 and the separators of a language, alone in its direction
# where the page reads from right to left.
COUNT = r"\u2068?[0-9][0-9.,'\u00a0\u202f ]*\u2069?"
# The letters that an entry with values needs besides them to be told from a text of another
# language: "{first}, {rest}" has none, and "{header} as {field}" has two.
MIN_LETTERS = 4
# Units that are the same in every language.
SYMBOLS = {"B", "KB", "MB", "UTC"}
# The columns of a register, which are identifiers.
FIELDS = {
    "asset_tag",
    "asset_name",
    "asset_type",
    "location",
    "panel_tag",
    "circuit_ref",
    "voltage_v",
    "power_kw",
    "status",
}
MAPPING_NAME = "Site survey (rev 2)"
# A register whose headers the server does not know, and the column each one is.
ODD_HEADERS = {
    "Tag": "asset_tag",
    "Asset description": "asset_name",
    "Kind": "asset_type",
    "Room": "location",
    "Fed from": "panel_tag",
    "Circuit": "circuit_ref",
    "Voltage (V)": "voltage_v",
    "Power (kW)": "power_kw",
}
# What the browser writes when the server refuses a request that a test sent to be refused.
REFUSED = re.compile(
    r"Failed to load resource: the server responded with a status of (400|401|409|413|422)\b"
)
# The views that a walk through the page has to pass.
VIEWS = [
    "start",
    "refusal-of-the-page",
    "refusal-of-the-server",
    "column-mapping",
    "saved-mappings",
    "mapping-delete-question",
    "mapping-replace-question",
    "validation-result",
    "findings-filtered",
    "findings-unmatched",
    "panel-type-offered",
    "panel-type-named",
    "panel-types-refused",
    "no-findings",
    "comparison-form",
    "comparison-mapping",
    "comparison-mapping-applied",
    "comparison",
    "recent-runs",
    "reopened-run",
    "token-panel",
    "recent-runs-unavailable",
    "token-mapping",
]

# Every text of the document in its order, and every attribute that a reader sees or hears.
# The description of the document is left out: it stays in English in the file of the page.
COLLECT = """
() => {
  const pieces = [];
  const name = (element) =>
    `<${element.tagName.toLowerCase()}${element.id ? "#" + element.id : ""}>`;
  const add = (where, text, kind) => {
    const value = (text || "").replace(/\\s+/g, " ").trim();
    if (value) {
      pieces.push({ where, text: value, kind });
    }
  };
  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const parent = node.parentElement;
    if (!parent || parent.closest("script, style, noscript")) {
      continue;
    }
    let kind = "own";
    if (parent.closest("#language-select")) {
      kind = "language";
    } else if (parent.closest("time")) {
      kind = "date";
    } else if (parent.closest('[dir="auto"], bdi, code')) {
      kind = "received";
    }
    add(`text of ${name(parent)}`, node.nodeValue, kind);
  }
  const attributes = [
    "title", "aria-label", "aria-valuetext", "aria-description", "alt", "placeholder", "label",
  ];
  for (const element of document.querySelectorAll("*")) {
    for (const attribute of attributes) {
      if (element.hasAttribute(attribute)) {
        add(`${attribute} of ${name(element)}`, element.getAttribute(attribute), "attribute");
      }
    }
  }
  add("title of the document", document.title, "attribute");
  return pieces;
}
"""

# Each element that is drawn and reaches past an edge of the window. A table scrolls in its own
# frame.
OVERFLOW = """
() => {
  const width = document.documentElement.clientWidth;
  const past = [];
  for (const element of document.body.querySelectorAll("*")) {
    if (element.closest(".table-scroll, svg, .sr-only, [hidden]")) {
      continue;
    }
    const box = element.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) {
      continue;
    }
    if (box.left < -1 || box.right > width + 1) {
      past.push(`${element.tagName.toLowerCase()}#${element.id}.${element.className}`);
    }
  }
  return { past, scroll: document.documentElement.scrollWidth, client: width };
}
"""

# Each element that reaches past an edge of the box it is drawn in, in the result above its
# findings and in the list of the runs, and each box of them that is wider than the window. What
# is in an element that cuts its text on purpose, as the list does with a long name, is left out.
LEAVES_ITS_BOX = """
() => {
  const width = document.documentElement.clientWidth;
  const name = (element) => `${element.tagName.toLowerCase()}.${element.getAttribute("class")}`;
  const cuts = (element) => getComputedStyle(element).overflowX !== "visible";
  const isCut = (element, box) => {
    for (let above = element.parentElement; above !== box; above = above.parentElement) {
      if (cuts(above)) {
        return true;
      }
    }
    return false;
  };
  // What an element writes itself can be wider than the element.
  const written = (element) =>
    [...element.childNodes]
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .map((node) => {
        const range = document.createRange();
        range.selectNode(node);
        return range.getBoundingClientRect();
      });
  const past = [];
  const boxes = ".result-overview, .decision, .score-card, .metric-card, .recent-item";
  for (const box of document.querySelectorAll(boxes)) {
    const frame = box.getBoundingClientRect();
    if (frame.left < -1 || frame.right > width + 1) {
      past.push(`${name(box)}: wider than the window`);
    }
    for (const element of box.querySelectorAll("*")) {
      if (element.parentElement.closest("svg, .sr-only") || isCut(element, box)) {
        continue;
      }
      const texts = cuts(element) ? [] : written(element);
      for (const drawn of [element.getBoundingClientRect(), ...texts]) {
        if (drawn.width === 0 || drawn.height === 0) {
          continue;
        }
        if (
          drawn.left < frame.left - 1 ||
          drawn.right > frame.right + 1 ||
          drawn.top < frame.top - 1 ||
          drawn.bottom > frame.bottom + 1
        ) {
          past.push(`${name(element)} in ${name(box)}: ${element.textContent}`);
          break;
        }
      }
    }
  }
  return past;
}
"""

# The heading of each panel with its text and its icon, and each run of the list: its name, the
# parts of its outcome, and what stands at its end, which is the arrow or the sign that the run
# is being opened. A start and an end are counted from the edge of the window where a line begins,
# which is the right one in Arabic.
RECENT_RUNS = """
() => {
  const width = document.documentElement.clientWidth;
  const turned = document.documentElement.dir === "rtl";
  const placed = (box) => ({
    start: turned ? width - box.right : box.left,
    end: turned ? width - box.left : box.right,
    top: box.top,
    bottom: box.bottom,
  });
  const place = (element) => placed(element.getBoundingClientRect());
  const written = (element) => {
    const range = document.createRange();
    range.selectNodeContents(element);
    return range;
  };
  // The room of an element inside its padding.
  const room = (element) => {
    const style = getComputedStyle(element);
    const box = place(element);
    return {
      ...box,
      start: box.start + parseFloat(style.paddingInlineStart),
      end: box.end - parseFloat(style.paddingInlineEnd),
    };
  };
  const heading = (header) => ({
    room: room(header),
    block: place(header.firstElementChild),
    text: placed(written(header.querySelector("h2")).getBoundingClientRect()),
  });
  const recent = document.querySelector(".recent-header");
  const others = [...document.querySelectorAll(".panel__header")].filter(
    (header) => header !== recent && header.querySelector("h2")
  );
  return {
    heading: { ...heading(recent), icon: place(recent.querySelector("svg")) },
    others: others.map(heading),
    runs: [...document.querySelectorAll(".recent-item")].map((run) => {
      const name = run.querySelector("strong");
      const outcome = run.querySelector(".recent-item__meta");
      const sign = outcome.lastElementChild;
      const lines = [...written(name).getClientRects()].map((line) => Math.round(line.top));
      return {
        room: room(run),
        name: place(name),
        lines: new Set(lines).size,
        outcome: room(outcome),
        gap: parseFloat(getComputedStyle(outcome).columnGap),
        parts: [...outcome.children]
          .filter((part) => part !== sign)
          .map((part) => ({ ...place(part), text: part.textContent })),
        sign: place(sign),
        points: getComputedStyle(sign).transform,
      };
    }),
  };
}
"""

# Each flex or grid container that holds a sentence in parts. It gives every part a box of its
# own, side by side or one below the other, so the sentence does not read as one. An icon or a
# count next to one text is no such part.
TORN = """
() => {
  const boxes = ["flex", "inline-flex", "grid", "inline-grid"];
  const torn = [];
  for (const element of document.querySelectorAll("*")) {
    if (!boxes.includes(getComputedStyle(element).display)) {
      continue;
    }
    const texts = [...element.childNodes].filter(
      (node) => node.nodeType === Node.TEXT_NODE && /[\\p{L}\\p{N}]/u.test(node.data)
    );
    // A name or a received text, which has an element of its own to keep its direction.
    const names = [...element.children].filter((child) => child.matches('bdi, [dir="auto"]'));
    if (texts.length > 1 || (texts.length === 1 && names.length > 0)) {
      const name = `${element.tagName.toLowerCase()}#${element.id}.${element.className}`;
      torn.push(`${name}: ${element.textContent}`);
    }
  }
  return torn;
}
"""

# How wide the placeholder of a field is in the font of the field, and the room inside it.
PLACEHOLDER_ROOM = """
(selector) => {
  const field = document.querySelector(selector);
  const style = getComputedStyle(field);
  const text = document.createElement("span");
  text.textContent = field.placeholder;
  text.style.cssText = "position: absolute; visibility: hidden; white-space: pre";
  text.style.font = style.font;
  text.style.letterSpacing = style.letterSpacing;
  field.parentElement.append(text);
  const needed = text.getBoundingClientRect().width;
  text.remove();
  return {
    text: field.placeholder,
    needed,
    room: field.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight),
  };
}
"""

STYLE = """
(selector) => {
  const element = document.querySelector(selector);
  const style = getComputedStyle(element);
  return {
    transform: style.textTransform,
    spacing: style.letterSpacing === "normal" ? 0 : parseFloat(style.letterSpacing),
    leading: parseFloat(style.lineHeight) / parseFloat(style.fontSize),
    align: style.textAlign,
    direction: style.direction,
    italic: style.fontStyle,
    family: style.fontFamily,
    matrix: style.transform,
  };
}
"""

# Where the browser draws each character of the text of an element, from its first to its last.
DRAWN = """
(selector) => {
  const element = document.querySelector(selector);
  const node = [...element.childNodes].find((child) => child.nodeType === Node.TEXT_NODE);
  const places = [];
  for (let index = 0; index < node.length; index += 1) {
    if (node.data[index].trim() === "") {
      continue;
    }
    const range = document.createRange();
    range.setStart(node, index);
    range.setEnd(node, index + 1);
    places.push(Math.round(range.getBoundingClientRect().left * 10) / 10);
  }
  return { text: node.data, places };
}
"""

# How wide the filter of the findings is and how wide its longest text asks it to be, and how
# wide the score is and the white of the ring around it.
ROOM = """
() => {
  const filter = document.querySelector(".select-field select");
  const free = filter.cloneNode(true);
  free.style.cssText = "position: absolute; width: max-content";
  filter.parentElement.append(free);
  const needed = free.getBoundingClientRect().width;
  free.remove();
  const ring = document.querySelector(".score-ring");
  return {
    filter: filter.getBoundingClientRect().width,
    needed,
    score: ring.querySelector("div").getBoundingClientRect().width,
    ring: parseFloat(getComputedStyle(ring, "::before").width),
  };
}
"""

# Every text that the page draws, from its first moment on.
WATCH_TEXT = """
window.__drawn = [];
new MutationObserver((records) => {
  for (const record of records) {
    for (const node of record.addedNodes) {
      window.__drawn.push(node.textContent || "");
    }
    if (record.type === "characterData") {
      window.__drawn.push(record.target.data || "");
    }
  }
}).observe(document, { childList: true, subtree: true, characterData: true });
"""


# --------------------------------------------------------------------------------------------
# The application on a port, a browser, and files to upload
# --------------------------------------------------------------------------------------------


@contextmanager
def serving(folder: Path, api_tokens: list[str]) -> Iterator[str]:
    """Serve the application and the built page on a free port of this machine, in a thread."""
    database = (folder / "page.db").as_posix()
    application = create_app(
        Settings(
            api_tokens=api_tokens,
            database_url=f"sqlite:///{database}",
            demo_retention_minutes=RETENTION_MINUTES,
            docs_enabled=False,
            max_upload_mb=MAX_UPLOAD_MB,
            static_dir=str(BUILT_PAGE),
        )
    )
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = int(listener.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config(application, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("The server stopped before it served.")
        if time.monotonic() > deadline:
            raise RuntimeError("The server did not start in 20 seconds.")
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=20)
        listener.close()


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """An open server, as the public demo is."""
    with serving(tmp_path_factory.mktemp("database"), []) as address:
        yield address


@pytest.fixture(scope="module")
def guarded_site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A server that answers only with a token."""
    with serving(tmp_path_factory.mktemp("guarded"), [API_TOKEN]) as address:
        yield address


@pytest.fixture(scope="module")
def chromium() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            yield browser
        finally:
            browser.close()


def sentences(code: str) -> dict[str, str]:
    """The language file of the repository, which the build puts into the page."""
    found: dict[str, str] = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    return found


@pytest.fixture(scope="module")
def english() -> dict[str, str]:
    return sentences("en")


@dataclass(frozen=True)
class Files:
    """Files for the page to take."""

    text: Path
    large: Path
    odd: Path
    odd_revised: Path
    register: Path
    unnamed: Path
    before: Path
    after: Path

    def names(self) -> set[str]:
        return {path.name for path in vars(self).values()}


@pytest.fixture(scope="module")
def files(tmp_path_factory: pytest.TempPathFactory) -> Files:
    folder = tmp_path_factory.mktemp("uploads")
    text = folder / "notes.txt"
    text.write_text("Not a register.\n", encoding="utf-8")
    # One byte more than a megabyte and a half: the server reads the file and refuses it.
    large = folder / "large register.csv"
    header = ",".join(sorted(FIELDS))
    row = "PNL-0001,Main panel,panel,Plant room,,,400,0,active\n"
    body = header + "\n" + row * (MAX_UPLOAD_MB * 1024 * 1024 // len(row) + 2)
    large.write_text(body, encoding="utf-8")
    odd = folder / "survey (rev 2).csv"
    odd.write_text(
        ",".join([*ODD_HEADERS, "Status"])
        + "\nPNL-1,Main panel,panel,Room 1,,,400,0,active"
        + "\nMTR-1,Pump motor,motor,Room 1,PNL-1,C-01,400,7.5,active\n",
        encoding="utf-8",
    )
    # The next revision of it, where one of the headers is a known one.
    odd_revised = folder / "survey (rev 3).csv"
    odd_revised.write_text(
        odd.read_text(encoding="utf-8").replace("Room,", "location,", 1), encoding="utf-8"
    )
    # A register that feeds a motor from an asset whose type is no known panel.
    unnamed = folder / "register with a busbar.csv"
    unnamed.write_text(
        "asset_tag,asset_name,asset_type,location,panel_tag,circuit_ref,voltage_v,power_kw,status"
        f"\nBRD-1,Main board,{UNNAMED_TYPE},Room 1,,,400,0,active"
        "\nMTR-1,Pump motor,motor,Room 1,BRD-1,C-01,400,7.5,active\n",
        encoding="utf-8",
    )
    # The sample with findings, and four columns that are no part of a register, so that it
    # has a finding of each severity and more findings than one page of the table shows.
    sample = (SAMPLES / "invalid-register.csv").read_text(encoding="utf-8").splitlines()
    extra = ["notes", "owner", "survey", "photo"]
    lines = [",".join([sample[0], *extra])] + [line + "," * len(extra) for line in sample[1:]]
    register = folder / "register with findings.csv"
    register.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return Files(
        text=text,
        large=large,
        odd=odd,
        odd_revised=odd_revised,
        register=register,
        unnamed=unnamed,
        before=SAMPLES / "revision-a.csv",
        after=SAMPLES / "revision-b.csv",
    )


def strings_of(value: Any) -> set[str]:
    """Every text in an answer of the server, a name of a key included."""
    if isinstance(value, str):
        return {value} if value.strip() else set()
    if isinstance(value, dict):
        found = {str(key) for key in value}
        for item in value.values():
            found |= strings_of(item)
        return found
    if isinstance(value, list):
        found = set()
        for item in value:
            found |= strings_of(item)
        return found
    return set()


@dataclass
class Screen:
    """A page, and what the browser reported about it."""

    page: Page
    complaints: list[str] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    responses: list[Response] = field(default_factory=list)
    faults: dict[str, Callable[[Route], None]] = field(default_factory=dict)
    # A language whose file is not answered until the test answers it, and its request.
    hold: str | None = None
    held: list[Route] = field(default_factory=list)
    read: int = 0
    known: set[str] = field(default_factory=set)

    def refused(self) -> list[str]:
        """The status of each refusal that the browser reported."""
        found = [REFUSED.search(complaint) for complaint in self.complaints]
        return [match.group(1) for match in found if match]

    def assert_quiet(self) -> None:
        """Nothing was reported but the refusals that a test asked the server for."""
        other = [complaint for complaint in self.complaints if not REFUSED.search(complaint)]
        assert other == [], f"The browser reported: {other}"

    def asked_for(self, code: str) -> int:
        found = [LANGUAGE_FILE.search(urlsplit(address).path) for address in self.requests]
        return len([match for match in found if match and match.group(1) == code])

    def answered(self) -> set[str]:
        """Every text that the server has answered to this page so far."""
        for response in self.responses[self.read :]:
            self.read += 1
            if "/api/" not in response.url:
                continue
            try:
                self.known |= strings_of(response.json())
            except (Error, ValueError):
                continue
        return self.known


@contextmanager
def opened(
    browser: Browser,
    *,
    viewport: dict[str, int] | None = None,
    locale: str = "en-US",
    stored: str | None = None,
    pseudo: dict[str, str] | None = None,
) -> Iterator[Screen]:
    """A page in a new context. With ``pseudo``, every language but English is the pseudo one."""
    context = browser.new_context(viewport=viewport or WIDE, locale=locale)
    context.set_default_timeout(TIMEOUT_MS)
    try:
        context.add_init_script(WATCH_TEXT)
        if stored is not None:
            context.add_init_script(
                f"window.localStorage.setItem({json.dumps(STORAGE_KEY)}, {json.dumps(stored)});"
            )
        page = context.new_page()
        screen = Screen(page=page)

        def uncaught(error: Error) -> None:
            screen.complaints.append(f"{error.name}: {error.message}")

        def logged(message: ConsoleMessage) -> None:
            if message.type == "error":
                screen.complaints.append(message.text)

        page.on("pageerror", uncaught)
        page.on("console", logged)
        page.on("request", lambda request: screen.requests.append(request.url))
        page.on("response", screen.responses.append)
        body = None if pseudo is None else json.dumps(pseudo, ensure_ascii=False)

        def answer(route: Route) -> None:
            match = LANGUAGE_FILE.search(urlsplit(route.request.url).path)
            code = match.group(1) if match else ""
            if code in screen.faults:
                screen.faults[code](route)
            elif code == screen.hold and not screen.held:
                screen.held.append(route)
            elif body is not None:
                route.fulfill(status=200, content_type="application/json", body=body)
            else:
                route.continue_()

        page.route(LANGUAGE_FILE, answer)
        yield screen
    finally:
        context.close()


def marked(english: dict[str, str]) -> dict[str, str]:
    return {key: f"{OPEN}{value}{CLOSE}" for key, value in english.items()}


def in_marks(text: str) -> str:
    return f"{OPEN}{text}{CLOSE}"


def load(screen: Screen, address: str) -> None:
    """Open the address and wait until the page is drawn and has asked the server."""
    page = screen.page
    page.goto(address, wait_until="load")
    page.wait_for_selector("#workspace-title")
    # Asked once and at once, so that a page without the selector fails here and not at a wait.
    assert page.locator("#language-select").count() == 1, "The page has no language selector."
    page.wait_for_selector(".recent-loading", state="detached")
    page.wait_for_selector(".demo-notice")


def language_of(page: Page) -> tuple[str, str]:
    lang: str = page.evaluate("document.documentElement.lang")
    direction: str = page.evaluate("document.documentElement.dir")
    return lang, direction


def wait_for_language(page: Page, code: str) -> None:
    page.wait_for_selector(f'html[lang="{code}"]', state="attached")


def stored_choice(page: Page) -> str | None:
    found: str | None = page.evaluate(f"window.localStorage.getItem({json.dumps(STORAGE_KEY)})")
    return found


def without_focus(page: Page) -> None:
    page.evaluate("document.activeElement && document.activeElement.blur()")


def validate(page: Page, file: Path) -> None:
    page.set_input_files("#validation-file", str(file))
    page.wait_for_selector(".selected-file")
    page.click("#validate-panel button[type=submit]")
    page.wait_for_selector("#validation-results-title")
    page.wait_for_selector("#issues-title")


def walk(screen: Screen, files: Files, at: Callable[[str], None]) -> None:
    """Go through the views of an open server in ``VIEWS``, and call ``at`` with the name of
    each one. ``walk_token`` has the rest."""
    page = screen.page
    at("start")
    walk_refusals(page, files, at)
    walk_mapping(page, files, at)
    walk_findings(page, files, at)
    walk_panel_types(page, files, at)
    validate(page, files.before)
    page.wait_for_selector(".issues-panel .table-empty")
    at("no-findings")
    walk_comparison_mapping(page, files, at)
    walk_comparison(page, files, at)
    walk_recent_runs(page, at)


def walk_refusals(page: Page, files: Files, at: Callable[[str], None]) -> None:
    # The page refuses a file that is no register.
    page.set_input_files("#validation-file", str(files.text))
    page.wait_for_selector(".inline-alert--error")
    at("refusal-of-the-page")
    page.click(".inline-alert--error .icon-button")
    page.wait_for_selector(".inline-alert--error", state="detached")

    # The server refuses a file that is too large.
    page.set_input_files("#validation-file", str(files.large))
    page.wait_for_selector(".selected-file")
    page.click("#validate-panel button[type=submit]")
    page.wait_for_selector(".inline-alert--error")
    at("refusal-of-the-server")
    page.click(".inline-alert--error .icon-button")
    page.wait_for_selector(".inline-alert--error", state="detached")


def walk_mapping(page: Page, files: Files, at: Callable[[str], None]) -> None:
    # A file whose headers the server does not know: each one is given its column by hand,
    # and the choice is saved under a name.
    page.set_input_files("#validation-file", str(files.odd))
    page.wait_for_selector("#mapping-title")
    page.wait_for_selector("#mapping-select-7")
    at("column-mapping")
    for index, column in enumerate(ODD_HEADERS.values()):
        page.select_option(f"#mapping-select-{index}", column)
    page.fill("#saved-mapping-name", MAPPING_NAME)
    page.click("#saved-mapping-name + button")
    page.wait_for_selector("#saved-mapping-select")
    at("saved-mappings")

    # The page asks before it deletes the mapping, and before it replaces it.
    page.click("#saved-mapping-select ~ button >> nth=1")
    page.wait_for_selector(".saved-mapping__question")
    at("mapping-delete-question")
    page.click(".saved-mapping__question button >> nth=1")
    page.wait_for_selector(".saved-mapping__question", state="detached")
    page.fill("#saved-mapping-name", MAPPING_NAME)
    page.click("#saved-mapping-name + button")
    page.wait_for_selector(".saved-mapping__question")
    at("mapping-replace-question")
    page.click(".saved-mapping__question button >> nth=1")
    page.wait_for_selector(".saved-mapping__question", state="detached")


def walk_findings(page: Page, files: Files, at: Callable[[str], None]) -> None:
    # A register with findings of each severity, then the filter and the search of the table.
    page.set_input_files("#validation-file", str(files.register))
    page.wait_for_selector("#mapping-title", state="detached")
    page.click("#validate-panel button[type=submit]")
    page.wait_for_selector("#validation-results-title")
    page.wait_for_selector("#issues-title")
    for severity in ("error", "warning", "info"):
        page.select_option(".select-field select", severity)
        assert page.locator(f".severity-badge--{severity}").count() > 0, severity
    page.select_option(".select-field select", "all")
    at("validation-result")
    page.select_option(".select-field select", "warning")
    page.fill(".search-field input", "panel")
    at("findings-filtered")
    page.fill(".search-field input", "no finding has this text")
    page.wait_for_selector(".issues-panel .table-empty")
    at("findings-unmatched")


def walk_panel_types(page: Page, files: Files, at: Callable[[str], None]) -> None:
    # A finding offers to name a type as a panel type, and the run is made again with it.
    validate(page, files.unnamed)
    page.wait_for_selector(".panel-type-action")
    at("panel-type-offered")
    page.click(".panel-type-action")
    page.wait_for_selector(".panel-type-action", state="detached")
    page.wait_for_selector("#validation-results-title")
    assert page.input_value("#panel-types") == UNNAMED_TYPE
    at("panel-type-named")

    # The server refuses more types than it takes.
    page.fill("#panel-types", "\n".join(TOO_MANY_TYPES))
    page.click("#validate-panel button[type=submit]")
    page.wait_for_selector("#panel-types-error")
    at("panel-types-refused")


def walk_comparison_mapping(page: Page, files: Files, at: Callable[[str], None]) -> None:
    # The form before a run, then two files whose headers need a column. One header is in the
    # first file alone, so its row says which file it is of.
    page.click("#compare-tab")
    page.wait_for_selector("#before-file", state="attached")
    at("comparison-form")
    page.set_input_files("#before-file", str(files.odd))
    page.set_input_files("#after-file", str(files.odd_revised))
    page.wait_for_selector("#mapping-select-7")
    page.wait_for_function("document.querySelectorAll('.mapping-row label > span').length === 1")
    page.wait_for_selector("#saved-mapping-select")
    at("comparison-mapping")
    page.click("#saved-mapping-select ~ button >> nth=0")
    page.wait_for_selector("#saved-mapping-source")
    at("comparison-mapping-applied")


def walk_comparison(page: Page, files: Files, at: Callable[[str], None]) -> None:
    # Two revisions of a register, and each list of what changed between them.
    page.set_input_files("#before-file", str(files.before))
    page.set_input_files("#after-file", str(files.after))
    page.wait_for_selector("#mapping-title", state="detached")
    page.click("#compare-panel button[type=submit]")
    page.wait_for_selector("#comparison-results-title")
    at("comparison")
    tabs: list[str] = page.evaluate(
        "[...document.querySelectorAll('[id^=change-tab-]')].map((tab) => tab.id)"
    )
    for tab in tabs[1:]:
        page.click(f"#{tab}")
        at("comparison-" + tab.removeprefix("change-tab-"))


def walk_recent_runs(page: Page, at: Callable[[str], None]) -> None:
    # The runs of this session, and one of them opened again.
    page.wait_for_selector(".recent-item >> nth=1")
    page.locator(".recent-panel").scroll_into_view_if_needed()
    at("recent-runs")
    page.locator(".recent-item").last.click()
    page.wait_for_selector("#validation-results-title")
    page.wait_for_selector(".recent-item .mini-spinner", state="detached")
    at("reopened-run")


def walk_token(
    screen: Screen, guarded: str, code: str, files: Files, at: Callable[[str], None]
) -> None:
    """Go through the views of a server that asks for a token."""
    # The browser drops the answers of a page that it leaves, so they are read before that.
    screen.answered()
    load(screen, f"{guarded}/?lang={code}")
    page = screen.page
    page.wait_for_selector("#api-token")
    at("token-panel")

    # The list of the runs cannot be read with another token.
    page.fill("#api-token", "another token")
    page.click(".token-panel button")
    page.wait_for_selector(".recent-loading", state="detached")
    at("recent-runs-unavailable")

    page.fill("#api-token", API_TOKEN)
    with page.expect_response(lambda answer: answer.url.endswith("/comparisons") and answer.ok):
        page.click(".token-panel button")
    page.set_input_files("#validation-file", str(files.odd))
    page.wait_for_selector("#mapping-select-7")
    at("token-mapping")


def is_data(token: str, answered: set[str]) -> bool:
    if not any(character.isalpha() for character in token):
        return True
    return token in SYMBOLS or token in FIELDS or token in answered


def unmarked(pieces: list[dict[str, str]], answered: set[str]) -> list[str]:
    """The texts that are neither between the marks nor data, each with its place."""
    wrong = []
    depth = 0
    for piece in pieces:
        if piece["kind"] in ("language", "date"):
            continue
        if piece["kind"] == "attribute":
            # The attributes come after the texts, and each one is a sentence of its own.
            assert depth == 0, f"A mark stays open before {piece['where']}."
        inside = depth > 0
        outside = []
        for character in piece["text"]:
            if character == OPEN:
                depth += 1
            elif character == CLOSE:
                depth -= 1
                assert depth >= 0, f"A mark closes too often in {piece['where']}."
            elif depth == 0:
                outside.append(character)
        if piece["kind"] == "attribute":
            assert depth == 0, f"A mark stays open in {piece['where']}."
        rest = "".join(outside).strip()
        if not inside and rest in answered:
            continue
        for known in sorted(answered, key=len, reverse=True):
            if len(known) > 3 and known in rest:
                rest = rest.replace(known, " ")
        tokens = [token.strip(".,;:()'\"") for token in rest.split()]
        if not all(is_data(token, answered) for token in tokens if token):
            wrong.append(f"{piece['where']}: {piece['text']}")
    assert depth == 0, "A mark stays open at the end of the document."
    return wrong


def left_in_english(
    pieces: list[dict[str, str]], english: dict[str, str], language: dict[str, str]
) -> list[str]:
    """The texts that read as an English sentence that the language writes in another way."""
    patterns = []
    for key, value in english.items():
        # A language without this plural form writes the count with its form for the rest.
        if language.get(key, language.get(f"{key.split('#')[0]}#other", value)) == value:
            continue
        parts = PLACEHOLDER.split(value)
        # An entry that is little more than its values, such as "{first}, {rest}", reads the
        # same in any language: a text with a comma would pass for it.
        letters = sum(character.isalpha() for character in "".join(parts))
        if len(parts) > 1 and letters < MIN_LETTERS:
            continue
        # A count is a number: "16 en total" is Spanish, and not the English "{count} total".
        values = [COUNT if name == "{count}" else ".+" for name in PLACEHOLDER.findall(value)]
        patterns.append(
            re.compile(
                re.escape(parts[0])
                + "".join(
                    filled + re.escape(part)
                    for filled, part in zip(values, parts[1:], strict=True)
                )
            )
        )
        # A sentence that holds elements is drawn in parts, one text for each.
        patterns.extend(
            re.compile(re.escape(part.strip()))
            for part in parts[1:] + parts[:1]
            if len(parts) > 1 and len(part.split()) > 3
        )
    return [
        f"{piece['where']}: {piece['text']}"
        for piece in pieces
        if piece["kind"] in ("own", "attribute")
        and any(pattern.fullmatch(piece["text"]) for pattern in patterns)
    ]


@dataclass
class Walked:
    """What a walk through the page left: for each view its texts, its width, the sentences that
    its layout tears apart, and a picture."""

    pieces: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    overflow: dict[str, dict[str, Any]] = field(default_factory=dict)
    torn: dict[str, list[str]] = field(default_factory=dict)
    pictures: dict[str, Path] = field(default_factory=dict)
    answered: set[str] = field(default_factory=set)
    complaints: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)


@pytest.fixture(scope="module")
def pictures(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder that takes the pictures, which has a folder for each language."""
    return Path(SCREENSHOTS) if SCREENSHOTS else tmp_path_factory.mktemp("pictures")


def keep_picture(page: Page, selector: str, target: Path) -> None:
    """Keep a picture of one part of the page for a person to look at."""
    target.parent.mkdir(parents=True, exist_ok=True)
    without_focus(page)
    page.locator(selector).screenshot(path=str(target))
    assert target.stat().st_size > 1_000, target.name


@pytest.fixture(scope="module")
def walked(
    chromium: Browser,
    site: str,
    guarded_site: str,
    files: Files,
    pictures: Path,
) -> Callable[..., Walked]:
    """Walk through the page once for a language and a width, and keep what was seen.

    Without ``pseudo`` the language file is the one that is served, so a language without a
    file fails here. A walk that failed is not tried again: it fails the same way at once.
    """
    done: dict[tuple[str, int, bool], Walked | BaseException] = {}

    def go(code: str, viewport: dict[str, int] = WIDE, *, pseudo: bool = False) -> Walked:
        key = (code, viewport["width"], pseudo)
        if key not in done:
            try:
                done[key] = once(code, viewport, pseudo)
            except BaseException as error:
                done[key] = error
                raise
        found = done[key]
        if isinstance(found, BaseException):
            raise found
        return found

    def once(code: str, viewport: dict[str, int], pseudo: bool) -> Walked:
        if not pseudo:
            sentences(code)
        seen = Walked()
        language = marked(sentences("en")) if pseudo else None
        with opened(chromium, viewport=viewport, pseudo=language) as screen:
            load(screen, f"{site}/?lang={code}")
            page = screen.page
            assert language_of(page) == (code, LANGUAGES[code][1])

            def at(view: str) -> None:
                without_focus(page)
                seen.pieces[view] = page.evaluate(COLLECT)
                seen.overflow[view] = page.evaluate(OVERFLOW)
                seen.torn[view] = page.evaluate(TORN)
                if not pseudo and viewport is WIDE:
                    target = pictures / code / f"{len(seen.pictures) + 1:02d}-{view}.png"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(target), full_page=True)
                    seen.pictures[view] = target

            walk(screen, files, at)
            walk_token(screen, guarded_site, code, files, at)
            seen.answered = screen.answered() | files.names() | {MAPPING_NAME, *ODD_HEADERS}
            # What was typed in the field is the text of its element.
            seen.answered |= {" ".join(TOO_MANY_TYPES)}
            seen.complaints = [text for text in screen.complaints if not REFUSED.search(text)]
            seen.refused = screen.refused()
        return seen

    return go


# --------------------------------------------------------------------------------------------
# Each language, from the file that is served
# --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("code", CODES)
def test_page_opens_in_the_language_of_the_address(
    chromium: Browser, site: str, code: str
) -> None:
    language = sentences(code)
    name, direction = LANGUAGES[code]
    with opened(chromium) as screen:
        load(screen, f"{site}/?lang={code}")
        page = screen.page
        assert language_of(page) == (code, direction)
        assert page.input_value("#language-select") == code
        assert page.locator("#language-select option:checked").inner_text() == name
        label = page.locator('label[for="language-select"]')
        assert label.inner_text().strip() == language["language.label"]
        assert page.locator("h1").inner_text() == language["hero.title"]
        assert page.locator("#workspace-title").inner_text() == language["workspace.title"]
        assert page.title() == language["document.title"]
        screen.assert_quiet()
        assert screen.refused() == []


@pytest.mark.parametrize("code", OTHERS)
def test_no_english_sentence_is_left_on_any_view(
    walked: Callable[..., Walked], english: dict[str, str], code: str
) -> None:
    language = sentences(code)
    seen = walked(code)
    found = {
        view: left_in_english(pieces, english, language) for view, pieces in seen.pieces.items()
    }
    assert {view: texts for view, texts in found.items() if texts} == {}


@pytest.mark.parametrize("code", CODES)
def test_picture_of_each_view_is_kept_for_a_person_to_look_at(
    walked: Callable[..., Walked], code: str
) -> None:
    seen = walked(code)
    assert [view for view in VIEWS if view not in seen.pictures] == []
    for view, picture in seen.pictures.items():
        assert picture.stat().st_size > 10_000, view


@pytest.mark.parametrize("code", CODES)
def test_browser_reports_no_error_on_any_view(walked: Callable[..., Walked], code: str) -> None:
    seen = walked(code)
    assert seen.complaints == []
    # Another token, a name that is in use, a file that is too large and too many panel types
    # are refused, and nothing else is.
    assert set(seen.refused) == {"401", "409", "413", "422"}


@pytest.mark.parametrize("code", CODES)
def test_filter_and_score_of_a_result_have_room_for_their_text(
    chromium: Browser, site: str, files: Files, code: str
) -> None:
    sentences(code)
    with opened(chromium) as screen:
        load(screen, f"{site}/?lang={code}")
        validate(screen.page, files.register)
        found = screen.page.evaluate(ROOM)
        # The list shows the longest of its texts, and the score stays inside its ring.
        assert found["needed"] <= found["filter"] + 0.5
        assert found["score"] <= found["ring"]
        screen.assert_quiet()


def box_of(page: Page, selector: str) -> dict[str, float]:
    found = page.locator(selector).first.bounding_box()
    assert found is not None, f"{selector} is not drawn."
    return dict(found)


def assert_decision(page: Page, look: str, language: dict[str, str]) -> None:
    """The result shows the decision in this look, above the score."""
    assert page.locator(".decision").count() == 1, "The page shows no decision."
    assert page.locator(f".decision--{look}").count() == 1, "The decision has another look."
    decision = page.locator(".decision h3")
    assert decision.inner_text() == language[DECISIONS[look][1]]
    ring = box_of(page, ".score-ring")
    above = box_of(page, ".decision")
    assert above["y"] + above["height"] <= ring["y"]


@pytest.mark.parametrize("code", CODES)
def test_decision_stands_above_the_score(
    chromium: Browser, site: str, pictures: Path, code: str
) -> None:
    language = sentences(code)
    with opened(chromium) as screen:
        load(screen, f"{site}/?lang={code}")
        validate(screen.page, DECISIONS["error"][0])
        assert_decision(screen.page, "error", language)
        keep_picture(screen.page, ".results-region", pictures / code / "result-error.png")
        screen.assert_quiet()


@pytest.mark.parametrize("look", ["warning", "success"])
def test_register_without_an_error_has_a_look_of_its_own(
    chromium: Browser, site: str, english: dict[str, str], pictures: Path, look: str
) -> None:
    with opened(chromium) as screen:
        load(screen, f"{site}/")
        validate(screen.page, DECISIONS[look][0])
        assert_decision(screen.page, look, english)
        keep_picture(screen.page, ".results-region", pictures / "en" / f"result-{look}.png")
        screen.assert_quiet()


@pytest.mark.parametrize("code", ["en", "ar"])
def test_list_of_the_runs_shows_the_decision_before_the_score(
    chromium: Browser, site: str, pictures: Path, code: str
) -> None:
    language = sentences(code)
    with opened(chromium) as screen:
        load(screen, f"{site}/?lang={code}")
        page = screen.page
        for number, (register, _) in enumerate(DECISIONS.values(), start=1):
            validate(page, register)
            page.wait_for_function(
                "(count) => document.querySelectorAll('.recent-item').length === count",
                arg=number,
            )
        # The newest run stands first.
        for at, look in enumerate(reversed(DECISIONS)):
            run = f".recent-item >> nth={at} >> "
            assert page.locator(f"{run}.decision-pill").count() == 1, "The run has no decision."
            pill = page.locator(f"{run}.decision-pill--{look}")
            assert pill.inner_text().strip() == language[DECISIONS[look][1]]
            decision = box_of(page, f"{run}.decision-pill")
            score = box_of(page, f"{run}.quality-pill")
            if LANGUAGES[code][1] == "rtl":
                assert score["x"] + score["width"] <= decision["x"]
            else:
                assert decision["x"] + decision["width"] <= score["x"]
        assert page.evaluate(LEAVES_ITS_BOX) == []
        keep_picture(page, ".recent-panel", pictures / code / "recent-runs-decisions.png")
        screen.assert_quiet()


@pytest.mark.parametrize("code", CODES)
def test_nothing_of_a_result_leaves_its_box_in_the_narrowest_window(
    chromium: Browser, site: str, pictures: Path, code: str
) -> None:
    language = sentences(code)
    with opened(chromium, viewport=NARROWEST) as screen:
        load(screen, f"{site}/?lang={code}")
        page = screen.page
        for register, _ in reversed(DECISIONS.values()):
            validate(page, register)
            page.wait_for_selector(f".recent-item:has-text({json.dumps(register.name)})")
        assert_decision(page, "error", language)
        assert page.locator(".recent-item .decision-pill").count() == len(DECISIONS)
        assert page.evaluate(LEAVES_ITS_BOX) == []
        assert page.evaluate(OVERFLOW)["past"] == []
        found = page.evaluate(ROOM)
        assert found["score"] <= found["ring"], "The score runs over its ring."
        keep_picture(page, ".result-overview", pictures / code / "result-error-320.png")
        keep_picture(page, ".recent-panel", pictures / code / "recent-runs-decisions-320.png")
        screen.assert_quiet()


def heading_faults(found: dict[str, Any]) -> list[str]:
    """What is wrong with the place of the heading of the recent runs, with its measures."""
    wrong = []
    heading = found["heading"]
    room, block, icon = heading["room"], heading["block"], heading["icon"]
    inset = heading["text"]["start"] - room["start"]
    if abs(inset) > 1:
        wrong.append(f"the heading starts {inset:.1f} px from its edge")
    assert found["others"], "The page shows no other heading to compare with."
    for other in found["others"]:
        apart = inset - (other["text"]["start"] - other["room"]["start"])
        if abs(apart) > 1:
            wrong.append(f"the heading starts {apart:.1f} px after the heading of another panel")
    middle = (icon["top"] + icon["bottom"]) / 2
    if not block["top"] <= middle <= block["bottom"] or icon["start"] < block["end"]:
        wrong.append(f"the icon is {middle - block['bottom']:.1f} px below the heading")
    if abs(icon["end"] - room["end"]) > 1:
        wrong.append(f"the icon ends {room['end'] - icon['end']:.1f} px before the edge")
    return wrong


def run_faults(found: dict[str, Any], width: int) -> list[str]:
    """What is wrong with the places in each run of the list, with its measures."""
    wrong = []
    for number, run in enumerate(found["runs"], start=1):
        name, parts, sign, room = run["name"], run["parts"], run["sign"], run["room"]
        if run["lines"] != 1:
            wrong.append(f"run {number}: the name takes {run['lines']} lines")
        # The sign at the end stands on the first line of the run, or on the line of its
        # decision, which is the first of the outcome. Beside the file it is the second.
        middle = (sign["top"] + sign["bottom"]) / 2
        lines = [parts[0]] if width > STACKED else [name, parts[0]]
        if not any(line["top"] <= middle <= line["bottom"] for line in lines):
            beside = [part["text"] for part in parts if part["top"] <= middle <= part["bottom"]]
            below = middle - (parts[0]["top"] + parts[0]["bottom"]) / 2
            wrong.append(
                f"run {number}: the sign at the end is {below:.1f} px below the line of"
                f" {parts[0]['text']!r}, beside {beside or 'nothing'}"
            )
        if abs(room["end"] - sign["end"]) > 1:
            wrong.append(f"run {number}: the sign ends {room['end'] - sign['end']:.1f} px early")
        for other in [name, *parts]:
            if (
                min(other["end"], sign["end"]) - max(other["start"], sign["start"]) > 0
                and min(other["bottom"], sign["bottom"]) - max(other["top"], sign["top"]) > 0
            ):
                wrong.append(f"run {number}: the sign lies on {other.get('text', 'the name')!r}")
        # The decision, the score and the count share a line as far as there is room for them.
        for before, after in pairwise(parts):
            needed = before["end"] + run["gap"] + after["end"] - after["start"]
            if after["top"] >= before["bottom"] and needed + 0.5 <= run["outcome"]["end"]:
                wrong.append(
                    f"run {number}: {after['text']!r} is below {before['text']!r}, with"
                    f" {run['outcome']['end'] - needed:.1f} px to spare beside it"
                )
    return wrong


@pytest.mark.parametrize("code", CODES)
def test_list_of_the_runs_keeps_its_heading_and_its_arrows_in_place(
    chromium: Browser, site: str, pictures: Path, tmp_path: Path, code: str
) -> None:
    """At each width the heading stands where the headings of the page do, and the arrow of a run
    on its first line or on the line of its decision, and not below them."""
    sentences(code)
    long = "register of the electrical assets of the northern plant and of its pumping station"
    before, after, refused = (
        tmp_path / f"{long}, {end}.csv" for end in ("revision A", "revision B", "first survey")
    )
    before.write_bytes((SAMPLES / "revision-a.csv").read_bytes())
    after.write_bytes((SAMPLES / "revision-b.csv").read_bytes())
    refused.write_bytes(DECISIONS["error"][0].read_bytes())
    with opened(chromium) as screen:
        load(screen, f"{site}/?lang={code}")
        page = screen.page
        page.click("#compare-tab")
        page.set_input_files("#before-file", str(before))
        page.set_input_files("#after-file", str(after))
        page.click("#compare-panel button[type=submit]")
        page.wait_for_selector(".recent-item .comparison-pill")
        page.click("#validate-tab")
        for number, register in enumerate(
            (refused, DECISIONS["warning"][0], DECISIONS["success"][0]), start=2
        ):
            validate(page, register)
            page.wait_for_function(
                "(count) => document.querySelectorAll('.recent-item').length === count",
                arg=number,
            )
        wrong = []
        for width in RECENT_WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_function("(width) => window.innerWidth === width", arg=width)
            if width <= 520:
                keep_picture(page, ".recent-panel", pictures / code / f"recent-runs-{width}.png")
            found = page.evaluate(RECENT_RUNS)
            assert len(found["runs"]) == 4
            faults = heading_faults(found) + run_faults(found, width)
            # The arrow points to where the line of reading goes.
            matrix = "matrix(-1, 0, 0, 1, 0, 0)" if LANGUAGES[code][1] == "rtl" else "none"
            faults += [
                f"an arrow has {run['points']}" for run in found["runs"] if run["points"] != matrix
            ]
            over = page.evaluate(OVERFLOW)
            # A long name is cut at the end of its box, and its text goes on behind the cut.
            faults += [f"{past}: past the window" for past in over["past"] if past != "bdi#."]
            faults += page.evaluate(LEAVES_ITS_BOX)
            if over["scroll"] > over["client"]:
                faults.append(f"the page is {over['scroll']} px wide")
            wrong += [f"{width} px: {fault}" for fault in faults]
        assert not wrong, "\n" + "\n".join(wrong)
        screen.assert_quiet()


@pytest.mark.parametrize("code", ["zh-Hans", "ar"])
def test_sign_of_a_run_that_is_being_opened_stands_where_its_arrow_was(
    chromium: Browser, site: str, code: str
) -> None:
    sentences(code)
    with opened(chromium, viewport=NARROWEST) as screen:
        page = screen.page
        # The sign turns. Where less motion is asked for it stands still and can be measured.
        page.emulate_media(reduced_motion="reduce")
        load(screen, f"{site}/?lang={code}")
        validate(page, DECISIONS["warning"][0])
        page.wait_for_selector(".recent-item")
        held: list[Route] = []
        page.route("**/api/v1/validations/*", held.append)
        page.click(".recent-item")
        page.wait_for_selector(".recent-item .mini-spinner")
        wrong = run_faults(page.evaluate(RECENT_RUNS), NARROWEST["width"])
        assert len(held) == 1
        held[0].continue_()
        page.wait_for_selector(".recent-item .mini-spinner", state="detached")
        assert not wrong, "\n" + "\n".join(wrong)
        screen.assert_quiet()


@pytest.mark.parametrize("code", CODES)
def test_field_of_the_token_has_room_for_its_placeholder(
    chromium: Browser, guarded_site: str, code: str
) -> None:
    language = sentences(code)
    with opened(chromium) as screen:
        load(screen, f"{guarded_site}/?lang={code}")
        screen.page.wait_for_selector("#api-token")
        found = screen.page.evaluate(PLACEHOLDER_ROOM, "#api-token")
        assert found["text"] == language["token.placeholder"]
        assert 0 < found["needed"] <= found["room"]


@pytest.mark.parametrize("code", CODES)
def test_choice_is_kept_after_a_reload(
    chromium: Browser, site: str, english: dict[str, str], code: str
) -> None:
    sentences(code)
    # The browser asks for another language than the chosen one, so the choice is what holds.
    # For English that other language is the pseudo one, which needs no file.
    locale, pseudo = ("es-MX", marked(english)) if code == "en" else ("en-US", None)
    with opened(chromium, locale=locale, pseudo=pseudo) as screen:
        load(screen, f"{site}/")
        page = screen.page
        assert language_of(page)[0] == locale.split("-")[0]
        page.select_option("#language-select", code)
        wait_for_language(page, code)
        assert stored_choice(page) == code
        load(screen, f"{site}/")
        assert language_of(page)[0] == code
        assert page.input_value("#language-select") == code
        screen.assert_quiet()


@pytest.mark.parametrize("code", CODES)
def test_address_wins_over_the_stored_choice(
    chromium: Browser, site: str, english: dict[str, str], code: str
) -> None:
    sentences(code)
    other = "es" if code == "de" else "de"
    # For English the stored language is the pseudo one, which needs no file.
    pseudo = marked(english) if code == "en" else None
    with opened(chromium, stored=other, pseudo=pseudo) as screen:
        load(screen, f"{site}/?lang={code}")
        assert language_of(screen.page)[0] == code
        assert screen.page.input_value("#language-select") == code
        # The language of an address is used, and the choice stays what it was.
        assert stored_choice(screen.page) == other
        screen.assert_quiet()


@pytest.mark.parametrize("code", CODES)
def test_language_of_the_browser_is_used_when_nothing_else_is_chosen(
    chromium: Browser, site: str, code: str
) -> None:
    sentences(code)
    regions = {
        "zh-Hans": "zh-CN",
        "en": "en-GB",
        "es": "es-MX",
        "pl": "pl-PL",
        "fr": "fr-CA",
        "ru": "ru-RU",
        "ja": "ja-JP",
    }
    locale = regions.get(code, code)
    with opened(chromium, locale=locale) as screen:
        load(screen, f"{site}/")
        assert language_of(screen.page)[0] == code
        assert stored_choice(screen.page) is None
        screen.assert_quiet()


@pytest.mark.parametrize(
    ("code", "expected"), [("ja", "Noto Sans CJK JP"), ("zh-Hans", "Noto Sans CJK SC")]
)
def test_chinese_and_japanese_are_drawn_with_a_font_of_their_own(
    chromium: Browser, site: str, code: str, expected: str
) -> None:
    """Both share characters and draw them in different shapes. The browser says which font
    it took: CI installs one of each, and both are in one package."""
    sentences(code)
    with opened(chromium) as screen:
        load(screen, f"{site}/?lang={code}")
        session = screen.page.context.new_cdp_session(screen.page)
        session.send("DOM.enable")
        session.send("CSS.enable")
        root = session.send("DOM.getDocument")["root"]["nodeId"]
        for selector in ("h1", "#workspace-title", "#validate-panel button[type=submit]"):
            node = session.send("DOM.querySelector", {"nodeId": root, "selector": selector})
            drawn = session.send("CSS.getPlatformFontsForNode", {"nodeId": node["nodeId"]})
            assert {font["familyName"] for font in drawn["fonts"]} == {expected}, selector
        screen.assert_quiet()


@pytest.mark.parametrize(
    ("code", "viewport"),
    [*((code, WIDE) for code in CODES), ("ar", NARROW)],
    ids=[*(f"{code}-1280" for code in CODES), "ar-375"],
)
def test_no_view_is_wider_than_the_window(
    walked: Callable[..., Walked], code: str, viewport: dict[str, int]
) -> None:
    seen = walked(code, viewport)
    assert [view for view in VIEWS if view not in seen.overflow] == []
    assert {view: found["past"] for view, found in seen.overflow.items() if found["past"]} == {}
    for view, found in seen.overflow.items():
        assert found["scroll"] <= found["client"], f"{view}: wider than the window."


@pytest.mark.parametrize(
    ("code", "viewport"),
    [*((code, WIDE) for code in CODES), ("ar", NARROW)],
    ids=[*(f"{code}-1280" for code in CODES), "ar-375"],
)
def test_no_view_tears_a_sentence_apart(
    walked: Callable[..., Walked], code: str, viewport: dict[str, int]
) -> None:
    seen = walked(code, viewport)
    assert [view for view in VIEWS if view not in seen.torn] == []
    assert {view: torn for view, torn in seen.torn.items() if torn} == {}


@pytest.mark.parametrize("code", OTHERS)
def test_language_file_is_in_the_built_page_and_is_served(site: str, code: str) -> None:
    built = sorted((BUILT_PAGE / "assets").glob(f"{code}-*.json"))
    assert [path.name for path in built if LANGUAGE_FILE.search(f"/assets/{path.name}")] == [
        path.name for path in built
    ]
    assert len(built) == 1, f"The built page holds {len(built)} files for {code}."
    assert json.loads(built[0].read_text(encoding="utf-8")) == sentences(code)
    answer = httpx.get(f"{site}/assets/{built[0].name}", timeout=10)
    assert answer.status_code == 200
    assert answer.headers["content-type"].split(";")[0] == "application/json"
    assert answer.json() == sentences(code)


def test_english_is_part_of_the_script_and_a_missing_language_file_is_not_found(
    site: str, english: dict[str, str]
) -> None:
    # The page never waits for its English text, so no state of the page is without it.
    assert sorted(path.name for path in (BUILT_PAGE / "assets").glob("en*.json")) == []
    scripts = [path.read_text(encoding="utf-8") for path in (BUILT_PAGE / "assets").glob("*.js")]
    assert any(english["language.unavailable"] in script for script in scripts)
    # A file that is not there is answered as missing, and not with the page.
    answer = httpx.get(f"{site}/assets/es-missing0.json", timeout=10)
    assert answer.status_code == 404
    assert "<html" not in answer.text.lower()


# --------------------------------------------------------------------------------------------
# The pseudo language: what the page does with any language file
# --------------------------------------------------------------------------------------------


def test_every_text_of_every_view_comes_from_the_language_file_or_is_data(
    walked: Callable[..., Walked],
) -> None:
    seen = walked("de", pseudo=True)
    assert [view for view in VIEWS if view not in seen.pieces] == []
    wrong = {}
    for view, pieces in seen.pieces.items():
        assert any(OPEN in piece["text"] for piece in pieces), f"{view}: no text has the marks."
        found = unmarked(pieces, seen.answered)
        if found:
            wrong[view] = found
    assert wrong == {}
    assert seen.complaints == []


def test_page_in_english_reads_as_before(
    chromium: Browser, site: str, english: dict[str, str]
) -> None:
    with opened(chromium) as screen:
        load(screen, f"{site}/")
        page = screen.page
        assert language_of(page) == ("en", "ltr")
        assert page.title() == "Electrical Asset Validator"
        assert page.locator("h1").inner_text() == english["hero.title"]
        # No language file is asked for, and none of the page waits for one.
        assert [address for address in screen.requests if address.endswith(".json")] == []
        eyebrow = page.evaluate(STYLE, ".eyebrow")
        assert eyebrow["transform"] == "uppercase"
        assert eyebrow["spacing"] > 0
        assert eyebrow["direction"] == "ltr"
        assert page.evaluate(OVERFLOW)["past"] == []
        screen.assert_quiet()
        assert screen.refused() == []


def test_notice_of_the_public_demo_takes_its_minutes_from_the_server(
    chromium: Browser, site: str, english: dict[str, str]
) -> None:
    expected = english["demo.notice.minutes#other"].replace("{count}", str(RETENTION_MINUTES))
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/")
        page = screen.page
        assert page.locator(".demo-notice").inner_text() == expected
        page.select_option("#language-select", "de")
        wait_for_language(page, "de")
        assert page.locator(".demo-notice").inner_text() == in_marks(expected)
        screen.assert_quiet()


def test_selector_is_in_the_header_and_lists_the_eleven_languages(
    chromium: Browser, site: str, english: dict[str, str]
) -> None:
    with opened(chromium) as screen:
        load(screen, f"{site}/")
        page = screen.page
        options = page.locator("header #language-select option")
        listed = [
            (option.get_attribute("value"), option.inner_text(), option.get_attribute("lang"))
            for option in options.all()
        ]
        assert listed == [(code, name, code) for code, (name, _) in LANGUAGES.items()]
        assert listed[-1] == ("ja", "日本語", "ja")
        label = page.locator('header label[for="language-select"]')
        assert label.is_visible()
        assert label.inner_text().strip() == english["language.label"]
        assert label.locator("svg[aria-hidden='true']").count() == 1
        screen.assert_quiet()


def test_selector_stays_in_the_header_of_a_narrow_window(
    chromium: Browser, site: str, english: dict[str, str]
) -> None:
    with opened(chromium, viewport=NARROW) as screen:
        load(screen, f"{site}/")
        page = screen.page
        assert page.locator("header #language-select").is_visible()
        # The word of the label is still read to a person who does not see the page.
        assert page.get_by_label(english["language.label"]).count() == 1
        assert page.evaluate(OVERFLOW)["past"] == []
        screen.assert_quiet()


def test_selector_is_used_with_the_keyboard_alone(
    chromium: Browser, site: str, english: dict[str, str]
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/")
        page = screen.page
        for _ in range(4):
            page.keyboard.press("Tab")
            if page.evaluate("document.activeElement.id") == "language-select":
                break
        assert page.evaluate("document.activeElement.id") == "language-select"
        page.keyboard.press("ArrowDown")
        wait_for_language(page, "es")
        assert page.locator("h1").inner_text() == in_marks(english["hero.title"])
        assert page.evaluate("document.activeElement.id") == "language-select"
        screen.assert_quiet()


def test_change_of_language_redraws_the_page_and_keeps_what_the_reader_had(
    chromium: Browser, site: str, files: Files, english: dict[str, str]
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/")
        page = screen.page
        validate(page, files.register)
        page.select_option(".select-field select", "warning")
        page.fill(".search-field input", "panel")
        page.fill("#panel-types", "busbar")
        rows = page.locator(".issues-panel tbody tr").count()
        name = page.locator("#validation-results-title").inner_text()
        focused = page.evaluate("document.activeElement.id")
        assert focused == "panel-types"
        # A header of the table starts where a line starts, as it did before.
        assert page.evaluate(STYLE, ".issues-panel th")["align"] in ("start", "left")
        page.evaluate("window.__same_document = true")

        page.select_option("#language-select", "ar")
        wait_for_language(page, "ar")

        assert page.evaluate("window.__same_document") is True
        assert language_of(page) == ("ar", "rtl")
        # The file, the result, the filter, the search and the typed text are what they were.
        assert page.locator(".selected-file").count() == 1
        assert page.locator("#validation-results-title").inner_text() == name
        assert page.input_value(".select-field select") == "warning"
        assert page.input_value(".search-field input") == "panel"
        assert page.input_value("#panel-types") == "busbar"
        assert page.locator(".issues-panel tbody tr").count() == rows
        assert page.locator("#issues-title").inner_text() == in_marks(english["findings.title"])
        # The focus is where the reader had it.
        assert page.evaluate("document.activeElement.id") == focused

        page.select_option("#language-select", "en")
        wait_for_language(page, "en")
        assert page.locator("#issues-title").inner_text() == english["findings.title"]
        assert language_of(page) == ("en", "ltr")
        assert page.input_value(".search-field input") == "panel"
        screen.assert_quiet()


def test_nothing_about_the_language_is_sent_to_the_server(
    chromium: Browser, site: str, files: Files, english: dict[str, str]
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        sent: list[tuple[str, dict[str, str]]] = []
        screen.page.on("request", lambda request: sent.append((request.url, request.headers)))
        load(screen, f"{site}/?lang=ar")
        validate(screen.page, files.register)
        calls = [(address, headers) for address, headers in sent if "/api/" in address]
        assert len(calls) >= 3
        for address, headers in calls:
            assert urlsplit(address).query == "", address
            # The browser names its own languages, as it does for every page. The page adds
            # no header about the language of the page.
            named = [name for name in headers if "lang" in name.lower()]
            assert [name for name in named if name.lower() != "accept-language"] == [], address
            assert "ar" not in headers.get("accept-language", ""), address
        cookies = [cookie["name"] for cookie in screen.page.context.cookies()]
        assert [name for name in cookies if "lang" in name.lower()] == []
        screen.assert_quiet()


def test_nothing_of_the_page_can_be_used_before_its_language_has_arrived(
    chromium: Browser, site: str, english: dict[str, str]
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        page = screen.page
        screen.hold = "de"
        page.goto(f"{site}/?lang=de", wait_until="load")
        deadline = time.monotonic() + 10
        while not screen.held:
            assert time.monotonic() < deadline, "The page did not ask for the language file."
            page.wait_for_timeout(50)
        page.wait_for_timeout(300)
        # The file is on its way: nothing can be used, and no sentence is shown.
        assert page.locator("button, select, input, textarea, a[href]").count() == 0
        assert page.locator("body").inner_text().strip() == ""

        body = json.dumps(marked(english), ensure_ascii=False)
        screen.held[0].fulfill(status=200, content_type="application/json", body=body)
        page.wait_for_selector("#workspace-title")
        assert language_of(page) == ("de", "ltr")
        assert page.locator("h1").inner_text() == in_marks(english["hero.title"])
        # No sentence was drawn in English on the way.
        drawn: list[str] = page.evaluate("window.__drawn")
        assert any(OPEN in text for text in drawn)
        for key in ("hero.title", "workspace.title", "validate.run"):
            flashed = [text for text in drawn if english[key] in text and OPEN not in text]
            assert flashed == [], key
        screen.assert_quiet()


UNREADABLE: dict[str, Callable[[Route], None]] = {
    "404": lambda route: route.fulfill(
        status=404, content_type="application/json", body='{"detail": "Not Found"}'
    ),
    "not JSON": lambda route: route.fulfill(
        status=200, content_type="application/json", body="<!doctype html><title>x</title>"
    ),
    "no sentence": lambda route: route.fulfill(
        status=200, content_type="application/json", body="{}"
    ),
    "failed": lambda route: route.abort(),
}


def assert_only_the_failed_request_is_reported(screen: Screen) -> None:
    for complaint in screen.complaints:
        assert "Failed to load resource" in complaint, screen.complaints


@pytest.mark.parametrize("fault", list(UNREADABLE))
def test_language_whose_file_cannot_be_read_leaves_the_page_in_the_language_in_use(
    chromium: Browser, site: str, english: dict[str, str], fault: str
) -> None:
    with opened(chromium, stored="es", pseudo=marked(english)) as screen:
        page = screen.page
        screen.faults["ar"] = UNREADABLE[fault]
        load(screen, f"{site}/")
        wait_for_language(page, "es")
        assert page.is_hidden("#language-note")

        page.select_option("#language-select", "ar")
        page.wait_for_selector("#language-note:not([hidden])")
        # One sentence, in the language in use.
        assert page.locator("#language-note").inner_text() == in_marks(
            english["language.unavailable"]
        )
        assert language_of(page) == ("es", "ltr")
        assert page.input_value("#language-select") == "es"
        assert stored_choice(page) == "es"
        assert screen.asked_for("ar") == 1

        # The failure is not kept: the same choice asks for the file again.
        page.select_option("#language-select", "ar")
        deadline = time.monotonic() + 10
        while screen.asked_for("ar") < 2:
            assert time.monotonic() < deadline, "The file was not asked for again."
            page.wait_for_timeout(50)
        page.wait_for_selector("#language-note:not([hidden])")
        assert page.input_value("#language-select") == "es"
        assert stored_choice(page) == "es"

        del screen.faults["ar"]
        page.select_option("#language-select", "ar")
        wait_for_language(page, "ar")
        assert page.is_hidden("#language-note")
        assert language_of(page) == ("ar", "rtl")
        assert stored_choice(page) == "ar"
        assert_only_the_failed_request_is_reported(screen)


def test_language_of_the_address_whose_file_cannot_be_read_gives_the_page_in_english(
    chromium: Browser, site: str, english: dict[str, str]
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        page = screen.page
        screen.faults["de"] = lambda route: route.fulfill(status=503, body="")
        load(screen, f"{site}/?lang=de")
        page.wait_for_selector("#language-note:not([hidden])")
        assert page.locator("#language-note").inner_text() == english["language.unavailable"]
        assert language_of(page) == ("en", "ltr")
        assert page.input_value("#language-select") == "en"
        assert stored_choice(page) is None
        assert page.locator("h1").inner_text() == english["hero.title"]
        assert_only_the_failed_request_is_reported(screen)


def test_refusal_shows_a_translated_heading_and_the_sentence_of_the_server(
    chromium: Browser, site: str, files: Files, english: dict[str, str]
) -> None:
    sentence = f"Each file must be no larger than {MAX_UPLOAD_MB} MB."
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/?lang=de")
        page = screen.page
        page.set_input_files("#validation-file", str(files.large))
        page.wait_for_selector(".selected-file")
        page.click("#validate-panel button[type=submit]")
        alert = page.locator(".inline-alert--error")
        alert.wait_for()
        assert alert.locator("strong").inner_text() == in_marks(english["error.title"])
        # The heading is of the language. The sentence is the server's, marked as English.
        assert in_marks(english["refusal.413"]) in alert.locator("small").inner_text()
        received = alert.locator('small span[dir="auto"][lang="en"]')
        assert received.inner_text() == sentence

        # In English the sentence of the server stands alone, as it did before.
        page.select_option("#language-select", "en")
        wait_for_language(page, "en")
        assert alert.locator("small").inner_text() == sentence
        screen.assert_quiet()
        assert len(screen.refused()) >= 1


def test_refusal_of_a_download_is_drawn_as_one_text(
    chromium: Browser, site: str, files: Files, english: dict[str, str]
) -> None:
    sentence = "The report cannot be made."
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/?lang=de")
        page = screen.page
        validate(page, files.register)
        page.route(
            re.compile(r"/report\.xlsx$"),
            lambda route: route.fulfill(
                status=409, content_type="application/json", body=json.dumps({"detail": sentence})
            ),
        )
        page.click(".report-actions button >> nth=0")
        alert = page.locator(".inline-alert--error")
        alert.wait_for()
        # The heading of the page, a space and the sentence of the server, on one line.
        assert alert.locator('span[dir="auto"][lang="en"]').inner_text() == sentence
        assert page.evaluate(TORN) == []
        assert alert.inner_text() == f"{in_marks(english['refusal.409'])} {sentence}"
        screen.assert_quiet()


@pytest.mark.parametrize("viewport", [WIDE, NARROW], ids=["1280", "375"])
def test_page_from_right_to_left_is_mirrored_without_overflow(
    walked: Callable[..., Walked], viewport: dict[str, int]
) -> None:
    seen = walked("ar", viewport, pseudo=True)
    assert [view for view in VIEWS if view not in seen.overflow] == []
    assert {view: found["past"] for view, found in seen.overflow.items() if found["past"]} == {}
    for view, found in seen.overflow.items():
        assert found["scroll"] <= found["client"], f"{view}: wider than the window."
    assert seen.complaints == []


def test_page_from_right_to_left_turns_what_points_and_keeps_data_as_it_is(
    chromium: Browser, site: str, files: Files, english: dict[str, str]
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/?lang=ar")
        page = screen.page
        assert language_of(page) == ("ar", "rtl")
        # The header starts at the right, and a table reads from the right.
        brand = page.locator(".brand").bounding_box()
        picker = page.locator(".language-picker").bounding_box()
        assert brand is not None and picker is not None
        assert brand["x"] > picker["x"]
        # An arrow that points along the line of reading is turned.
        assert page.evaluate(STYLE, "#validate-panel .icon--pointing")["matrix"].startswith(
            "matrix(-1, 0, 0, 1"
        )
        validate(page, files.register)
        assert page.evaluate(STYLE, ".issues-panel th")["align"] in ("start", "right")
        assert page.evaluate(STYLE, ".pagination .icon--pointing")["matrix"].startswith(
            "matrix(-1, 0, 0, 1"
        )
        # A code of the API is shown as one, from left to right, and the score is a number.
        assert page.locator(".issues-panel td code").first.get_attribute("dir") == "ltr"
        assert page.evaluate(STYLE, ".score-ring")["direction"] == "ltr"
        # The name of a severity is a word of the language, in the face of the text.
        assert "mono" not in page.evaluate(STYLE, ".severity-badge")["family"].lower()
        screen.assert_quiet()


def test_data_in_a_page_from_right_to_left_is_drawn_in_its_own_order(
    chromium: Browser, site: str, files: Files, english: dict[str, str]
) -> None:
    """A name with brackets is the case: without isolation its last bracket moves to the front.

    The places come from the browser, which is where the order is decided: the text of the
    document is the same either way.
    """
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/?lang=ar")
        page = screen.page
        page.set_input_files("#validation-file", str(files.odd))
        page.wait_for_selector("#mapping-select-7")
        checked = []
        for selector in [
            ".selected-file strong bdi",
            ".mapping-row:nth-child(7) .mapping-row__header",
            ".mapping-row:nth-child(8) .mapping-row__header",
        ]:
            drawn = page.evaluate(DRAWN, selector)
            assert drawn["places"] == sorted(drawn["places"]), f"{selector}: {drawn}"
            checked.append(drawn["text"])
        assert checked == [files.odd.name, "Voltage (V)", "Power (kW)"]
        screen.assert_quiet()


@pytest.mark.parametrize("code", ["ar", "hi", "th", "zh-Hans", "ja"])
def test_script_without_capitals_is_written_without_them_and_without_letter_spacing(
    chromium: Browser, site: str, files: Files, english: dict[str, str], code: str
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/?lang={code}")
        page = screen.page
        validate(page, files.register)
        for selector in [".eyebrow", ".issues-panel th", ".severity-badge", "h1", ".hero__lede"]:
            style = page.evaluate(STYLE, selector)
            assert style["transform"] == "none", selector
            assert style["spacing"] == 0, selector
            assert style["italic"] == "normal", selector
            if code not in ("zh-Hans", "ja"):
                # The marks above and below a line of these scripts need the room.
                assert style["leading"] >= 1.6 - 0.01, selector
        screen.assert_quiet()


@pytest.mark.parametrize("code", ["en", "es", "de", "pl", "hi", "fr", "ru", "ja"])
def test_score_is_written_as_the_language_writes_a_number(
    chromium: Browser, site: str, files: Files, english: dict[str, str], code: str
) -> None:
    with opened(chromium, pseudo=marked(english)) as screen:
        load(screen, f"{site}/?lang={code}")
        page = screen.page
        validate(page, files.register)
        scores = [
            answer.json()["quality_score"]
            for answer in screen.responses
            if answer.url.endswith("/validations") and answer.request.method == "POST"
        ]
        assert len(scores) == 1
        score = float(scores[0])
        assert score != int(score), "The sample has to give a score with a decimal."
        # What the standard data of the language gives, with Latin digits.
        locale = "en-US" if code == "en" else code
        expected = page.evaluate(
            "([locale, value]) => new Intl.NumberFormat(`${locale}-u-nu-latn`,"
            " { maximumFractionDigits: 1 }).format(value)",
            [locale, score],
        )
        shown = page.locator(".score-ring strong").inner_text()
        assert shown == expected
        separator = "." if code in ("en", "hi", "ja") else ","
        assert shown == f"{score:.1f}".replace(".", separator)
        screen.assert_quiet()
