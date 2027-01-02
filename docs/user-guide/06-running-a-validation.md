# 6. Running a validation

[← Mapping non-standard columns](05-column-mapping.md) · [Manual index](README.md) · [Next: The quality score →](07-quality-score.md)

## Running it

1. Select the register on the **Validate file** tab (chapter
   [4](04-uploading.md)).
2. Complete the mapping panel if one appeared (chapter
   [5](05-column-mapping.md)).
3. Click **Run validation**.

The page shows a progress banner, then replaces it with the result and scrolls
to it. Every rule runs on every row; there is no partial or quick mode, and no
way to switch a rule off.

Validation is deterministic. The same file, uploaded again to the same version,
produces the same score and the same findings in the same order. That is what
makes a report worth attaching to a handover.

## Reading the decision

The result starts with one statement: whether the register can be accepted. For
`sample-data/invalid-register.csv` it reads:

> **Cannot be accepted**
> The rules found 7 errors. Correct them and validate the file again.

**A register can be accepted exactly when the validation found no error.** The
warnings and the score play no part in it. The statement has an icon and a sentence
that says what it rests on:

| What was found | The statement | The sentence under it |
|----------------|---------------|-----------------------|
| At least one error | **Cannot be accepted** | How many errors there are, and to correct them and validate again |
| No error, but at least one warning | **Can be accepted**, as a caution | How many warnings there are, and to review them before you accept the register |
| No error and no warning | **Can be accepted** | That this does not prove that the register is right |

It is no approval of the register. It says that the rules found nothing that blocks
it, and accepting it is still up to you. Such a register may still hold warnings
that are usually real problems, such as a supply loop of several boards: read the
warnings first (chapter [8](08-errors-and-warnings.md#warnings)).

When the list of findings is cut, a second sentence says how many errors were found
and how many of them are listed (chapter [19](19-limits.md)).

## Reading the summary

Below the decision, the same file gives:

| Panel | Shows | For this file |
|-------|-------|---------------|
| Quality score | The score, out of 100 | **58.2** |
| Rows checked | Data rows read, and how many are clean | **17**, `12 valid` |
| Errors | Findings that block (chapter [8](08-errors-and-warnings.md)) | **7** |
| Warnings | Findings that need judgement | **5** |
| Information | Observations that cost nothing | **0** |

Above the decision is the source filename, the completion time in your local time
zone, and a line that names the run as the PDF report does:
`Run at 2027-01-02 06:59 UTC, software version 0.4.0`. To
the right, **Download Excel** and **Download PDF** (chapters
[15](15-xlsx-report.md) and [14](14-pdf-report.md)).

### Rows checked

The number of non-empty data rows read from the file. Blank lines in a CSV are
skipped and not counted, but they do not shift the row numbers reported in
findings — those are always the real line in your file.

### Valid rows

**Rows with no error on them.** A row with three errors and a row with one error
each count once against this number; a row with four warnings and no errors is
still valid.

For `invalid-register.csv`, 7 errors fall on 5 distinct rows — rows 12, 15, 16,
17, and 18 — so 17 − 5 = **12 valid rows**.

There is one special case. If the file is missing a canonical column, every row
is untrusted and valid rows becomes **0** regardless of what the rows contain.
The unmapped case-study register in chapter [5](05-column-mapping.md) reports 22
rows and 0 valid.

### The score is not the decision

The score stands below the decision as a number, in one colour whatever its value.
A register of 1,000 rows in which one board names itself as its panel scores 99.9,
and it cannot be accepted. Chapter [7](07-quality-score.md) explains what the
number is good for.

## What a clean run looks like

`sample-data/revision-a.csv` gives:

- **Can be accepted**: the rules found no error and no warning
- Quality score **100**
- Rows checked **15**, `15 valid`
- Errors **0**, Warnings **0**, Information **0**
- The findings table is replaced by **No issues were reported**

A score of exactly 100 means no errors and no warnings: a single one caps the score
at 99.9. Information does not lower it, so look at that count too.

## What the run created

One **validation** — a stored record holding the score, the counts, every
finding, and a copy of the nine canonical columns of every row. It has an
identifier, it appears at the top of **Recent runs**, and it can be
reopened later (chapter [16](16-validation-history.md)) and exported at any time.

It is scoped to your browser session. Nobody else sees it, including a colleague
looking at the same server. Chapter [18](18-privacy-and-retention.md) explains
the mechanism and its limits.

## The same run over the API

```bash
curl --fail-with-body --cookie-jar jar.txt --cookie jar.txt \
  -F "file=@sample-data/invalid-register.csv;type=text/csv" \
  http://localhost:8000/api/v1/validations
```

The response is HTTP 201 and the complete result:

```json
{
  "id": "851622b2-fa4b-446b-84e7-faeb80b498f5",
  "filename": "invalid-register.csv",
  "created_at": "2027-01-02T06:59:26.173610Z",
  "software_version": "0.4.0",
  "quality_score": 58.2,
  "can_be_accepted": false,
  "panel_types": [],
  "metrics": {
    "total_rows": 17,
    "valid_rows": 12,
    "issue_count": 12,
    "returned_issue_count": 12,
    "issues_truncated": false,
    "error_count": 7,
    "warning_count": 5,
    "info_count": 0
  },
  "issues": [ ... ],
  "download_urls": {
    "excel": "/api/v1/validations/851622b2-.../report.xlsx",
    "pdf": "/api/v1/validations/851622b2-.../report.pdf"
  }
}
```

`can_be_accepted` is `true` exactly when `error_count` is 0. It is the decision at
the top of the page, and each entry of the history has it too, also for a run that
an earlier version made.

Two of those metrics only differ on very large results:

- `issue_count` — every finding the engine detected.
- `returned_issue_count` — how many are in `issues`. Capped at 10,000: 9,999
  findings and the notice `FINDING_LIMIT_REACHED`.
- `issues_truncated` — `true` when the engine detected more than 9,999 findings.
  `issues` then holds errors first, then warnings, then information.

Chapter [19](19-limits.md) shows what a truncated result looks like.

Timestamps in the API are UTC, marked with a trailing `Z`. The page converts
them to your local time zone, and also shows the time of the run in UTC.

`software_version` is the version that made the run. It is `null` for a run made
before the version was stored; the page and the reports then say `not recorded`.

`panel_types` holds the panel types that the register named for itself (chapter
[3](03-preparing-a-register.md#getting-the-panel-hierarchy-right)). It is `[]`
when none was sent; the page and the reports then say `none`. It is `null` for a
run made before they were stored; the page and the reports then say
`not recorded`. The page states them under the name of the file, as
`Panel types named: MCC, DB`.

## Validating several files

There is no batch mode. One upload validates one register, and each run is
separate: there is no combined score across files and no cross-file checking, so
a load in one file cannot reference a panel in another. A site split across four
registers gets four scores, and the panel references between them will all be
reported as unknown panels.

If your register is split by building or by discipline and the panel hierarchy
crosses those boundaries, concatenate the files into one before uploading — the
50,000-row limit gives plenty of room.

---

[← Mapping non-standard columns](05-column-mapping.md) · [Manual index](README.md) · [Next: The quality score →](07-quality-score.md)
