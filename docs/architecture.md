# Architecture

## Context

Electrical Asset Validator is a small self-hosted web application for checking
CSV and XLSX asset registers and comparing controlled revisions. The browser
provides the workflow, the API owns parsing and business rules, and PostgreSQL
stores validation and comparison results.

```mermaid
flowchart LR
    User["Engineer or data manager"]
    Browser["React web application"]
    API["FastAPI service"]
    Rules["CSV / XLSX parser and rule engine"]
    Reports["PDF and XLSX report builders"]
    DB[("PostgreSQL")]

    User -->|"Uploads and reviews"| Browser
    Browser -->|"/api/v1 over HTTP"| API
    API --> Rules
    API --> Reports
    API -->|"Results and metadata"| DB
    API -->|"JSON and report files"| Browser
```

## Runtime topology

Docker Compose runs three services:

1. `frontend` serves the compiled single-page application through Nginx and
   proxies same-origin `/api/` requests to the backend.
2. `backend` exposes FastAPI on port 8000 inside the Compose network.
3. `postgres` provides persistent relational storage through a named volume.

Frontend port 3000 and backend port 8000 are published on `127.0.0.1` by
default. Direct backend access remains convenient for local API development
without exposing the unauthenticated services to the LAN. Production operators
must place the stack behind a trusted TLS gateway before changing
`BIND_ADDRESS`.

## Request flow

```mermaid
sequenceDiagram
    actor User
    participant UI as Browser UI
    participant API as FastAPI
    participant Engine as Validation engine
    participant DB as PostgreSQL

    User->>UI: Select a CSV or XLSX revision
    UI->>API: POST /api/v1/validations (multipart)
    API->>Engine: Parse and validate rows
    Engine-->>API: Normalized rows and findings
    API->>DB: Persist run summary and results
    API-->>UI: Validation response
    UI-->>User: Show errors, warnings, and totals
```

A comparison follows the same boundary but sends `before_file` and
`after_file`, with a column mapping for each file when its headers need one. The
service verifies the canonical schema and stable identity requirements before
matching rows by `asset_tag` and computing field-level differences. The result is
stored with the version of the software that made it, and has the same two report
formats as a validation. Run full validation separately when a revision contains
blocking data-quality failures.

## Component boundaries

### Frontend

- React and TypeScript presentation layer
- CSV and XLSX selection and submission
- validation summary, findings table, and comparison review
- report download links
- no client-side source of truth for engineering rules
- the sentences of the page in eleven languages, one file for each: English is
  part of the script, and another language is a file that the page asks for
  when it is chosen. No call to the API names the language of a reader, and
  the text of the server stays in English.

### Backend

- filename-extension, compressed-size, and expanded-workload checks
- CSV/XLSX decoding, header validation, and row normalization
- deterministic validation and revision comparison
- persistence and report generation
- OpenAPI contract under `/docs` when enabled

### Database

- run metadata and processed results, keyed to an opaque scope key: the
  session cookie value, or a hash of the bearer token when auth is enabled
- saved column mappings, keyed to the same scope key
- health-gated startup in Docker Compose
- persistent named volume for local deployments

Uploaded files and validation results can contain infrastructure information.
By default stored runs are scoped to a random httponly session cookie, so one
browser session cannot list or fetch another's runs or reports; this is
isolation, not authentication. Setting `EAV_API_TOKENS` upgrades that to
mandatory bearer-token authentication: the token replaces the cookie as the
scope key (stored as a SHA-256, so a database dump cannot leak credentials),
requests without a valid token get 401, and one token's runs answer 404 to
every other token. Tokens are shared secrets rather than user accounts, and
TLS in front of the API is the deployer's responsibility.
Saved column mappings have the scope of the runs.
`EAV_DEMO_RETENTION_MINUTES` optionally deletes runs and saved mappings
older than the window, swept lazily on the next API request - the public
demo uses it and deliberately leaves token auth off, since the demo is meant
to be open. Database backups, longer-term retention policy, access
control, and encryption remain deployment responsibilities.

## Key decisions

### Format-neutral tabular contract

CSV is transparent and diffable, while XLSX is common in engineering handovers.
Both formats enter the same narrow column contract and rule engine so results
remain predictable. A column mapping renames headers before the contract is
checked. Complex multi-sheet workflows are deferred.

### A saved mapping is a template, not a reference

A column mapping can be saved under a name and applied to a later file. The page
copies its fields into the choices of the panel, and the upload carries the
mapping itself. The API has no way to run a saved mapping by name, so a run
does not refer to one, and to replace or delete it changes no result.

### Stable tags as identity

`asset_tag` is the only cross-revision key. Names and locations can change,
while identity should not. A future alias workflow may model retagging
explicitly.

### Server-owned rules

Rules run only in the backend so browser behavior cannot diverge from API
results or generated reports. Rule identifiers are stable integration points.
Whether a register can be accepted is such a rule: the API answers it as
`can_be_accepted`, from the stored count of errors, and the page and both reports
show that answer.

### The rejected value is stored with its finding

A finding stores the value that its rule rejected, made ready to show by
`services/finding_value.py`, so the API, the page and both reports show the same
text. The record of the row is not enough: it has `10000000` where the register
says `1e7`. The value is cut to 200 characters, because 10,000 findings may each
be about a cell of 32,767. A character that Python's `str.isprintable` rejects is
written as its escape in a Python string, such as `\x07`. XML does not allow most
control characters, nor U+FFFE and U+FFFF, so the XLSX report writes them in the
same way in each of its cells.

### One embedded font in the PDF report

The PDF report embeds DejaVu Sans, which has the letters of Latin, Greek and
Cyrillic, instead of a font that the reader brings. The two font files are in
the package. reportlab sets glyphs from left to right and does not shape text,
so `services/pdf_text.py` decides from the font's table of characters and from
Unicode properties which characters it can set. It prints U+FFFD for the others,
and the report then points to the XLSX report.

### A PDF report that depends on the run alone

Each page ends with the time of the run in UTC, the version that made the run and
"Page x of y". The version is stored with the run, so an export by a later
version still names the one whose rules made the findings. The time in the
metadata of the file is the time of the run too. The total of pages is known
after the last one, so the report keeps its pages in memory until then and draws
the last line of each at the end, instead of laying out the report twice.

### Synchronous MVP

Uploads are processed within the request lifecycle, with synchronous endpoints
run by FastAPI in worker threads so reading a file, report building, and
SQLAlchemy do not block the event loop. A pre-parse ASGI byte counter bounds
multipart spooling, including chunked uploads. The default 10 MiB per-file
limit is reinforced by row, column, source-row-extent, cell-length,
expanded-XLSX, archive-entry, and compression-ratio limits. Of a workbook, only
the parts that its first worksheet is read with are opened, so a picture in an
upload never reaches an image library. Returned validation finding details and
accepted comparison details are capped at 10,000; validation metrics continue
to reflect every detected finding. A validation with more than 9,999 findings
returns 9,999 of them and a notice as the last detail: errors, then warnings,
then information, each in the order in which the rules found them. While the
rules run, the collector holds at most 9,999 findings of each severity and as
many about the run, whatever the size of the register. A result that fits is in
the order of the rules, and a stored run keeps the list that it was stored with.
The search for typos makes at most 250,000 comparisons. A job queue and object
storage are roadmap items for larger registers.

### Same-origin production API

Nginx proxies `/api/` to the backend. This avoids embedding environment-specific
backend hosts in the compiled frontend and reduces cross-origin configuration.

### Locked image dependencies

`backend/pyproject.toml` declares ranges, and both images that run the backend
install `backend/uv.lock`: the exact set those ranges resolved to when the
lock was last regenerated, each file checked against its recorded hash. The
project's wheel is built in a stage of its own with the setuptools the lock
pins, without build isolation or a package index. pip resolves nothing while
an image builds, so a new release reaches an image only through a change to
the lock, which CI tests and audits first. CI also has uv resolve the lock
again from PyPI at the locked versions, so a package added or taken out by
hand, or a marker, an address or a hash changed, fails there even though the
lock still matches `pyproject.toml`. A uv lockfile rather than a compiled
requirements file, because Dependabot's uv updater relocks `uv.lock` from
`pyproject.toml`, while its pip-compile and `uv pip compile` support
regenerates a compiled file only from a `.in` source.

## Operational notes

- Health checks gate backend startup on PostgreSQL and frontend startup on the
  backend.
- Continuous integration builds the two compose images and the
  single-container image the demo is deployed from, checks that each backend
  image installed from CI's own export of the lock, holds exactly the locked
  packages and got no file from the project's wheel outside the project's own
  package, and smoke-tests the demo image and the complete
  PostgreSQL-backed stack. It fails on a known advisory in the frontend's
  production dependencies, or in the locked packages the backend images
  install or are built with; one of the latter that no release fixes yet can
  be accepted by name until a set day. It also runs every Monday.
- The audit reads the names and versions of packages, not the C libraries
  that wheels bundle. The OpenSSL in psycopg-binary 3.3.8 lacked the fixes for
  26 CVEs that two later OpenSSL releases brought, and no advisory named the
  package. Such a fix reaches an image only with a newer release of the
  package that bundles the library.
- Configuration is supplied through environment variables; secrets are not
  committed.
- Compose credentials are development defaults and must be changed outside a
  local workstation.
- The application does not configure TLS, authentication, backups, or log
  aggregation.
- The backend updates the tables of an older database at start, with the
  Alembic revisions in its package, in one transaction. It makes no backup:
  a backup procedure should be established before a production deployment.

## Extension points

The contract can evolve through versioned API schemas and additive tabular
fields.
Likely extensions include organization-specific rule packs, controlled
taxonomies, authentication and roles, asynchronous processing, signed reports,
and integration with document or asset-management systems.
