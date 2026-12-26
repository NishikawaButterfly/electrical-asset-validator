from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from electrical_asset_validator import __version__
from electrical_asset_validator.config import Settings

REPOSITORY = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (REPOSITORY / path).read_text(encoding="utf-8")


def test_every_place_states_the_same_version() -> None:
    lock = json.loads(read("frontend/package-lock.json"))
    manual = re.search(r"\*\*Documents version ([\d.]+)\.\*\*", read("docs/user-guide/README.md"))
    # The first heading with a date: the last release.
    release = re.search(r"^## \[([\d.]+)\] - \d{4}-\d{2}-\d{2}$", read("CHANGELOG.md"), re.M)
    assert manual is not None
    assert release is not None
    stated = {
        "backend/pyproject.toml": tomllib.loads(read("backend/pyproject.toml"))["project"][
            "version"
        ],
        "the API": Settings.model_fields["app_version"].default,
        "frontend/package.json": json.loads(read("frontend/package.json"))["version"],
        "frontend/package-lock.json": lock["version"],
        "its root package": lock["packages"][""]["version"],
        "docs/user-guide/README.md": manual[1],
        "CHANGELOG.md": release[1],
    }
    assert stated == dict.fromkeys(stated, __version__)
