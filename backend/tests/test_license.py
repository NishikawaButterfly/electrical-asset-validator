from __future__ import annotations

import tomllib
from pathlib import Path

# license-files paths may not leave the directory that holds pyproject.toml,
# and the compose image is built from backend/ alone, so the distributions
# ship this copy rather than the LICENSE at the repository root.
BACKEND = Path(__file__).resolve().parents[1]
BACKEND_LICENSE = BACKEND / "LICENSE"
REPOSITORY_LICENSE = Path(__file__).resolve().parents[2] / "LICENSE"


def test_backend_license_matches_the_repository_license() -> None:
    """The license the distributions ship must be the one the repository states."""
    assert BACKEND_LICENSE.read_bytes() == REPOSITORY_LICENSE.read_bytes()


def test_the_metadata_names_the_license_of_the_fonts() -> None:
    """The wheel holds the fonts of the PDF report, which are not under the MIT License."""
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["license"] == "MIT AND Bitstream-Vera"
    assert project["license-files"] == [
        "LICENSE",
        "src/electrical_asset_validator/fonts/LICENSE",
    ]
    assert all((BACKEND / name).is_file() for name in project["license-files"])
