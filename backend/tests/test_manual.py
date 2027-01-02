from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from httpx import AsyncClient

REPOSITORY = Path(__file__).resolve().parents[2]
MAPPING_CHAPTER = REPOSITORY / "docs" / "user-guide" / "05-column-mapping.md"
CHAPTER = REPOSITORY / "docs" / "user-guide" / "12-comparing-revisions.md"
PANEL = REPOSITORY / "frontend" / "src" / "components" / "ColumnMappingPanel.tsx"
# The sentences of the page in English, which is the language of the manual.
ENGLISH = REPOSITORY / "frontend" / "src" / "locales" / "en.json"


def test_comparison_chapter_maps_columns_on_the_page() -> None:
    # The panel names the entry of its title, and the English file holds the words.
    key = re.search(r'id="mapping-title">\{t\("([\w.]+)"\)\}<', PANEL.read_text(encoding="utf-8"))
    assert key is not None
    title = json.loads(ENGLISH.read_text(encoding="utf-8"))[key[1]]

    on_the_page, heading, _ = CHAPTER.read_text(encoding="utf-8").partition("\n## Over the API\n")

    assert heading
    assert "\n## Mapping the columns of two revisions\n" in on_the_page
    assert f"**{title}**" in on_the_page
    assert "curl" not in on_the_page


def test_mapping_chapter_has_the_round_trip_of_a_saved_mapping() -> None:
    chapter = MAPPING_CHAPTER.read_text(encoding="utf-8")
    _, heading, rest = chapter.partition("\n## Saving a mapping for the next file\n")
    assert heading
    section = " ".join(rest.partition("\n## ")[0].replace("\n> ", " ").split())
    steps = [
        "**Save mapping**",
        "Saved “Block C”.",
        "“Block C” fits this file. Apply it to use it.",
        "**Apply mapping**",
        "Applied “Block C”: Tag as asset_tag, Panel as panel_tag, "
        "Voltage (V) as voltage_v, Power (kW) as power_kw.",
        "Not in this file: Power (kW).",
    ]
    assert sorted(steps, key=section.index) == steps
    assert "not saved" not in chapter


@pytest.mark.anyio
async def test_mapping_chapter_shows_what_the_api_answers(client: AsyncClient) -> None:
    chapter = MAPPING_CHAPTER.read_text(encoding="utf-8")
    body = re.search(r"--json '(.*)' ", chapter)
    shown = re.search(r'```json\n(\{\n  "id".*?)```', chapter, re.DOTALL)
    assert body is not None
    assert shown is not None
    saved = await client.post("/api/v1/mappings", json=json.loads(body[1]))
    assert saved.status_code == 201
    generated = {"id", "created_at", "updated_at"}
    answer, example = saved.json(), json.loads(shown[1])
    assert answer.keys() == example.keys()
    assert {key: answer[key] for key in answer.keys() - generated} == {
        key: example[key] for key in example.keys() - generated
    }
    again = await client.post("/api/v1/mappings", json=json.loads(body[1]))
    assert f"HTTP {again.status_code}, `{again.json()['detail']}`" in chapter
