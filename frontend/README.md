# Electrical Asset Validator — frontend

React and TypeScript dashboard for validating electrical asset registers and
comparing file revisions. The interface uses only real API responses: empty,
loading, error, and completed states are represented explicitly.

## Run locally

Requires Node.js 22 and the backend on `http://localhost:8000`.

```bash
npm ci
npm run dev
```

Vite serves the app at `http://localhost:5173` and proxies `/api` requests to
the backend. Override the proxy target when needed:

```bash
VITE_API_PROXY_TARGET=http://localhost:8000 npm run dev
```

## Quality checks

```bash
npm run lint
npm run test
npm run build
```

## Languages

`src/locales` has one file for each language of the page: `en`, `es`,
`zh-Hans`, `ar`, `de`, `hi`, `th`, `pl`, `fr`, `ru` and `ja`. Each is a flat
list of entries. A value is plain text, `{name}` stands for a value, and an
entry for a count is written once for each plural form of the language, as
`key#one` and `key#other` in English.

- `en.json` is the source. It is imported by the script, so a key that it does
  not have does not compile, and the page never waits for its English text.
  Its entries are in the order of the page.
- The build gives every other file an address of its own under `assets/`, and
  the page asks for the file when its language is chosen.
- No sentence is written in a component. `src/i18n/source.test.ts` fails when
  one is, and `src/i18n/locales.test.ts` compares every file with the English
  one: the same entries, the same placeholders, the plural forms of the
  language and no empty value. An entry that may read as in English is listed
  in `src/i18n/same-as-english.ts`.
- `src/i18n/i18n.ts` holds the logic, without a document: the choice of the
  language, plural forms, numbers and dates. `LanguageProvider` holds the
  language of the page, and a component reads it with `useLanguage()`.
- A text of the server or of a register is shown as it is received, in an
  element that keeps its own direction.

The tests that open the page in a browser are in
`backend/tests/test_page_browser.py`, because they start the application with
the built page. The [README](../README.md#frontend) says how to run them.

## API integration

- `POST /api/v1/validations` with multipart field `file`, and `panel_types` when
  the field for panel types names any
- `GET /api/v1/validations`
- `GET /api/v1/validations/{id}`
- `POST /api/v1/comparisons` with `before_file` and `after_file`, and
  `before_mapping` and `after_mapping` when columns are mapped
- `GET /api/v1/mappings`, `POST /api/v1/mappings` and
  `DELETE /api/v1/mappings/{id}` for the saved column mappings
- `GET /api/v1/validations/{id}/report.xlsx`
- `GET /api/v1/validations/{id}/report.pdf`

The browser uses same-origin `/api/v1` by default. `VITE_API_BASE_URL` may be
set at build time when the API is hosted on another origin.

Two more settings of the build put a notice above the page.
`VITE_PUBLIC_DEMO=true` shows the notice of a public demo, in the language of
the reader, with the minutes that `GET /api/v1/config` gives as
`retention_minutes`. `VITE_DEMO_NOTICE` shows a sentence of your own instead,
as it is written.

## Container

The production image builds the Vite bundle and serves it with nginx. Nginx
also proxies `/api/` to the Compose service named `backend`.

```bash
docker compose up --build
```

Open `http://localhost:3000`. The frontend image is intended to run in this
Compose network so nginx can resolve the `backend` service.
