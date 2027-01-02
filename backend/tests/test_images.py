"""What goes into the backend images, and what CI builds and checks them with.

These tests compare the Dockerfiles, the workflow and the settings around
them with what is written down here, which catches a change nobody meant to
make. One made on purpose, to the workflow or to a Dockerfile, can change
this file as well, and is for whoever merges it to judge.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import tomllib
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPOSITORY = BACKEND.parent
WORKFLOW = REPOSITORY / ".github" / "workflows" / "ci.yml"

# What an image installs, exported from uv.lock in a stage of its own: the
# runtime dependencies and the image group, which holds pip, and then the
# build group, which holds the project's build requirements. --locked
# refuses a lock that no longer matches pyproject.toml.
EXPORT_IMAGE = (
    "uv export --locked --no-default-groups --group image --no-emit-project"
    " --output-file requirements.txt"
)
EXPORT_BUILD = "uv export --locked --only-group build --output-file build-requirements.txt"
# Every file checked against the hash the lock records and every package from
# a wheel, with nothing resolved: what the list names is all that goes in.
INSTALL_LOCKED = (
    "python -m pip install --no-deps --require-hashes --only-binary=:all: --requirement"
)
# The project's wheel, built with what the build group installed and nothing
# else: no isolated build environment, no index, and a failure if what is
# installed does not meet [build-system].requires.
BUILD_WHEEL = (
    "python -m pip wheel --no-deps --no-build-isolation --check-build-dependencies"
    " --no-index --wheel-dir /wheels ."
)
# The image installs that wheel without anything it would bring with it.
INSTALL_WHEEL = (
    "python -m pip install --no-deps --no-index wheels/electrical_asset_validator-*.whl"
)


def shared_stages(backend: str) -> list[str]:
    """Return what both Dockerfiles do before the stage that is the image,
    up to its FROM line. backend is where the backend's files are in the
    context, which compose sets to backend/ itself."""
    return [
        "FROM ghcr.io/astral-sh/uv AS uv",
        "FROM python AS lock",
        "COPY --from=uv /uv /usr/local/bin/uv",
        "WORKDIR /lock",
        f"COPY {backend}pyproject.toml {backend}uv.lock ./",
        f"RUN {EXPORT_IMAGE} && {EXPORT_BUILD}",
        "FROM python AS wheel",
        "WORKDIR /build",
        "COPY --from=lock /lock/build-requirements.txt ./",
        f"RUN {INSTALL_LOCKED} build-requirements.txt",
        f"COPY {backend}pyproject.toml {backend}README.md {backend}LICENSE ./",
        f"COPY {backend}src ./src",
        f"RUN {BUILD_WHEEL}",
        "FROM python",
    ]


INSTALL = [
    "COPY --from=lock /lock/requirements.txt ./",
    f"RUN {INSTALL_LOCKED} requirements.txt",
    "COPY --from=wheel /wheels ./wheels",
    f"RUN {INSTALL_WHEEL} && python -m pip check",
]
SERVE = [
    "USER app",
    "EXPOSE 8000",
    'CMD ["uvicorn", "electrical_asset_validator.main:app",'
    ' "--host", "0.0.0.0", "--port", "8000"]',
]

# Every instruction of the two Dockerfiles that install the backend: the
# compose image, built from backend/ alone, and the single-container image
# the public demo is built from. All of them, because whatever an image holds
# came in through one of them, and a search for the ones that install
# something finds only the commands it knows by name. The tags and digests in
# the FROM lines are left to test_versions.py.
EXPECTED = {
    "backend/Dockerfile": [
        *shared_stages(""),
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1"
        " EAV_DATABASE_URL=sqlite:////data/electrical_asset_validator.db",
        "WORKDIR /app",
        "RUN addgroup --system app && adduser --system --ingroup app app"
        " && mkdir -p /data && chown app:app /data",
        *INSTALL,
        *SERVE,
    ],
    "Dockerfile": [
        "FROM node AS frontend",
        "WORKDIR /build",
        "COPY frontend/package.json frontend/package-lock.json ./",
        "RUN npm ci",
        "COPY frontend/ .",
        "ARG VITE_API_BASE_URL=",
        "ARG VITE_DEMO_NOTICE=",
        "ARG VITE_PUBLIC_DEMO=",
        "ENV VITE_API_BASE_URL=${VITE_API_BASE_URL} VITE_DEMO_NOTICE=${VITE_DEMO_NOTICE}"
        " VITE_PUBLIC_DEMO=${VITE_PUBLIC_DEMO}",
        "RUN npm run build",
        *shared_stages("backend/"),
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1",
        "WORKDIR /app",
        "RUN addgroup --system app && adduser --system --ingroup app app",
        *INSTALL,
        "COPY --from=frontend /build/dist ./static",
        "ENV EAV_STATIC_DIR=/app/static"
        " EAV_DATABASE_URL=sqlite:////tmp/electrical_asset_validator.db",
        *SERVE,
    ],
}

# Edits that a search for pip and uv commands does not notice, and that change
# what an image holds, what it is built with or the user it runs as: the file,
# the text an edit replaces and the text it puts there.
EDITS = {
    "a package installed again with no hash": (
        "backend/Dockerfile",
        "USER app\n",
        "RUN python -mpip install --no-deps --force-reinstall fastapi\nUSER app\n",
    ),
    "a name split across two lines": (
        "backend/Dockerfile",
        "USER app\n",
        "RUN python -m p\\\nip install --no-deps --force-reinstall fastapi\nUSER app\n",
    ),
    "a pip that venv brings": (
        "backend/Dockerfile",
        "USER app\n",
        "RUN python -m venv --upgrade-deps /opt/venv\nUSER app\n",
    ),
    "a list that pip reads from a variable": (
        "backend/Dockerfile",
        "WORKDIR /app\n",
        "WORKDIR /app\nENV PIP_REQUIREMENT=/app/extra.txt\n",
    ),
    "a package of the operating system": (
        "backend/Dockerfile",
        "USER app\n",
        "RUN apt-get update && apt-get install --yes python3-lxml\nUSER app\n",
    ),
    "files copied over the installed ones": (
        "backend/Dockerfile",
        "USER app\n",
        "COPY vendor/ /usr/local/lib/python3.12/site-packages/\nUSER app\n",
    ),
    "another program reading the Dockerfile": (
        "Dockerfile",
        "FROM node",
        "# syntax=docker/dockerfile:1\nFROM node",
    ),
    "a frontend install that can change its lock": (
        "Dockerfile",
        "RUN npm ci\n",
        "RUN npm install\n",
    ),
    "an instruction the one before it takes in": (
        "backend/Dockerfile",
        "    && python -m pip check\n",
        "    && python -m pip check \\\n\n",
    ),
}

# The steps that build the images and check what they hold, and the ones that
# check the lock, install it and audit it. Each is compared whole, because a
# check that has lost a list, an option or its failure still passes.
STEPS = {
    "Build application images": ["run: docker compose --env-file .env.example build"],
    "Build the single-container image": [
        "run: docker build --tag electrical-asset-validator-demo .",
    ],
    "Check that each image holds exactly the locked set": [
        "run: |",
        'exported="${RUNNER_TEMP}/requirements.txt"',
        "uv export --directory backend --frozen --no-default-groups --group image"
        ' --no-emit-project --no-header --output-file "${exported}"',
        'locked="${RUNNER_TEMP}/locked.txt"',
        "uv export --directory backend --frozen --no-default-groups --group image"
        ' --no-emit-project --no-hashes --no-annotate --no-header --output-file "${locked}"',
        "normalise() {",
        "awk -F '==' 'NF == 2 { name = tolower($1); gsub(/[-_.]+/, \"-\", name);"
        ' print name "==" $2 }\' | sort',
        "}",
        'sed \'s/ ;.*//\' "${locked}" | normalise > "${RUNNER_TEMP}/locked-names.txt"',
        "for image in electrical-asset-validator-backend electrical-asset-validator-demo; do",
        'echo "::group::${image}"',
        'docker run --rm --entrypoint cat "${image}" /app/requirements.txt'
        " | sed '/^#/d' > \"${RUNNER_TEMP}/installed-from.txt\"",
        'if ! diff "${exported}" "${RUNNER_TEMP}/installed-from.txt"; then',
        'echo "${image} installed from a list that is not the export of uv.lock"',
        "exit 1",
        "fi",
        'docker run --rm --entrypoint python --volume "${locked}:/tmp/locked.txt:ro" "${image}"'
        " -m pip install --dry-run --no-deps --no-index --disable-pip-version-check"
        " --requirement /tmp/locked.txt",
        'docker run --rm --entrypoint python "${image}"'
        " -m pip list --format=freeze --disable-pip-version-check"
        ' | normalise > "${RUNNER_TEMP}/installed.txt"',
        'cat "${RUNNER_TEMP}/installed.txt"',
        'echo "::endgroup::"',
        'comm -23 "${RUNNER_TEMP}/installed.txt" "${RUNNER_TEMP}/locked-names.txt"'
        ' > "${RUNNER_TEMP}/not-locked.txt"',
        "if ! grep --quiet '^electrical-asset-validator=='"
        ' "${RUNNER_TEMP}/not-locked.txt"; then',
        'echo "${image} does not hold the project itself"',
        "exit 1",
        "fi",
        'unlocked="$(',
        "grep --invert-match '^electrical-asset-validator=='"
        ' "${RUNNER_TEMP}/not-locked.txt" || test "$?" -eq 1',
        ')"',
        'if [ -n "${unlocked}" ]; then',
        'echo "${image} holds packages the lock does not record:"',
        'echo "${unlocked}"',
        "exit 1",
        "fi",
        'docker run --rm --entrypoint python "${image}"'
        " -m pip show --files --disable-pip-version-check electrical-asset-validator"
        " | sed '1,/^Files:$/d' > \"${RUNNER_TEMP}/project-files.txt\"",
        'test -s "${RUNNER_TEMP}/project-files.txt"',
        "if grep --invert-match '^ *electrical_asset_validator[-/]'"
        ' "${RUNNER_TEMP}/project-files.txt"; then',
        "echo \"${image} got these files of the project's wheel"
        " outside the project's own package\"",
        "exit 1",
        "fi",
        'echo "${image}: $(wc -l < "${RUNNER_TEMP}/installed.txt") packages,'
        ' the locked set and the project"',
        "done",
    ],
    "Check that each image holds the fonts of the PDF report": [
        "run: |",
        "for image in electrical-asset-validator-backend electrical-asset-validator-demo; do",
        'docker run --rm --interactive --entrypoint sh "${image}" -c'
        ' \'cd "$(python -c "import electrical_asset_validator as p; print(p.__path__[0])")/fonts"'
        " && test -s LICENSE && sha256sum --check --strict -'"
        " < backend/src/electrical_asset_validator/fonts/SHA256SUMS",
        "done",
    ],
    "Check that uv.lock matches pyproject.toml": ["run: uv lock --check"],
    "Check that uv.lock is what uv resolves": ["run: uv lock --check --refresh --no-build"],
    "Install backend": [
        "run: |",
        "uv export --frozen --no-default-groups --extra dev --group image --group build"
        ' --no-emit-project --output-file "${RUNNER_TEMP}/requirements-dev.txt"',
        INSTALL_LOCKED + ' "${RUNNER_TEMP}/requirements-dev.txt"',
        "python -m pip install --no-deps --no-build-isolation --check-build-dependencies"
        " --no-index --editable .",
        "python -m pip check",
    ],
    "Audit what the images install": [
        "if: ${{ !cancelled() }}",
        "run: |",
        "uv export --frozen --no-default-groups --group image --no-emit-project"
        ' --output-file "${RUNNER_TEMP}/requirements.txt"',
        "uv export --frozen --only-group build"
        ' --output-file "${RUNNER_TEMP}/build-requirements.txt"',
        "accepted=()",
        'if [[ "$(date --utc +%F)" < 2027-02-01 ]]; then',
        "accepted=(--ignore-vuln GHSA-rr9w-vmjp-9cg9)",
        "fi",
        'python -m pip_audit --requirement "${RUNNER_TEMP}/requirements.txt"'
        ' --requirement "${RUNNER_TEMP}/build-requirements.txt"'
        " --require-hashes --disable-pip --strict"
        ' --vulnerability-service osv --progress-spinner off "${accepted[@]}"',
    ],
    "Audit the production dependencies": [
        "if: ${{ !cancelled() }}",
        "run: npm audit --omit=dev --audit-level=low",
    ],
    # The job that opens the page in a browser: what it builds, what it
    # installs, and that it cannot pass without running its tests.
    "Install what builds the page": ["working-directory: frontend", "run: npm ci"],
    "Build the page as the public demo does": [
        "working-directory: frontend",
        "env:",
        'VITE_PUBLIC_DEMO: "true"',
        "run: npm run build",
    ],
    "Install backend with the browser group": [
        "working-directory: backend",
        "run: |",
        "uv export --frozen --no-default-groups --extra dev --group image --group build"
        " --group browser --no-emit-project"
        ' --output-file "${RUNNER_TEMP}/requirements-browser.txt"',
        INSTALL_LOCKED + ' "${RUNNER_TEMP}/requirements-browser.txt"',
        "python -m pip install --no-deps --no-build-isolation --check-build-dependencies"
        " --no-index --editable .",
        "python -m pip check",
    ],
    "Install Chromium": ["run: python -m playwright install --with-deps chromium"],
    "Install a font for each script": [
        "run: sudo apt-get install --yes --no-install-recommends fonts-noto-core fonts-noto-cjk",
    ],
    "Open the page in each language": [
        "working-directory: backend",
        "env:",
        'PAGE_BROWSER_REQUIRED: "1"',
        "PAGE_SCREENSHOTS: ${{ runner.temp }}/page-pictures",
        "run: python -m pytest -m browser",
    ],
}

# The rest of the workflow, as one line: when it runs, and what it sets for
# all of its jobs or for one.
AROUND_THE_STEPS = (
    "name: CI on: push: branches: [main] pull_request:"
    ' schedule: - cron: "41 5 * * 1" workflow_dispatch:'
    " permissions: contents: read defaults: run: shell: bash"
    " concurrency: group: ci-${{ github.workflow }}-${{ github.ref }} cancel-in-progress: true"
    " jobs: configuration: name: Container and PostgreSQL smoke test"
    " runs-on: ubuntu-latest timeout-minutes: 15 steps:"
    " backend: name: Backend runs-on: ubuntu-latest"
    " defaults: run: shell: bash working-directory: backend steps:"
    " frontend: name: Frontend runs-on: ubuntu-latest"
    " defaults: run: shell: bash working-directory: frontend steps:"
    " browser: name: Page in a browser (Chromium)"
    " runs-on: ubuntu-latest timeout-minutes: 20 steps:"
)

# The advisories the audit accepts because no release fixes them yet, each
# with the package and the locked release it was accepted for.
ACCEPTED = {"GHSA-rr9w-vmjp-9cg9": ("pillow", "13.0.0")}

# Options that decide where and how uv export writes its list, rather than
# which packages it lists.
LAYOUT_FLAGS = {"--frozen", "--locked", "--no-annotate", "--no-hashes", "--no-header"}
LAYOUT_OPTIONS = {"--directory", "--output-file"}

COMMENT = re.compile(r"[ \t]*#")
# A parser directive looks like a comment and is not one: syntax, for example,
# names the image that reads the file.
DIRECTIVE = re.compile(r"[ \t]*#\s*(?:syntax|escape|check)\s*=", flags=re.IGNORECASE)
# The tag and the digest of the image a FROM line names.
IMAGE_VERSION = re.compile(r"^(FROM [\w./-]+)(?::[\w.-]+)?(?:@sha256:[0-9a-f]{64})?(?= |$)")
# A step of the workflow: the line its dash is on and every line indented
# further than the dash.
STEP = re.compile(r"^      - (.*\n(?:(?: {7,}.*)?\n)*)", flags=re.MULTILINE)
# The key of a condition: plain, quoted, with a blank before its colon, or on
# a line of its own after a question mark.
CONDITION = re.compile(r"(?:\? *)?[\"']?if[\"']?\s*(?::|$)")
# The characters besides a line feed that end a line, and a comment, in YAML.
YAML_BREAK = re.compile("[\r\x85\u2028\u2029]")
# The names of the files Compose looks for by itself. It reads the first one
# it finds and merges an override file, if there is one, into it.
COMPOSE_FILE = re.compile(r"(?:docker-)?compose(?:\.override)?\.ya?ml")


def lines_of(path: Path) -> list[str]:
    """Return the lines of a file, ended by a line feed and nothing else, as
    Docker and bash read them. str.splitlines breaks at other characters too,
    and would find an instruction where Docker reads the rest of a comment.

    YAML ends a line at some of them as well, and what reads here as the rest
    of a comment is then a setting, so a file that holds one is refused."""
    text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert not YAML_BREAK.search(text), path
    return text.split("\n")


def spaced(lines: list[str]) -> list[str]:
    """Return the lines that are not blank, with one space for any blanks."""
    return [line for each in lines if (line := re.sub(r"[ \t]+", " ", each).strip(" "))]


def instructions(dockerfile: Path) -> list[str]:
    """Return every instruction of a Dockerfile, each on one line.

    It is read as Docker reads it. A comment line is dropped, inside a
    continued instruction too, unless it is a parser directive. A continued
    line loses its backslash, blank lines after it are skipped and the next
    line follows with nothing in between, so a word split across the two is
    one word again. Blanks are collapsed, and a line of a heredoc counts as
    an instruction.
    """
    kept = [
        line for line in lines_of(dockerfile) if DIRECTIVE.match(line) or not COMMENT.match(line)
    ]
    joined = re.sub(r"(?<!\\)\\[ \t]*\n(?:[ \t]*\n)*", "", "\n".join(kept)).split("\n")
    return [IMAGE_VERSION.sub(r"\1", line) for line in spaced(joined)]


def selection(command: str) -> list[tuple[str, str]]:
    """Return the options of a uv export that choose what it lists, each with
    its value, if it takes one."""
    words = shlex.split(command)[2:]
    chosen: list[tuple[str, str]] = []
    while words:
        option = words.pop(0)
        value = words.pop(0) if words and not words[0].startswith("-") else ""
        if option not in LAYOUT_FLAGS | LAYOUT_OPTIONS:
            chosen.append((option, value))
    return sorted(chosen)


def steps() -> list[list[str]]:
    """Return every step of the CI workflow, each setting and each command of
    its script on one line.

    A command is read as bash reads it: a backslash that ends a line joins it
    to the next one with nothing in between, and a comment is dropped, unless
    it cuts a command short, which then shows it.
    """
    found: list[list[str]] = []
    for block in STEP.findall("\n".join(lines_of(WORKFLOW))):
        joined: list[str] = []
        begun = ""
        for line in block.split("\n"):
            comment = COMMENT.match(line) is not None
            if line.endswith("\\") and not comment:
                begun += line[:-1]
            elif begun or not comment:
                joined.append(begun + line)
                begun = ""
        found.append(spaced(joined))
    return found


def step(name: str) -> list[str]:
    """Return what follows the name of the one step that has it."""
    (found,) = [lines[1:] for lines in steps() if lines[0] == f"name: {name}"]
    return found


def workflow_exports() -> dict[str, list[list[tuple[str, str]]]]:
    """Return, for each step of the CI workflow that runs uv export, what each
    of its exports selects."""
    exports: dict[str, list[list[tuple[str, str]]]] = {}
    for lines in steps():
        for line in lines:
            if "uv export" in line:
                name = lines[0].removeprefix("name: ")
                exports.setdefault(name, []).append(selection(line[line.index("uv export") :]))
    return exports


@pytest.mark.parametrize("name", EXPECTED)
def test_an_image_is_built_by_these_instructions_alone(name: str) -> None:
    """No package but the project goes into an image, or into building it,
    unless uv.lock or package-lock.json records it with its hash."""
    assert instructions(REPOSITORY / name) == EXPECTED[name]


@pytest.mark.parametrize("edit", EDITS)
def test_an_edit_that_changes_what_an_image_holds_is_noticed(edit: str, tmp_path: Path) -> None:
    """A command that installs something need not name pip or uv, so what is
    checked has to change with each of these edits."""
    name, old, new = EDITS[edit]
    text = (REPOSITORY / name).read_text(encoding="utf-8")
    assert text.count(old) == 1
    edited = tmp_path / "Dockerfile"
    edited.write_text(text.replace(old, new), encoding="utf-8")
    assert instructions(edited) != EXPECTED[name]


def test_ci_asks_each_image_that_holds_the_page_for_every_language() -> None:
    """Both images build the page, and each serves its files in its own way."""
    asked = "python backend/tests/served_languages.py http://127.0.0.1:{}"
    demo = step("Smoke-test the single-container image")
    assert demo.index(asked.format(8001)) < demo.index("docker rm --force demo")
    assert asked.format(3000) in step("Verify API and frontend health")


def test_compose_and_fly_run_the_images_as_they_are_built() -> None:
    """A setting can name another Dockerfile, or start a container with a
    command that installs something first, so any setting that is not listed
    here has to be looked at."""
    compose = "\n".join(lines_of(REPOSITORY / "docker-compose.yml"))
    (backend,) = re.findall(r"^  backend:\n((?:(?: {4,}.*)?\n)*)", compose, flags=re.MULTILINE)
    assert backend.startswith("    build:\n      context: ./backend\n    environment:\n")
    settings = re.findall(r"^    ([^\s#][^:]*):", backend, flags=re.MULTILINE)
    assert settings == ["build", "environment", "ports", "depends_on", "healthcheck", "restart"]
    fly = tomllib.loads((REPOSITORY / "fly.toml").read_text(encoding="utf-8"))
    assert fly.keys() == {"app", "primary_region", "build", "env", "http_service", "vm"}
    assert fly["build"].keys() == {"args"}


def test_the_repository_holds_no_other_file_that_compose_reads() -> None:
    """Compose prefers a compose.yaml to docker-compose.yml, and an override
    file can change every setting the test above reads. A developer's own,
    which git does not track, is theirs."""
    if not (REPOSITORY / ".git").exists():
        pytest.skip("not a git checkout, so nothing tells which files are tracked")
    tracked = subprocess.run(
        ["git", "ls-files"],  # noqa: S607 -- whichever git is on the path
        cwd=REPOSITORY,
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout.splitlines()
    assert [name for name in tracked if COMPOSE_FILE.fullmatch(name)] == ["docker-compose.yml"]


def test_the_lock_holds_the_build_requirements() -> None:
    """The build group is what the images build the project with, so it has
    to be exactly what the project asks its builder for."""
    pyproject = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    groups = pyproject.get("dependency-groups", {})
    assert groups.get("build") == pyproject["build-system"]["requires"]


def test_the_wheel_holds_the_project_and_nothing_else() -> None:
    """An image installs the project's wheel last, so any other file in it
    goes beside the locked packages or over them. setuptools builds it, not a
    backend kept in the repository, and from the project's package alone."""
    pyproject = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["build-system"].keys() == {"requires", "build-backend"}
    assert pyproject["build-system"]["build-backend"] == "setuptools.build_meta"
    package = "electrical_asset_validator"
    assert pyproject["tool"]["setuptools"] == {
        "packages": {"find": {"where": ["src"], "include": [package, f"{package}.*"]}},
        "package-data": {package: ["fonts/*"]},
    }


def test_the_lock_names_only_pypi() -> None:
    """uv lock --check passes a lock that names another index for a package or
    another address for a file, and uv sync downloads from that address."""
    lock = tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))
    for package in lock["package"]:
        name = package["name"]
        if name == "electrical-asset-validator":
            assert package["source"] == {"editable": "."}
            continue
        assert package["source"] == {"registry": "https://pypi.org/simple"}, name
        files = [*package.get("wheels", []), *([package["sdist"]] if "sdist" in package else [])]
        assert files, name
        for file in files:
            assert file["url"].startswith("https://files.pythonhosted.org/packages/"), file["url"]
            assert re.fullmatch(r"sha256:[0-9a-f]{64}", file["hash"]), file["url"]


def test_ci_audits_and_checks_what_the_images_export() -> None:
    """The audit has to read the two lists the images install from, the image
    check the first of them, and the backend job has to test on both."""
    image = selection(EXPORT_IMAGE)
    build = selection(EXPORT_BUILD)
    assert workflow_exports() == {
        "Check that each image holds exactly the locked set": [image, image],
        "Install backend": [sorted([*image, ("--group", "build"), ("--extra", "dev")])],
        "Audit what the images install": [image, build],
        # The browser job tests on what the backend job does, and Playwright.
        "Install backend with the browser group": [
            sorted([*image, ("--group", "build"), ("--extra", "dev"), ("--group", "browser")])
        ],
    }


@pytest.mark.parametrize("name", STEPS)
def test_ci_builds_installs_and_audits_with_exactly_these_commands(name: str) -> None:
    """These commands decide what the audits read and ask, what the backend
    job tests on and which images are checked, so none may change unnoticed."""
    assert step(name) == STEPS[name]


def test_an_accepted_advisory_goes_when_its_package_moves() -> None:
    """The audit accepts no advisory but the ones listed above, each only
    while the lock holds the release it was accepted for, so the update that
    fixes one has to take it out of the audit as well."""
    commands = "\n".join(line for lines in steps() for line in lines)
    assert re.findall(r"--ignore-vuln[ =]([\w-]+)", commands) == list(ACCEPTED)
    lock = tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))
    for name, version in ACCEPTED.values():
        assert {each["version"] for each in lock["package"] if each["name"] == name} == {version}


def test_ci_runs_every_job_on_every_event() -> None:
    """GitHub counts a skipped job as a success, and what is set for a job or
    for the whole workflow reaches every step below it: one variable is
    enough to send the audit to another address."""
    outside = STEP.sub("", "\n".join(lines_of(WORKFLOW))).split("\n")
    kept = spaced([line for line in outside if not COMMENT.match(line)])
    assert " ".join(kept) == AROUND_THE_STEPS


def test_no_step_of_ci_is_skipped_or_fails_quietly() -> None:
    """Only the two audits, which run even after another step has failed, and
    the clean-up of the stack carry a condition."""
    lines = [line for lines in steps() for line in lines]
    conditions = {line for line in lines if CONDITION.match(line)}
    assert conditions == {"if: always()", "if: ${{ !cancelled() }}"}
    assert [line for line in lines if "continue-on-error" in line or "|| true" in line] == []


def test_no_step_of_ci_hands_variables_or_programs_to_the_next() -> None:
    """What a step writes to these two files reaches every step after it in
    the job: a variable can send the audit to another address, and a directory
    on the path can put another docker or python first."""
    lines = [line for lines in steps() for line in lines]
    assert [line for line in lines if "GITHUB_ENV" in line or "GITHUB_PATH" in line] == []
