from __future__ import annotations

import json
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPOSITORY = BACKEND.parent
WORKFLOWS = sorted((REPOSITORY / ".github" / "workflows").glob("*.yml"))
DOCKERFILES = (
    REPOSITORY / "Dockerfile",
    BACKEND / "Dockerfile",
    REPOSITORY / "frontend" / "Dockerfile",
)
# The workflows read the uv release from this line of backend/Dockerfile with
# sed, so the line has to keep this exact form: the release, then the image
# digest.
UV_STAGE = re.compile(r"FROM ghcr\.io/astral-sh/uv:([0-9][0-9.]*)@sha256:[0-9a-f]{64} AS uv")
# A step of a workflow that uses an action: the action, what it is named by,
# and the rest of the line.
USES = re.compile(r"^\s+(?:- )?uses: ([^@\s]+)@(\S+)(.*)$", flags=re.MULTILINE)


def image_tags(image: str) -> list[str]:
    """Return the tag of every FROM line, in any Dockerfile, that names the image."""
    pattern = re.compile(rf"FROM\s+{re.escape(image)}:(\S+)")
    return [
        match.group(1)
        for dockerfile in DOCKERFILES
        for line in dockerfile.read_text(encoding="utf-8").splitlines()
        if (match := pattern.match(line))
    ]


def workflow_text() -> str:
    """Return the text of every workflow, one after the other."""
    return "\n".join(workflow.read_text(encoding="utf-8") for workflow in WORKFLOWS)


def workflow_values(key: str) -> list[str]:
    """Return every value that a workflow gives to a setup action input."""
    return re.findall(rf'^\s+{key}: "?([0-9][0-9.]*)"?$', workflow_text(), flags=re.MULTILINE)


def release_line(version: str, parts: int) -> str:
    """Return the first parts of a version: 1 gives 22 for 22-alpine."""
    match = re.match(rf"\d+(?:\.\d+){{{parts - 1}}}", version)
    assert match, version
    return match.group()


def test_node_is_one_major_release_everywhere() -> None:
    """setup-node, both Dockerfiles that build the frontend and @types/node
    name one Node major, so a move to a new one has to reach every place."""
    package = json.loads((REPOSITORY / "frontend" / "package.json").read_text(encoding="utf-8"))
    places = {
        "node images": {release_line(tag, 1) for tag in image_tags("node")},
        "setup-node": {release_line(value, 1) for value in workflow_values("node-version")},
        "@types/node": {release_line(package["devDependencies"]["@types/node"], 1)},
    }
    assert len(image_tags("node")) == 2
    assert len({major for majors in places.values() for major in majors}) == 1, places


def test_python_is_one_minor_release_everywhere() -> None:
    """The images and the workflows run the same Python."""
    places = {
        "python images": {release_line(tag, 2) for tag in image_tags("python")},
        "setup-python": {release_line(value, 2) for value in workflow_values("python-version")},
    }
    assert len(image_tags("python")) == 6
    assert len({minor for minors in places.values() for minor in minors}) == 1, places


def test_both_images_export_the_lock_with_the_same_uv() -> None:
    """CI locks and exports with the uv release backend/Dockerfile names, so
    the root Dockerfile has to name the same release, from the same image."""
    stages = [
        [
            line
            for line in dockerfile.read_text(encoding="utf-8").splitlines()
            if "astral-sh/uv" in line and not line.lstrip().startswith("#")
        ]
        for dockerfile in (BACKEND / "Dockerfile", REPOSITORY / "Dockerfile")
    ]
    assert all(len(lines) == 1 and UV_STAGE.fullmatch(lines[0]) for lines in stages), stages
    assert stages[0] == stages[1]


def test_every_action_is_pinned_to_the_commit_of_a_release() -> None:
    """A tag can be moved to other code and a commit cannot, so every action
    is named by a full commit, with its release in the comment that
    Dependabot rewrites along with the commit, and one action is named the
    same way in every step."""
    pins: dict[str, set[tuple[str, str]]] = {}
    for action, ref, comment in USES.findall(workflow_text()):
        assert re.fullmatch(r"[0-9a-f]{40}", ref), (action, ref)
        assert re.fullmatch(r" # v\d+\.\d+\.\d+", comment), (action, comment)
        pins.setdefault(action, set()).add((ref, comment))
    assert pins
    assert all(len(named) == 1 for named in pins.values()), pins


def test_dependabot_takes_the_versioning_strategy_of_the_lock() -> None:
    """Dependabot does not use a configuration with a value it refuses, and
    for uv it takes only these four strategies, although its documentation
    and the published schema list widen as well."""
    text = (REPOSITORY / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    uv = text[text.index("package-ecosystem: uv") : text.index("package-ecosystem: npm")]
    (strategy,) = re.findall(r"^\s+versioning-strategy: (\S+)$", uv, flags=re.MULTILINE)
    assert strategy in {"auto", "increase", "increase-if-necessary", "lockfile-only"}
