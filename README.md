# Electrical Asset Validator

Electrical Asset Validator is a self-hosted web application for validating
CSV and XLSX electrical asset registers. You upload an asset register, it
tells you what's wrong with it, and it can diff two revisions so you see what
changed. Findings are reported per row, and results can be downloaded as PDF
or XLSX reports.

[**Try the live demo**](https://electrical-asset-validator.fly.dev/) - a small
public instance loaded with fictional sample data. Anything you upload is
wiped when it restarts.

There is also a [short demo video](https://github.com/NishikawaButterfly/electrical-asset-validator/releases/download/v0.1.0/validator-demo.mp4)
of the whole flow, from mapping nonstandard columns to comparing revisions.

This README covers what the software is and how it is built. If instead you have
a register to certify, the [**user manual**](docs/user-guide/README.md) covers
every operation from the other side: supported files, column mapping, the quality
score, a reference for every rule the engine can report with its exact message
and how to fix the source data, revision comparison, both report exports,
retention, limits, troubleshooting, and a worked handover from first upload to
exported evidence.

## Problem

Electrical asset registers move between design, commissioning, and operations
teams as spreadsheets. Duplicate tags and missing panel references are easy
to miss in a long register. So are invalid ratings. Changes between revisions
are even easier to miss, and bad data weakens any analysis built on top of it.

This project is a data-quality gate for that handover. It checks a narrow
tabular contract and explains every finding. Revisions are compared by stable
asset tag. It supports engineering review. It does not certify an electrical
design, and it does not replace applicable codes, calculations, or site
verification.

## Features

- Upload CSV or XLSX files. Both go through the same documented nine-column
  contract: required fields, duplicate tags, formats, and numeric ranges.
- Errors and warnings come with the row and field they refer to, and with the
  value that the rule rejected.
- A result says first whether the register can be accepted, which is when no
  error was found, whatever its score. The page, its history, the API and both
  reports say the same.
- Compare two revisions to get added, removed, and modified assets, plus
  field-level change details keyed by `asset_tag`.
- Past validations stay retrievable through a versioned API.
- The page can be read in eleven languages: English, Spanish, Simplified
  Chinese, Arabic (from right to left), German, Hindi, Thai, Polish, French,
  Russian and Japanese. The reports, the API, the documents and the text that
  the server sends stay in English. The [manual](docs/user-guide/04-uploading.md#the-language-of-the-page)
  has the details.
- Reports download as PDF or XLSX. Both say when the run was made and by which
  version of the software. The PDF numbers its pages. It shows Latin, Greek and
  Cyrillic text, and says so when a register has text that it cannot show.

The frontend is a responsive React app. The backend is a FastAPI service with
an OpenAPI schema. Docker Compose runs the whole stack with PostgreSQL and
health checks, and fictional sample data is included so you can try it
without a real register.

## Product preview

![The result of a sample register: a score of 58.2, 7 errors and 5 warnings, and the first findings with their rows, values and suggestions](assets/screenshots/validation.jpg)

The picture is of version 0.3.0. A result now starts with whether the register
can be accepted, and the score has no word beside it.

## Architecture

```mermaid
flowchart LR
    User["Engineer or data manager"]
    UI["React + TypeScript UI<br/>Nginx"]
    API["FastAPI validation API"]
    Engine["CSV / XLSX parser<br/>Rule and diff engine"]
    DB[("PostgreSQL")]
    Reports["PDF / XLSX reports"]

    User --> UI
    UI -->|"/api/v1"| API
    API --> Engine
    API --> DB
    API --> Reports
    Reports --> API
```

The production frontend makes same-origin `/api/` requests, which Nginx
proxies to the backend. Parsing, normalization, validation, comparison, and
report generation all happen in the backend. See
[`docs/architecture.md`](docs/architecture.md) for boundaries, request flows,
and operational decisions.

## Data contract

Inputs may be UTF-8 CSV files or XLSX workbooks, and they must include all
nine canonical columns. Header matching normalizes case, surrounding
whitespace, spaces, and hyphens. This snake_case header row is the
recommended form:

```csv
asset_tag,asset_name,asset_type,location,panel_tag,circuit_ref,voltage_v,power_kw,status
```

| Field | Type | Description |
| --- | --- | --- |
| `asset_tag` | string | Required stable identifier, unique within a revision |
| `asset_name` | string | Required human-readable asset name |
| `asset_type` | string | Required organization-defined asset category |
| `location` | string | Required physical or functional location |
| `panel_tag` | string | Upstream panel identifier; required where a parent panel applies |
| `circuit_ref` | string | Circuit or feeder reference; required where a parent circuit applies |
| `voltage_v` | decimal | Required voltage in volts; greater than 0 and at most 1,000,000 |
| `power_kw` | decimal | Required rated power in kilowatts; from 0 to 1,000,000 |
| `status` | string | `active`, `standby`, `maintenance`, or `decommissioned` |

Nonstandard headers do not have to be renamed in the source file. When a
header cannot be matched, the upload form offers to map it to one of the
missing canonical fields. The comparison form does the same for its two
files. The API accepts the same mapping in
[optional form fields](#api-summary).

An XLSX formula is read as the result its authoring application stored, so a
register whose ratings are calculated validates on its numbers. Nothing is
evaluated here. A workbook written programmatically and never opened by a
spreadsheet application stores no results, and is rejected with one message
naming the count and the first such cell rather than reporting an empty cell on
every row.

Uploads are limited to 10 MiB by default, 50,000 non-empty data rows,
64 columns, and 32,767 characters per cell. XLSX workbooks get extra safety
limits on expanded archive size and compression ratio, and their used range
may not extend beyond source row 250,000. A validation returns at most 10,000
finding details: 9,999 findings and a notice. Its metrics and quality score
still count every finding. A list that is cut keeps errors before warnings, and
warnings before information, and is in that order. Its last detail is the
notice, which says how many findings of each severity were found and how many
are listed. The decision at the top of the result gives both numbers for the
errors. The search for typos
makes at most 250,000 comparisons, and the result says how many values it did
not get to. A comparison of two revisions is rejected when it would produce
more than 10,000 added, removed, or field-change details. Blank CSV lines are
skipped, but findings still report the original source row numbers.

The complete baseline rule catalogue is in
[`docs/rules.md`](docs/rules.md).

## Run with Docker

Prerequisites: Docker Engine with Docker Compose v2. Without Docker, a release has
the files that a computer with Python needs, with a signature that shows where they
were built: see [Releases](docs/releases.md).

The development defaults bind published ports to `127.0.0.1` and start the
whole stack with one command:

```bash
docker compose up --build
```

Open:

- web application: <http://localhost:3000>
- API documentation: <http://localhost:8000/docs>
- health endpoint: <http://localhost:8000/api/v1/health>

These addresses are served by the stack you just started, so they only respond
while `docker compose up` is running.

The backend image installs exactly the runtime packages pinned in
`backend/uv.lock`, builds the project with the setuptools the lock pins, and
stops if that file no longer matches `backend/pyproject.toml`. See
[Dependencies](#dependencies).

To customize ports or credentials:

```bash
cp .env.example .env
docker compose up --build
```

The values in `.env.example` are local-development defaults. Change the
database password and configure `BIND_ADDRESS` deliberately before any shared
or persistent deployment. Stop the stack with `docker compose down`; add
`--volumes` only when you intentionally want to delete the local PostgreSQL
data.

## Updating

Make a backup before you update. With the stack running, and with your own
names if you changed them in `.env`:

```bash
docker compose exec -T postgres pg_dump --username asset_validator asset_validator > backup.sql
```

Check that the file is not empty. With SQLite, stop the application and copy
the database file.

Then get the new version and start it, with `docker compose up --build` for
Docker Compose. At start the backend brings the tables of an older database
up to date, one made by 0.1.0 or 0.2.0 included, and keeps the runs in it.
The update is one transaction: if it fails, the database stays as it was and
the backend does not start. Version 0.1.0 did not store which session made a
run, so its runs stay in the database but no history shows them.

The backend does not start with a database that a later version has changed;
0.1.0 and 0.2.0 do not check this. Nothing takes an update back: the way back
is the backup, which does not hold the runs made after it. Get the earlier
version, delete the database and restore the backup:

```bash
docker compose down --volumes
docker compose up --detach --wait postgres
docker compose exec -T postgres psql --username asset_validator asset_validator < backup.sql
docker compose up --build
```

With SQLite, put the copy back in place of the database file.

## Local development

### Backend

Python 3.12 or newer is required.

```bash
cd backend
python -m venv .venv
# Activate .venv with the command for your shell.
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m uvicorn electrical_asset_validator.main:app --reload
```

The backend defaults to a local SQLite database when
`EAV_DATABASE_URL` is not set. Run its tests with:

```bash
cd backend
python -m pytest
```

That install resolves the ranges in `pyproject.toml`, so it can pick newer
releases than the ones CI tests and the images ship. With
[uv](https://docs.astral.sh/uv/), this installs exactly the locked set, the
dev extra included, into `.venv` instead; prefix the commands above with
`uv run`:

```bash
cd backend
uv sync --locked --extra dev
uv run pytest
```

The tables are made by the revisions in
`backend/src/electrical_asset_validator/migrations/versions`, which
[Alembic](https://alembic.sqlalchemy.org/) applies in order. To change a
table, change `models.py` and add a revision after the last one; do not edit
one that has been released. SQLite cannot make some changes in place and
needs Alembic's batch mode for them, as in revision 0002. The tests fail
while the revisions and the models describe different columns or indexes.

### Frontend

Node.js 22 or newer is recommended.

```bash
cd frontend
npm ci
npm run dev
```

Vite serves the app at <http://localhost:5173> and proxies `/api` to
`http://localhost:8000` by default. Override the proxy with
`VITE_API_PROXY_TARGET`.

Frontend quality checks:

```bash
cd frontend
npm run lint
npm run test
npm run build
```

The sentences of the page are in `frontend/src/locales`, one file for each
language. `en.json` is the source and is part of the script; the page asks for
another file when its language is chosen. The unit tests compare every file
with the English one, and fail when the source of the page holds a sentence
that is not an entry of `en.json`.

One CI job goes through the main views of the built page in Chromium, in each
language, and keeps a picture of each one as the artifact
`page-in-each-language`. To run it here, install the `browser` group of the
backend and the browser it names:

```bash
cd frontend
VITE_PUBLIC_DEMO=true npm run build
cd ../backend
uv sync --locked --extra dev --group browser
uv run playwright install chromium
PAGE_BROWSER_REQUIRED=1 uv run pytest -m browser
```

## Dependencies

`backend/pyproject.toml` declares the ranges the backend accepts, and
`backend/uv.lock` pins one version inside them for every package: the
runtime dependencies the images ship, the pip they install and the
setuptools they build the project with, the dev extra CI installs, and the
tool that lists the packages of a release. uv
generates the lock from `pyproject.toml` and records, for every pinned
version, the sha256 of each file PyPI serves for the Pythons the project
supports. One resolution covers every platform and every one of those
Pythons, the images' CPython 3.12 on Linux among them.

Both images that install the backend, the compose image and the
single-container image the public demo is deployed from, export two lists
from the lock with uv in a build stage of their own: the runtime
dependencies, plus pip itself through the `image` dependency group, and the
project's one build requirement, setuptools, through the `build` group. A
second stage installs the build list and builds the project's wheel with it,
without build isolation or a package index, and the image installs the
runtime list and then that wheel, which holds the project's own package and
no other directory under `backend/src`. Both lists go in with
`--no-deps --require-hashes --only-binary=:all:`, so every file is checked
against the lock, pip resolves nothing, and nothing from the lock is built
from source; `pip check` then confirms that every requirement is met. The
export runs with `--locked`, so a lock that no longer matches the
requirements in `pyproject.toml` stops the build. uv comes from its own
image, pinned by digest, and never reaches the image that runs. The frontend
images install `frontend/package-lock.json` with `npm ci`, and the root
`.dockerignore` keeps what a working tree has installed or built out of the
single-container image.

`backend/tests/test_images.py` lists every instruction of both Dockerfiles,
and every command of the CI steps that build the images and check what they
hold, and of those that check, install and audit the lock. A change to one
of them has to be made there as well, except to the tag or digest of an image
a Dockerfile starts from.

After changing a requirement in `pyproject.toml`, regenerate the lock and
commit both files:

```bash
cd backend
uv lock
```

To move locked packages to newer releases inside the ranges:

```bash
cd backend
uv lock --upgrade-package fastapi   # one package
uv lock --upgrade                   # all of them
```

Use the uv release that the `uv` stage of `backend/Dockerfile` names; CI
reads it from there. `uv lock --check` fails when the lock is stale, but it
compares only the requirements in `pyproject.toml`, so a lock in which a
package, a marker, an address or a hash was changed by hand still passes. CI
therefore runs `uv lock --check --refresh --no-build` as well, which resolves
everything again from PyPI at the locked versions and fails when the result
is not the committed lock. That also happens once PyPI has a new file for a
locked release, and `uv lock --refresh` then records it. Both run on every
pull request, every push to `main` and every Monday.

Dependabot proposes these updates every week, along with those for the
frontend, the workflow actions and the base images (`.github/dependabot.yml`):
minor and patch releases in groups, and openpyxl and sqlalchemy one release
at a time. A major release comes in a pull request of
its own on a run when its group has no open pull request; while the group's
pull request is open, Dependabot holds the majors of every package the group
covers, and once a package has a new major, its minor and patch releases stop
until that major is merged or ignored. The workflow names every action by the
commit of a release, with the release in a comment, and Dependabot moves the
two together. Node and Python move by hand, in one change to
`.github/workflows/ci.yml`, every Dockerfile that uses the image and, for
Node, `@types/node`; `backend/tests/test_versions.py` fails when one place is
left behind.

CI fails on a known advisory. pip-audit checks the two lists the images
install from against OSV, and `npm audit --omit=dev` checks the frontend's
production dependencies, on every pull request, every push to `main` and
every Monday. An advisory that no release fixes yet can be accepted by name
in the backend audit of `.github/workflows/ci.yml`, with the reason and an
end date. From that date the audit fails on it again, and
`backend/tests/test_images.py` fails as soon as the lock moves the package,
so the update that brings the fix has to take the exception out.

CI also checks that each backend image installed from the list CI exports
from the lock itself, that it holds exactly the locked set, and that the
project's wheel brought no file outside the project's own package. An image
keeps the packages it was built with, so a deployment picks up a newer lock
only when its image is rebuilt and redeployed.

## API summary

All application routes are versioned below `/api/v1`.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness and dependency status |
| `GET` | `/config` | Whether the deployment requires a bearer token |
| `POST` | `/validations` | Upload and validate one CSV or XLSX file (`file`) |
| `GET` | `/validations` | List validation runs |
| `GET` | `/validations/{id}` | Retrieve one validation result |
| `GET` | `/validations/{id}/report.xlsx` | Download an XLSX validation report |
| `GET` | `/validations/{id}/report.pdf` | Download a PDF validation report |
| `POST` | `/comparisons` | Compare `before_file` and `after_file` uploads |
| `GET` | `/comparisons` | List comparison runs |
| `GET` | `/comparisons/{id}` | Retrieve one comparison result |
| `GET` | `/comparisons/{id}/report.xlsx` | Download an XLSX comparison report |
| `GET` | `/comparisons/{id}/report.pdf` | Download a PDF comparison report |
| `POST` | `/inspections` | Report an upload's headers and their canonical matches (`file`) |
| `GET` | `/mappings` | List the saved column mappings |
| `POST` | `/mappings` | Save a column mapping under a name (JSON) |
| `DELETE` | `/mappings/{id}` | Delete a saved column mapping |

A `HEAD` request to a `GET` route gets the answer of the `GET` without its body,
after the same checks, also where the backend serves the page. On a route without
`GET` it answers 405.

`POST /validations` and `POST /comparisons` also accept an optional `mapping`
form field: a JSON object of source headers to canonical fields. On a
comparison it applies to both files. When their headers differ, send
`before_mapping` and `after_mapping` instead.

`POST /validations` also accepts an optional `panel_types` form field: a JSON
array of the asset types that are panels in this register, next to the four
built-in words. `POST /mappings` keeps one with a saved mapping. A 422 about
them has `"field": "panel_types"` beside `detail`. See the
[manual](docs/user-guide/03-preparing-a-register.md#getting-the-panel-hierarchy-right).

`POST /mappings` takes `{"name": "...", "mapping": {...}}` and refuses a mapping
that an upload would refuse. A name that is taken, in upper or lower case, answers
409 unless the request has `"replace": true`. To use a saved mapping, send its
`mapping` with an upload. [Chapter 5](docs/user-guide/05-column-mapping.md) of the
manual has the round trip.

Stored runs are scoped to an opaque `eav_session` cookie the API mints on
first use: listings only return the calling session's runs, and another
session's run ids and report URLs answer 404. Saved mappings have the same
scope. Keep a cookie jar
(`curl --cookie-jar`) if you want to fetch a run again after creating it
from the command line.

When `EAV_API_TOKENS` is set, the token replaces the cookie as that scope
key: every data route requires `Authorization: Bearer <token>` (requests
without a valid token get 401), runs are isolated per token with the same
404 discipline, and no cookie jar is needed. `/health` and `/config` stay
open so health checks and token discovery work without credentials. See
[Optional token authentication](#optional-token-authentication).

Interactive request and response schemas are available from `/docs` when
`EAV_DOCS_ENABLED=true`.

## Sample workflow

The files under [`sample-data/`](sample-data/) are fictional. Revisions A
and B form a clean comparison pair, and `invalid-register.csv` contains
deliberate data-quality failures.

Validate the deliberately invalid register:

```bash
curl --fail-with-body \
  -F "file=@sample-data/invalid-register.csv;type=text/csv" \
  http://localhost:8000/api/v1/validations
```

Compare the two revisions:

```bash
curl --fail-with-body \
  -F "before_file=@sample-data/revision-a.csv;type=text/csv" \
  -F "after_file=@sample-data/revision-b.csv;type=text/csv" \
  http://localhost:8000/api/v1/comparisons
```

[`sample-data/README.md`](sample-data/README.md) describes what to expect:
a duplicate tag, missing values, invalid numbers, one removed asset, one
added asset, and several field changes.

For a longer worked example, [`docs/case-study.md`](docs/case-study.md)
follows one register with nonstandard headers from header inspection and
column mapping through validation, corrections, and a clean re-run. The
exported report it produces is committed next to it.

## Project structure

```text
.
├── backend/                 FastAPI service, validation engine, and reports
├── frontend/                React and TypeScript web application
├── sample-data/             Fictional demonstration revisions
├── docs/
│   ├── architecture.md      Runtime boundaries and design decisions
│   ├── case-study.md        Worked example from raw file to clean register
│   ├── releases.md          Files of a release: how to install, check and make them
│   ├── rules.md             Validation and comparison rule catalogue
│   └── user-guide/          User manual, one chapter per operation
├── .github/dependabot.yml   Weekly dependency update pull requests
├── .github/workflows/       Continuous integration, and the files of a release
├── .env.example             Local configuration template
└── docker-compose.yml       Frontend, backend, and PostgreSQL stack
```

## Optional token authentication

Setting `EAV_API_TOKENS` to one or more comma-separated tokens switches the
API from open to authenticated: every data route then requires
`Authorization: Bearer <token>`, and stored runs are keyed to the token that
created them, so one team's validations, comparisons, and reports are
invisible to every other token (missing runs and foreign runs both answer
404). Only a SHA-256 of each token is stored with a run, never the token
itself. Leaving the variable empty keeps today's open, session-scoped
behavior, so the local workflow loses nothing.

Be honest about what this is:

- Tokens are shared secrets, not user accounts. Everyone holding a token
  shares one pool of runs; there are no names, roles, or audit trails, and
  rotating a token orphans the runs and column mappings
  created with it.
- TLS termination is the deployer's responsibility. A bearer token on plain
  HTTP is readable in transit; put the stack behind an HTTPS-terminating
  gateway before sending real tokens over a network.

With Docker Compose, set the tokens in `.env` (see `.env.example`):

```bash
EAV_API_TOKENS=alpha-team-token,beta-team-token
```

On Fly.io, keep tokens out of `fly.toml` and use a secret:

```bash
fly secrets set EAV_API_TOKENS=alpha-team-token,beta-team-token
```

The public demo deliberately runs without tokens: it is meant to be opened
by anyone, and the 30-minute retention window plus per-browser-session
scoping already protect it. The web UI asks for the token only when the
backend reports that authentication is enabled, and keeps it in browser
localStorage.

## Privacy and security

- This repository does not intentionally add telemetry, analytics, or
  third-party upload services.
- In the self-hosted stack, uploaded register data is processed by the
  configured backend, and results may be stored in its database.
- Stored runs are isolated per browser session with a random httponly
  cookie: one session cannot list or fetch another session's validations,
  comparisons, or reports. This is scoping, not authentication - anyone
  holding the cookie value holds the session, and a database administrator
  can read everything.
- `EAV_API_TOKENS` optionally requires a shared bearer token on every data
  route and isolates stored runs per token. Tokens are hashed at rest, but
  uploaded register data is not; a database administrator can still read
  results, just not the tokens.
- `EAV_DEMO_RETENTION_MINUTES` deletes stored runs after the configured
  window, and saved mappings that long after they were last saved; the public
  demo runs with 30 minutes. The default of `0` keeps both until the operator
  deletes them.
- The single-container image takes two build arguments for a notice above the
  page. `VITE_PUBLIC_DEMO=true` shows the notice of a public demo, which the
  page writes in the language of the reader with the minutes of
  `EAV_DEMO_RETENTION_MINUTES`; `fly.toml` sets it. `VITE_DEMO_NOTICE` shows a
  sentence of your own instead, as you wrote it, in every language.
- A saved mapping stores the name it was given and the headers it maps, with the
  scope of the runs. An owner can keep 50.
- Asset registers can reveal operational infrastructure. Access control,
  retention, backups, encryption, and incident procedures are up to the
  operator.
- The local stack has no TLS, and authentication is off unless
  `EAV_API_TOKENS` is set. Put it behind a trusted HTTPS gateway before
  exposing it to a network; bearer tokens on plain HTTP are readable in
  transit. Compose binds published ports to loopback by default.
- The backend images install nothing but hash-pinned packages from
  `backend/uv.lock` and the project's own wheel, built with the locked
  setuptools. CI fails on a known advisory in those packages, unless no
  release fixes it yet and the workflow accepts it by name, or in the
  frontend's production dependencies, every Monday as well as on every
  change. The base images' operating-system packages, the Python interpreter
  and nginx are not audited. Neither are the C libraries that wheels bundle,
  such as the OpenSSL in psycopg-binary: an advisory against one reaches the
  audit only once it is published against the Python package. See
  [Dependencies](#dependencies).
- Do not use the fictional sample data as an engineering design basis.

## Decisions

CSV and XLSX go through exactly the same rules. There are no format-specific
business rules, so the same register produces the same results either way,
and both formats fit the tools registers actually get handed over in.

Comparison identity comes from `asset_tag`. If a tag changes, the diff shows
a removal plus an addition. The tool does not try to guess renames.

All rules live server-side. Validation and the generated reports share one
implementation.

Processing is synchronous and deliberately bounded. FastAPI runs upload work
in worker threads, and the explicit caps on compressed size, expanded size,
rows, columns, cells, findings, typo comparisons, and comparison details keep a
request predictable for this MVP.

Same-origin frontend, so no environment-specific hostnames end up in the
browser bundle.

## Current limitations

- Input is CSV and XLSX only. Legacy XLS and arbitrary workbook layouts are
  not supported.
- No formula engine. XLSX formulas are read from the results the authoring
  application stored, so a workbook that has never been calculated is rejected
  instead of guessed at.
- No multi-sheet import workflow.
- Asset types are free text rather than a managed taxonomy.
- Everything happens inside the request lifecycle: at most 50,000 non-empty
  rows per file, at most 10,000 validation finding details (9,999 findings,
  errors kept first, and the notice that the list was cut), and comparisons
  are rejected above 10,000 details. There are no asynchronous jobs, no
  pagination for result details, and no object storage.
- No user accounts, role model, or approval workflow. The optional
  `EAV_API_TOKENS` bearer tokens are shared secrets: everyone with a token
  shares one pool of runs, rotating a token orphans its runs, and there is
  no way to share a single run across tokens or sessions. With auth off,
  losing the session cookie orphans that session's runs the same way. Saved
  column mappings share the fate of the runs.
- Renamed asset tags are not inferred.
- The baseline rules check data quality, not electrical-code compliance or
  engineering correctness.
- Production TLS, secret management, backups, and monitoring are the
  deployment's responsibility, not the app's. A start updates the tables of
  an older database and makes no backup first; see [Updating](#updating).

## Roadmap

Things I'd like to add eventually: real user accounts and roles on top of
the shared-token authentication.
Asynchronous processing for registers too big for the current limits would
come after that. No promises on timing.

[CHANGELOG.md](CHANGELOG.md) lists what changed in each release.

## Contributing

[Contributing](CONTRIBUTING.md) says how to report a wrong result and how to propose a
change.

## License

Released under the [MIT License](LICENSE). The fonts of the PDF report, DejaVu
Sans, have [their own license](backend/src/electrical_asset_validator/fonts/LICENSE).
The built page holds the code of React, and serves its license at `/licenses.md`.
