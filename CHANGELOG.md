# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- In a window of 720 pixels or less, the heading of the recent runs starts at the
  edge of its panel, as the other headings of the page do, and its icon stands
  beside it. Before, both were centred. The arrow at the end of a run stands on
  the line of the name of its file. Before, it could wrap and stand alone on a
  line below the decision and the score. (#117)

## [0.4.0] - 2027-01-02

### Added

- The page can be read in eleven languages: English, Spanish, Simplified Chinese,
  Arabic, German, Hindi, Thai, Polish, French, Russian and Japanese. The header
  has a selector. The browser keeps the choice, `?lang=` in the address wins over
  it, and without either the page takes the language of the browser. Arabic is
  read from right to left.
  Numbers and dates follow the language, with the digits 0 to 9. The reports,
  the API, the documents and the text that the server sends stay in English: in
  another language, a refusal has a heading of the page before the sentence of
  the server. The translations were written without a review by native speakers
  of each language. If a sentence is wrong or awkward, open an issue with the
  language, the English text and a better wording.
- The single-container image takes the build argument `VITE_PUBLIC_DEMO`. With
  `true`, the page shows the notice of a public demo in the language of the
  reader, with the minutes that the server keeps a run.
- A register can name its own panel types. `POST /api/v1/validations` takes them
  in the form field `panel_types`, a JSON array, and `POST /api/v1/mappings` keeps
  them with a saved mapping. A named type is compared with the whole of
  `asset_type`; the four built-in words still match inside it. The answer of a
  validation, its PDF and its workbook state which ones it was judged with: at its
  next start the server adds a column for them to two tables of the database.
  (#34)
- The page has the field **Panel types of this register** in the Validate file
  tab, with one type on each line. It sends the types with a validation and with
  a saved mapping, and applying a saved mapping fills it. An `UNNAMED_PANEL_TYPE`
  finding whose value is a type that the field does not have gets a button, which
  names the type and validates the file again. A run reopened from the recent
  runs has no buttons. The result and the recent runs state the panel types of a
  run, and each summary of `GET /api/v1/validations` has `panel_types` for that.
  A 422 about the panel types of a request has `"field": "panel_types"` beside
  `detail`. (#34)
- The rule `UNNAMED_PANEL_TYPE`. When rows name as their panel rows of a type that
  is not a panel type, each of the first ten such types has a finding, with the
  number of those rows and of the rows that name them. Its value is the type when
  `panel_types` can take it. One more finding counts the other types. It is
  information, which the score does not count, and the warnings on the rows stay.
  (#34)
- A comparison has a PDF and an Excel report, on the page and in the API. Both
  name the version that made it, which is stored with it from now on: at its next
  start the server adds a column for it to the database. (#29)
- The history of the page lists comparisons next to validations, under **Recent
  runs**, and opens either. The API lists them at `GET /comparisons`. (#29)
- The result of a validation says first whether the register can be accepted: it
  can exactly when the validation found no error, whatever its score and its
  warnings. The page shows the decision above the score, with what it rests on, and
  before the score of each run in the recent runs. A register without an error that
  still has a warning says so, and does not look like a success. When the list of
  findings is cut, the same place says how many errors were found and how many are
  listed. Both reports have this too: the PDF in a line under the source, the
  workbook in the rows `Can be accepted` and `Errors listed` of the Summary sheet.
  (#114)
- Each answer of a validation and each summary of `GET /api/v1/validations` has the
  boolean `can_be_accepted`. It comes from the stored count of errors, so a run
  that an earlier version made has it too. (#114)

### Changed

- The score has no word and no colour that judges it. `Excellent`, `Good`,
  `Needs attention` and `Action required` are gone from the page: a register of
  1,000 rows with an error could score 99.9 and read `Excellent`. (#114)
- Rows of the Summary sheet of a validation moved. `Can be accepted` stands between
  `Created at` and `Quality score`, and `Errors listed` after `Errors`. So the rows
  from `Quality score` to `Errors` stand one row lower, and `Warnings`, `Information`
  and `Software version` two rows lower. Read a value by the name of its row and not
  by its position. (#114)
- The public demo takes its notice from the page, with `VITE_PUBLIC_DEMO` in
  `fly.toml`, and no longer as a sentence of the build. `VITE_DEMO_NOTICE` still
  shows a sentence of whoever runs an installation, as it is written.
- In English the page writes a date as `Jul 30, 2026, 9:30 PM` in every browser.
  It followed the region of the browser.
- A comparison shows a character that cannot be seen, such as a no-break space, as
  its escape, and keeps repeated spaces. Both values of such a change looked the
  same on the page. (#29)
- A `HEAD` request to an address of the API that has a `GET` gets the status and the
  headers of the `GET` without its body, after the same checks of the token, the owner
  and the query. Version 0.3.0 answered 405 with the API alone, and 404 where the
  backend serves the page. There the page no longer answers any address below `/api`,
  so the API answers as it does alone: 404 to every method at an unknown address, and
  405 to `GET` where there is only `POST` or `DELETE`. (#119)
- An address of the API or of its documentation with one more slash at its end, such
  as `/api/v1/validations/`, gets 404 in both kinds of installation. The API alone
  redirected it to the address without the slash. Behind a proxy that ends TLS the
  redirect could name `http`, and a client that followed it sent a file and its
  session again without encryption. (#119)
- The first start of this version adds columns to three tables of the database and
  keeps the runs in it. 0.3.0 does not start with that database any more, so make a
  backup before you update: the README has the commands. No setting has to change.
  Two answers of the API changed for a client: `HEAD` is answered where it got 405 or
  404, and an address with one more slash at its end gets 404 where the API alone
  redirected it.

### Fixed

- A word of a message or of a suggestion that is wider than its column of the
  findings table breaks inside the column. It ran over the next one.
- In a window of up to 520 pixels, a score with a decimal stays inside its ring. Its
  `/ 100` ran over the ring, which was drawn smaller there.
- The Excel report of a large register no longer takes minutes. Its time grew with the
  square of the rows, and now it grows in proportion: on one laptop, 50,000 rows went from
  442 seconds to 9. (#101)
- The history no longer reads the stored register of every run that it lists, which could
  take more memory than a small server has. Only the Excel report reads it. (#101)
- A result that is cut at 10,000 details lists every error before any warning, and every
  warning before any information. It listed the first 9,999 findings in the order of the
  rules, so a register with thousands of warnings could count an error and not list it. A
  list that is cut is now in the order of severity, on the page, in the API and in both
  reports, and its notice `FINDING_LIMIT_REACHED` says how many findings of each severity
  were found and how many are listed. A result that fits is unchanged, and a run that was
  stored before keeps its list. (#112)

## [0.3.0] - 2026-12-27

### Added

- A release has files to install it without Docker: the server, its packages with
  their hashes, and the built page. Checksums, two lists of packages and a signed
  provenance come with them. [Releases](docs/releases.md) says how to install and
  check them.
- A rule finds the boards that supply each other in a loop, `SUPPLY_LOOP`. One
  finding gives the path with its rows. A board that names itself is an error, and a
  longer loop is a warning. No rule noticed them (#87).
- A column mapping can be saved under a name and applied to a later file, in both
  tabs of the page. The panel offers a saved mapping that fits the file and names
  the headers that the file lacks. The API has `GET`, `POST` and
  `DELETE /api/v1/mappings`, and `GET /api/v1/config` also gives
  `retention_minutes` (#31).
- A finding shows the value that it objects to: in the page, in both reports and
  in the API (`value`). In the Issues sheet it is the last column. It is cut to 200
  characters, and a character that cannot be seen is written as an escape such as
  `\x07`. The findings made before are "not recorded" (#32).
- Each page of the PDF report has the time of the run in UTC, the version of the
  software that made the run, and "Page x of y". The version is stored with the
  run, and the Summary sheet, the API (`software_version`) and the page show it.
  For the runs made before, it is "not recorded" (#30).
- The Compare tab maps unrecognized columns, as the validation tab does.
  `POST /api/v1/comparisons` takes a mapping for each file in `before_mapping`
  and `after_mapping` (#28).
- A user manual in `docs/user-guide` (#26).

### Changed

- Registers are read without pandas. A CSV file of 50,000 rows is read in less
  than half the time, and the images no longer hold pandas and numpy (#76).
- The images install the versions that `backend/uv.lock` pins, checked by hash.
  They used to resolve them on the day of the build (#46).
- Of a workbook, only the parts that hold the register are opened. Pictures,
  charts, macros and links are not (#40).
- Pillow 13 or later is required, the first release past its known
  advisories (#39).
- The package metadata declares the licenses as an SPDX expression (PEP 639), `MIT`
  for the code and `Bitstream-Vera` for the fonts of the PDF report. Building from
  source needs setuptools 84.1 or later (#41).
- The database records the revision of its tables, and the backend does not start
  with one that a later version has changed. Make a backup before you update: it
  is the way back, and the README has the commands (#79).

### Fixed

- The built page has the license of React, whose code it holds, at `/licenses.md`.
- The page opens on a Windows computer that takes `.js` files for plain text. The
  browser refused its script, and the page stayed empty (#92).
- The PDF report is built when a text needs more lines than a page has, such as a
  tag of 500 letters without a space. The row goes on over the next page. The
  download ended in a server error (#94).
- The Excel report is a valid file when the register has U+FFFE or U+FFFF, which it
  shows as an escape. XML does not allow these two characters (#94).
- A mapping with thousands of nested brackets, and a request with a value that JSON
  cannot repeat, get a 422 with the reason. They ended in a server error (#95).
- The Excel report is built when a value of the register has a control character
  that a workbook cannot hold, which it shows as an escape. The download ended in a
  server error (#32).
- The PDF report of a run is the same file each time it is exported. Its metadata
  had the time of the export (#30).
- A logical cell is read as Excel shows it, `TRUE` or `FALSE`. The comparison took
  `TRUE` for the number 1 and `FALSE` for 0, and reported no change (#86).
- The PDF report shows Latin, Greek and Cyrillic text, in a font that is embedded
  in the file. Most letters from outside Western Europe were black squares. Text
  that it cannot show, such as Chinese, is marked, and a note points to the XLSX
  report (#81).
- A start brings the tables of an older database up to date and keeps its runs.
  With a database of 0.1.0, uploads and the history ended in a server
  error (#79).
- A formula cell is read as the result that the workbook stores for it. It was
  read as the text of the formula (#27).
- A formula with an empty result is a blank cell. The upload was refused (#74).
- The first sheet is read to its last cell, or refused. When the workbook stated
  a wrong size for the sheet, rows were left out without a word (#71).
- A workbook without its first sheet is refused. The next one was read in its
  place (#40).
- A damaged sheet is refused with a message, and a duration or a number too large
  for a float is a finding. They ended in a server error (#72).
- The search for typos no longer takes one numbered room for a misspelling of
  another, and it is bounded: a register of 2,000 rows could take 17
  seconds (#67).
- A cell with repeated whitespace gets one warning instead of two (#33).

## [0.2.0] - 2026-08-11

### Added

- A run belongs to the browser session that made it. No other session can list,
  read or download it (#20).
- `EAV_DEMO_RETENTION_MINUTES` deletes runs after that many minutes (#20).
- `EAV_API_TOKENS` asks for a bearer token on every data route, and a run belongs
  to the token that made it (#23).

## [0.1.0] - 2026-08-01

First tagged release.

### Added

- Checks of a CSV or XLSX asset register against a contract of nine columns, with
  a quality score.
- A panel that maps other column names to those nine (#7).
- Comparison of two revisions by asset tag.
- XLSX and PDF reports.
- An image that serves the page and the API together (#4), a public demo with
  fictional data (#6), and a case study (#8).

[Unreleased]: https://github.com/NishikawaButterfly/electrical-asset-validator/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/NishikawaButterfly/electrical-asset-validator/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/NishikawaButterfly/electrical-asset-validator/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/NishikawaButterfly/electrical-asset-validator/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/NishikawaButterfly/electrical-asset-validator/releases/tag/v0.1.0
