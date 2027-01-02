"""Ask an installation for the page in every language that the page lists.

CI runs this against each image that holds the page, with the address as the argument. The
languages come from the list of the page itself, so one that is added there is asked for here.
"""

from __future__ import annotations

import json
import re
import sys
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

SOURCE = Path(__file__).resolve().parents[2] / "frontend" / "src"


def languages() -> list[str]:
    """Return the codes of the selector, in its order."""
    listed = SOURCE / "i18n" / "i18n.ts"
    if not listed.is_file():
        raise SystemExit("The page has no list of languages.")
    return re.findall(r'\bcode: "([^"]+)"', listed.read_text(encoding="utf-8"))


def read(address: str) -> tuple[int, str, str]:
    """Return the status, the type and the text of an answer."""
    place = urlsplit(address)
    connection = HTTPConnection(place.netloc, timeout=10)
    try:
        connection.request("GET", place.path)
        answer = connection.getresponse()
        return answer.status, answer.headers.get_content_type(), answer.read().decode("utf-8")
    finally:
        connection.close()


def main(site: str) -> None:
    """Compare every file that is served with the one of the repository."""
    _, _, page = read(f"{site}/")
    script = "".join(read(site + path)[2] for path in re.findall(r'src="(/[^"]+\.js)"', page))
    codes = languages()
    for code in codes:
        source = json.loads((SOURCE / "locales" / f"{code}.json").read_text(encoding="utf-8"))
        if code == "en":
            # English is part of the script, and no file of its own.
            assert source["language.unavailable"] in script, "The script holds no English text."
            continue
        (path,) = set(re.findall(rf"/assets/{re.escape(code)}-[\w-]+\.json", script))
        status, kind, body = read(site + path)
        assert (status, kind) == (200, "application/json"), (path, status, kind)
        assert json.loads(body) == source, f"{path} is not the file of the repository."
    # A file that is not there is answered as missing, and not with the page.
    status, _, body = read(f"{site}/assets/es-missing0.json")
    assert status == 404, status
    assert "Electrical Asset Validator" not in body
    print(f"{site} serves the page in {len(codes)} languages: {' '.join(codes)}")


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
