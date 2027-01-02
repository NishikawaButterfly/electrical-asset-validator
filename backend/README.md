# Electrical Asset Validator API

FastAPI backend for validating CSV/XLSX asset registers, comparing revisions,
storing validation history, and exporting Excel/PDF reports.

## Local development

Python 3.12 or newer is required.

```bash
python -m venv .venv
python -m pip install -e ".[dev]"
python -m pytest
uvicorn electrical_asset_validator.main:app --reload
```

The API is available at `http://localhost:8000/api/v1`. Interactive API
documentation is available at `/docs`.

## Dependencies

The ranges in `pyproject.toml` say what the backend accepts. `uv.lock` pins
what the images install and the setuptools they build the project with, with
the hash of every file, and has to be regenerated with `uv lock` whenever a
requirement changes; `uv lock --check` fails while it is stale. The `build`
dependency group has to stay equal to `[build-system].requires`, and
`tests/test_images.py` fails when the two differ, or when an instruction of a
Dockerfile that installs the backend changes, image tags and digests aside,
and the list there does not. `pip install -e ".[dev]"` resolves the ranges
and can pick newer releases than the lock, while
`uv sync --locked --extra dev` installs exactly the locked set. The
repository README explains how the images install the lock and how it is kept
current.

## Configuration

Settings use the `EAV_` prefix:

| Variable | Default | Purpose |
| --- | --- | --- |
| `EAV_DATABASE_URL` | `sqlite:///./electrical_asset_validator.db` | SQLAlchemy database URL |
| `EAV_MAX_UPLOAD_MB` | `10` | Maximum size of each uploaded file |
| `EAV_DEMO_RETENTION_MINUTES` | `0` | Delete stored runs older than this many minutes, and saved mappings not saved again for as long; `0` keeps them |
| `EAV_API_TOKENS` | empty | Comma-separated shared bearer tokens; empty leaves the API open with session-cookie scoping |
| `EAV_DOCS_ENABLED` | `true` | Enable OpenAPI browser pages |
| `EAV_CORS_ORIGINS` | localhost origins | JSON array of allowed web origins |

For PostgreSQL, use a URL such as
`postgresql+psycopg://validator:validator@db:5432/validator`. Tables are created
idempotently when the application starts. Secrets belong in environment
variables; they are never stored in validation records.

## Canonical columns

`asset_tag`, `asset_name`, `asset_type`, `location`, `panel_tag`,
`circuit_ref`, `voltage_v`, `power_kw`, and `status`.

CSV files must be UTF-8 compatible. XLSX workbooks use the first worksheet.
Header spelling is normalized for casing, spaces, and hyphens, but canonical
snake_case headers are recommended.

The parser accepts at most 50,000 non-empty rows, 64 columns, and 32,767
characters per cell. XLSX inputs also have archive-entry, expanded-size,
compression-ratio, and source-row-extent limits; the used range may not extend
beyond row 250,000. Blank CSV lines are ignored while subsequent findings
retain their original source row numbers. Validation output is capped at
10,000 finding details: 9,999 findings and a notice, and a list that is cut
keeps errors before warnings. Summary metrics, invalid-row counts, and the
quality score still account for all detected findings. `can_be_accepted` is
`true` exactly when `error_count` is 0, and the score plays no part in it. It is
derived from the stored count and is not a column. The search for typos makes at
most 250,000 comparisons, and the result says how many values it did not get
to. Comparisons of two revisions that would exceed 10,000 detailed changes are
rejected with a clear error.

Upload request bodies are counted before multipart parsing. The configured
per-file limit therefore also bounds temporary spooling, including chunked
requests and unrecognized multipart fields.

## Main routes

- `GET /api/v1/health`
- `GET /api/v1/config`
- `POST /api/v1/validations` with multipart field `file`, and optionally
  `mapping` and `panel_types`
- `GET /api/v1/validations`
- `GET /api/v1/validations/{id}`
- `GET /api/v1/validations/{id}/report.xlsx`
- `GET /api/v1/validations/{id}/report.pdf`
- `POST /api/v1/comparisons` with multipart fields `before_file` and
  `after_file`, and optionally `mapping`, or `before_mapping` and
  `after_mapping`
- `GET /api/v1/comparisons`
- `GET /api/v1/comparisons/{id}`
- `GET /api/v1/comparisons/{id}/report.xlsx`
- `GET /api/v1/comparisons/{id}/report.pdf`
- `POST /api/v1/inspections` with multipart field `file`; the answer has its
  headers and the canonical fields that they match
- `GET /api/v1/mappings`
- `POST /api/v1/mappings` with JSON: `name`, `mapping`, and optionally
  `panel_types` and `replace`
- `DELETE /api/v1/mappings/{id}`

Each `GET` route also takes `HEAD`, with the same checks, and answers it without the
body. With `EAV_STATIC_DIR` the page never answers an address below `/api`: the API
answers there as it does without the page, and refuses what it does not have.

## Saved mappings

The table `saved_mappings` holds each mapping with the scope key of its owner, as
a run does. No other table refers to it. `POST /mappings` checks the mapping with
the function that checks the mapping of an upload, and stores the headers as they
were sent. The body may have 64 KiB, and an owner may keep 50 mappings. The
number is counted before the write, so requests at the same moment can pass it by
a few.

A name is unique for its owner without regard to case. `name_key` holds the name
after Python's `str.casefold` and Unicode normalization form C, and the unique
constraint is on that column. So SQLite and PostgreSQL agree on names such as
`Ñandú` and `ÑANDÚ`.

## Optional token authentication

`EAV_API_TOKENS` accepts one or more comma-separated tokens
(`alpha-token,beta-token`); empty entries are rejected at startup with a
clear error. When any tokens are configured:

- Every data route (validations, comparisons, reports, inspections, mappings)
  requires `Authorization: Bearer <token>` and answers 401 with a
  `WWW-Authenticate: Bearer` challenge otherwise. `GET /health` and
  `GET /config` stay open: orchestrator health checks and the frontend's
  auth discovery must work before credentials exist, and neither route
  exposes stored data.
- The token replaces the session cookie as the scope key for stored runs.
  Runs created with one token answer 404 to every other token, exactly as
  session scoping treats a foreign session. The cookie is neither read nor
  set in this mode, so API clients need no cookie jar.
- Runs store a SHA-256 of the token (`token:<hex>` in the existing
  `session_token` column), never the raw token, so a database dump cannot
  leak working credentials. Consequence: rotating a token orphans the runs
  and column mappings created with it.
- Token comparison uses `secrets.compare_digest` against every configured
  token so response timing does not leak partial matches.
- `GET /config` reports `"auth_required": true` so the web UI knows to
  ask for a token. Its other field, `retention_minutes`, is the value of
  `EAV_DEMO_RETENTION_MINUTES`.

Tokens are shared secrets, not user accounts: there is no per-user
identity, role model, or audit trail, and everyone holding a token shares
one pool of runs. Transport security is the deployer's job - terminate TLS
in front of the API before sending real tokens over a network. With
`EAV_API_TOKENS` unset, behavior is exactly the pre-token, session-scoped
behavior described below.

## Session scoping

With `EAV_API_TOKENS` unset (the default), stored runs are keyed to an
opaque `eav_session` cookie (httponly, random, minted on first use).
Listings return only the calling session's
runs, and fetching another session's run or report returns 404. This is
isolation between browser sessions, not authentication: anyone who has
the cookie value has the session. API clients that want to read a run
back later must keep a cookie jar, for example
`curl --cookie-jar cookies.txt` on the create and
`curl --cookie cookies.txt` on the fetch. The runs of 0.1.0 have no
session. The update at start keeps them with the owner
`none:made-by-0.1.0`, which no cookie or token stands for, so no history
lists them. A database to which `session_token` was added by hand counts
as one of 0.2.0: the update does not add an index that it lacks.

When `EAV_DEMO_RETENTION_MINUTES` is set above zero, runs older than the
window are deleted together with their findings and diffs, and so are the
mappings that were last saved before it. The sweep is
lazy: it happens at the start of the next API request rather than on a
scheduler, so an idle instance deletes expired data as soon as anything
(including a health check) touches the API again.
