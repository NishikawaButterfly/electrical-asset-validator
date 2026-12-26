from __future__ import annotations

import re
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
CHAPTER = REPOSITORY / "docs" / "user-guide" / "12-comparing-revisions.md"
PANEL = REPOSITORY / "frontend" / "src" / "components" / "ColumnMappingPanel.tsx"


def test_comparison_chapter_maps_columns_on_the_page() -> None:
    title = re.search(r'id="mapping-title">([^<]+)<', PANEL.read_text(encoding="utf-8"))
    assert title is not None

    on_the_page, heading, _ = CHAPTER.read_text(encoding="utf-8").partition("\n## Over the API\n")

    assert heading
    assert "\n## Mapping the columns of two revisions\n" in on_the_page
    assert f"**{title[1]}**" in on_the_page
    assert "curl" not in on_the_page
