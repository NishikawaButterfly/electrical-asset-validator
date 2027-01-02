# 15. The Excel report

[← The PDF report](14-pdf-report.md) · [Manual index](README.md) · [Next: Run history →](16-validation-history.md)

## Downloading it

Click **Download Excel** on the validation result. The file arrives as
`<your file name>-validation-report.xlsx` — `invalid-register.csv` gives
`invalid-register-validation-report.xlsx`. Over the API it is named after the
run:

```bash
curl -O -J --cookie jar.txt \
  http://localhost:8000/api/v1/validations/<id>/report.xlsx
```

gives `validation-<id>.xlsx`.

This is the working document. Three sheets.

## Sheet 1: Summary

Two columns, `Metric` and `Value`, sixteen rows. For the mapped case-study
register:

| Metric | Value |
|--------|-------|
| Validation ID | `bb461778-038c-406d-8e78-7af314421fcb` |
| Source file | `register-as-received.csv` |
| Created at | `2027-01-02T06:59:27.019781Z` |
| Can be accepted | `False` |
| Quality score | `72.7` |
| Total rows | `22` |
| Valid rows | `16` |
| Issues | `10` |
| Returned issue details | `10` |
| Issue details truncated | `False` |
| Errors | `6` |
| Errors listed | `6` |
| Warnings | `4` |
| Information | `0` |
| Software version | `0.4.0` |
| Panel types named | `none` |

Some of these need a word. **Can be accepted** is `True` exactly when **Errors** is
`0`, whatever the score and the warnings (chapter
[6](06-running-a-validation.md#reading-the-decision)). **Created at** is when the
validation ran, in UTC, in full ISO form with a trailing `Z`. The PDF report shows the same time to the
minute (chapter [14](14-pdf-report.md#the-last-line-of-each-page)). **Software
version** is the version that made the run, not the one that built the workbook;
it says `not recorded` for a run made before the version was stored. **Issues**
against **Returned issue details** differ only when a result was truncated; if
**Issue details truncated** says `True`, the Issues sheet is incomplete and the
counts are not. **Errors listed** is the number of errors on the Issues sheet, so it
is below **Errors** when some of them are not there (chapter [19](19-limits.md)).

## Sheet 2: Issues

One row per finding, eight columns, in the same order as the screen:

| severity | rule | row | asset_tag | field | message | suggestion | value |
|----------|------|-----|-----------|-------|---------|------------|-------|
| warning | NAMING_NORMALIZATION | 8 | PDU-B-01 | status | Use the canonical lowercase status value. | active | Active |
| error | REQUIRED_FIELD | 9 | UPS-C-01 | status | 'status' is required. | | *no value* |
| error | DUPLICATE_ASSET_TAG | 17 | FAN-C-02 | asset_tag | Asset tag 'FAN-C-02' occurs more than once. | | FAN-C-02 |

**value** is what the rule rejected, as the page shows it
(chapter [10](10-reading-findings.md#the-value-column)). It is the last column, so
that the others keep the letters they had. `no value` and `not recorded` are in
grey italics, which tells them from a cell of your register with the same words.

The header row is frozen and an **auto-filter is already applied to every
column**, so the workbook opens ready to work with. This is where the export
earns its place over the screen:

- **Sort by `row`** to work through your register top to bottom, which the page
  cannot do.
- **Filter `severity` to `error`** to get the acceptance gate on its own.
- **Filter `rule`** to see how many findings come from one cause — the count the
  page never shows you.
- **Filter `asset_tag`** to collect everything wrong with one asset.

Messages are complete here; nothing is truncated the way the PDF truncates, and
text in any script is kept
(chapter [14](14-pdf-report.md#which-scripts-it-shows)). The value is the
exception: a finding keeps at most 200 characters of it. For a cell of the nine
columns, the Data sheet has the rest.

A clean validation still produces this sheet, with the header row and nothing
under it.

## Sheet 3: Data

The register as the software understood it: the nine canonical columns, one row
per data row, in file order.

| asset_tag | asset_name | asset_type | location | panel_tag | circuit_ref | voltage_v | power_kw | status |
|---|---|---|---|---|---|---|---|---|
| PNL-C-01 | Block C Main Switchboard | panel | Block C Switchroom | | | 400 | 0 | active |
| PDU-B-01 | Server Room PDU B | pdu | Block C Server Room | PNL-C-SVR | C02 | 230 | 8 | Active |

This sheet is what makes the finding list actionable. Put it beside the Issues
sheet to see the whole row that a finding is about. Row 1 is the heading here
too, so the row numbers agree while your file has no blank rows.

Four things about it are worth knowing:

- **It shows the data after mapping.** The `asset_tag` column above came from a
  source column headed `Tag`. This is the clearest way to confirm a mapping did
  what you meant.
- **It shows values as accepted, not as typed.** `8.0` in the source arrives as
  `8`; surrounding whitespace is gone. `Active` is still `Active`, because case
  is not normalized — only reported.
- **A character that a workbook cannot hold is written as an escape,** such as
  `\x07` for a control character. A tab or a line break stays as it is. The same
  goes for the other sheets, except the value of a finding, which has an escape for
  these two as well.
- **Extra columns are dropped.** A register with a `commissioning_date` column
  will not have it here. **This sheet is not a corrected copy of your register**;
  it is a record of what was validated. Make your corrections in the original
  file (chapter [11](11-correcting-and-revalidating.md)).

## Formula-looking values

A value that starts with `=`, `+`, `-`, or `@` — the characters a spreadsheet
treats as the start of a formula — is written as literal text and marked so Excel
displays it exactly as it was, rather than trying to evaluate it. A register
containing `=cmd|calc` as an asset name exports that string intact and inert. The
same goes for the value of a finding, such as `-230`, which is text in the Issues
sheet.

You do not have to do anything about this. It is worth knowing because it means
opening a report from an untrusted register is safe, and because it explains why
such a cell shows a small warning marker in Excel.

## Formatting

Every sheet has a dark blue header row in white bold, frozen at row 1, with
auto-filter applied and column widths fitted to the content between 10 and 45
characters. Nothing is colour-coded by severity — filter the `severity` column
instead.

## The report of a comparison

The workbook of a comparison (chapter
[12](12-comparing-revisions.md#taking-a-comparison-away)) has four sheets:

| Sheet | Columns | Rows |
|-------|---------|------|
| `Summary` | `Metric`, `Value` | The comparison ID, both filenames, when it ran, the four counts, the number of changed fields, and the software version |
| `Changed` | `asset_tag`, `field`, `before`, `after` | One for each field that changed |
| `Added` | `asset_tag`, `row` | One for each asset that only the after file has, with its row there |
| `Removed` | `asset_tag`, `row` | One for each asset that only the before file has, with its row there |

`before` and `after` are the values themselves: a number is a number, a long text
is complete, and a blank cell was blank in that file. Formula-looking values and
the formatting are as above.

Over the API it is at `/api/v1/comparisons/<id>/report.xlsx`, and the file is
named `comparison-<id>.xlsx`.

## What is not in it

- **No pivot tables, charts, or per-rule totals.** Build them yourself from the
  Issues sheet.
- **No protection or signing.** The workbook is fully editable, so it is a
  working document, not a tamper-evident record. If you need the finding list to
  be fixed, attach the PDF as well.

---

[← The PDF report](14-pdf-report.md) · [Manual index](README.md) · [Next: Run history →](16-validation-history.md)
