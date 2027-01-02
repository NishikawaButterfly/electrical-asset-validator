# 19. Limits

[← Privacy and retention](18-privacy-and-retention.md) · [Manual index](README.md) · [Next: Troubleshooting →](20-troubleshooting.md)

Every cap the software imposes, the message you get when you cross it, and what
to do. All of these were reached deliberately and the messages copied from the
responses.

## File size

| Cap | Default | Message |
|-----|---------|---------|
| One uploaded file | 10 MB | `Each file must be no larger than 10 MB.` |
| The whole request | file cap + 1 MB; for a comparison, two file caps + 1 MB | `The multipart request body is too large for this upload route.` |

The first is the one you will see: a 10.4 MB register was refused with it. The
second comes from a guard further out and appears with a much larger file — an
11.5 MB upload triggered it instead. For a comparison that guard counts both files
together: two files of 10 MB each were accepted, and two of 10.6 MB each triggered
it. Both are HTTP 413 and both mean the same thing to you.

The file cap is set per deployment. The public demo runs with **2 MB**. Ask your
operator what yours is; nothing in the page displays it.

**If your file is too big:** it probably holds more than the register. Four
registers of 50,000 rows, the most that is accepted, with only the nine columns,
took 3.2 to 6.7 MB as CSV and 1.6 to 2.4 MB as XLSX. All of them fit under 10 MB,
and the XLSX was the smaller one each time, because it is compressed. Long text can
take a CSV over the limit with nothing to remove: with names and locations of about
60 characters, and long tags and circuit references, 50,000 rows took 12.5 MB as
CSV, which was refused, and 4.2 MB as XLSX, which was accepted. Save such a CSV as
XLSX, or split it.

- **A workbook can carry other things:** other sheets, pictures, formatting, or a
  used range much larger than the data. A register of 5,000 rows took 0.2 MB as a
  workbook of its own, and 10.6 MB with one large picture on a second sheet. Copy
  only the cells of the register into a new workbook.
- **Extra columns count too**, although no rule checks what is in them. With twelve
  more columns of text, a register of 50,000 rows took 12.1 MB as CSV, which was
  refused, and 6.9 MB as XLSX, which was accepted. Remove the columns outside the
  nine, or save the CSV as XLSX.
- **Where the limit is lower**, as on the public demo with its 2 MB, a large
  register can be over it with nothing to remove: the four above were all over it
  as CSV, and two of them as XLSX. Split it by building or by board and validate
  the parts, accepting that panel references crossing the split will report as
  unknown (chapter [6](06-running-a-validation.md)).

## Rows, columns, and cells

| Cap | Value | Message |
|-----|-------|---------|
| Data rows | 50,000 | `Files may contain no more than 50,000 data rows.` |
| Columns | 64 | `Files may contain no more than 64 columns.` |
| Characters in one cell | 32,767 | `A cell exceeds the maximum supported length of 32,767 characters.` |

The row cap counts non-empty rows and is inclusive: a file with exactly 50,000
data rows validated normally; 50,001 was refused. The column cap counts every
column, canonical or not, so a register with the nine plus 56 extras is refused
at 65.

The cell limit is the maximum a spreadsheet cell can hold anyway, so hitting it
means something has gone wrong — usually a whole table pasted into one cell.

A finding shows at most 200 characters of the value that it objects to
(chapter [10](10-reading-findings.md#the-value-column)).

## Findings per validation

A validation returns at most **10,000 finding details**: 9,999 findings and a
notice. The counts and the score still reflect everything that was found.

A 6,001-row register with two warnings on every row produced:

| | |
|---|---|
| Warnings counted | **12,000** |
| Finding details returned | **10,000** |
| Truncated | **yes** |
| The decision | **Can be accepted** — no error was found, and the warnings need a review |
| Quality score | **40.0** — computed from all 12,000 |

On the page, the decision at the top of the result says how many errors were found
and how many of them are in the list:

> The list of findings is cut. Errors found: 0. Errors listed: 0.

The badge changes from a total to `10,000 shown`, and a note appears above the
table:

> Showing a bounded set of 12,000 detected issues. Correct the listed findings
> and run validation again.

The last returned finding is the notice itself:

```
warning  FINDING_LIMIT_REACHED
The validation found 0 errors, 12,000 warnings and 0 information findings. A
result holds at most 10,000 details, so this one lists 0 errors, 9,999 warnings
and 0 information findings, errors first, and this notice. Correct the listed
findings and run validation again.
```

**Which findings are listed.** Errors are kept before warnings, and warnings
before information. A register with one error and 12,000 warnings lists the error
and 9,998 warnings. Within one severity the first findings are kept. A list that
is cut is in that order as well: errors, then warnings, then information, then the
notice. A list that fits stays in the order described in chapter
[10](10-reading-findings.md). The page, the API, the PDF and the workbook all
show this same list, and neither report cuts it again.

The notice gives the numbers that were found and the numbers that are listed.
The decision of the page and of the PDF gives those of the errors, and the workbook
has them in the rows **Errors** and **Errors listed** of its Summary sheet.
When the two numbers of errors are equal, every error is in the list. When the
errors alone are more than the list can hold, it lists the first of them and no
warning. The findings about the run itself, `TYPO_CHECK_INCOMPLETE` and
`UNNAMED_PANEL_TYPE`, are always listed, with the information.

**What this means for you.** The decision and the score are trustworthy; the list is
not complete.
The search box and severity filter only see what was returned
(chapter [10](10-reading-findings.md)), so an asset beyond the cut cannot be
found by searching, and its absence proves nothing.

A result this size always comes from a systematic cause, not 10,000 separate
mistakes. In the example above, one change — adding the panel and circuit columns'
content — clears all 12,000. Fix the systematic cause, re-run, and the list will
fit.

In the Excel report, **Issue details truncated** on the Summary sheet says
`True` whenever this has happened, and **Issues** is larger than **Returned
issue details** when more than 10,000 findings were found (chapter
[15](15-xlsx-report.md)).

## Typo comparisons

[`POSSIBLE_TYPO`](09-rule-reference.md#11-possible_typo) compares each name that
appears once in `asset_type` or `location` with the names that appear repeatedly,
start with the same letter and are about as long. Two caps bound that work,
whatever the file holds:

| Cap | Value |
|-----|-------|
| Comparisons in one validation | 250,000 |
| Characters in a name that is compared | 128 |

A name is compared with all of those or, when that would pass a cap, with none. A
name longer than 128 characters is always left out. The result then says how many
were left out:

```
info  TYPO_CHECK_INCOMPLETE
750 values were not checked for typos. The check makes at most 250,000
comparisons, on values of up to 128 characters.
```

That message came from 1,000 different names on two rows each and 1,000 more on one
row, all nine characters long and starting with the same letter. Rooms that differ
only in their numbers are not compared with each other: a register of 50,000 rows
in 37,500 numbered rooms made no comparison at all. A name with another wording is
still compared with every repeated room that starts with the same letter and is
about as long, so with 10,000 such rooms, 25 names reach the cap.

## Saved mappings

| Cap | Value | Message |
|-----|-------|---------|
| Mappings of one session or token | 50 | `No more than 50 mappings can be saved. Delete one first.` |
| Characters in a name | 1 to 100 | `The name of a mapping must have 1 to 100 characters.` |
| Size of the request that saves one | 64 KiB | `A saved mapping must be no larger than 64 KiB.` |

The first cap is not raised by replacing a mapping, which stays one
(chapter [5](05-column-mapping.md#saving-a-mapping-for-the-next-file)).

## Panel types

The panel types that a register names for itself, with a validation or in a saved
mapping (chapter [3](03-preparing-a-register.md#getting-the-panel-hierarchy-right)):

| Cap | Value | Message |
|-----|-------|---------|
| Panel types of one validation or saved mapping | 20 | `No more than 20 panel types can be named.` |
| Characters in a panel type | 1 to 64 | `Each panel type must have 1 to 64 characters.` |

On the page they go in the field **Panel types of this register** (chapter
[5](05-column-mapping.md#naming-the-panel-types-of-a-register)), one on each
line. A comparison of two registers takes no panel types: a `panel_types` field sent
with one is ignored.

## Comparison details

A comparison is refused when it would produce more than **10,000 details** —
counting each added asset, each removed asset, and each individual changed field:

```
The comparison exceeds the 10,000-detail output limit. Compare smaller revision segments.
```

Two 5,001-row registers with no tags in common reach it. Unlike the validation
cap, this one produces **no result at all** rather than a truncated one.

You will only meet it comparing two registers that are not really revisions of
each other. If you do, compare matching segments — one building, one voltage
level — rather than the whole estate.

## History

| Cap | Value |
|-----|-------|
| Entries returned per request | 50 by default, 200 maximum |

`limit` below 1 or above 200 is rejected with HTTP 422 rather than clamped. The
web page asks for the default of each kind and **shows at most your 50 most recent
runs**, validations and comparisons together. Older ones are reachable only
through the API with an `offset` (chapter [16](16-validation-history.md)).

## XLSX archive limits

These protect the server from deliberately malicious workbooks. A register
produced by ordinary spreadsheet software will not approach them.

| Cap | Value |
|-----|-------|
| Files inside the workbook archive | 2,000 |
| Expanded size of the workbook | 100 MB |
| Compression ratio (above 5 MB expanded) | 200:1 |
| Rows scanned on the first worksheet | 250,000 |

That last one is about the worksheet's *used range*, not your data. A workbook
whose first sheet has stray formatting far down the grid can exceed it while
holding fifty rows of register — delete the empty rows below your data and save
again.

## Time

There is no timeout you can configure and no background processing: a validation
runs inside the request that started it, and everything above is sized so that
completes promptly. There is also no way to cancel a running validation.

## Languages

The page has eleven languages (chapter
[4](04-uploading.md#the-language-of-the-page)). The reports, the API and this
manual are in English, and so is every text that the server sends: the message
and the suggestion of a finding, and the sentence of a refusal.

## What has no limit

- **The number of validations you may run.** No quota, no rate limit in the
  application.
- **How long a run or a saved mapping is kept**, unless the deployment sets a retention window
  (chapter [18](18-privacy-and-retention.md)).
- **How many times a report may be downloaded.**
- **The number of distinct asset types or locations** in a register, although the
  typo check may not get to all of them.

---

[← Privacy and retention](18-privacy-and-retention.md) · [Manual index](README.md) · [Next: Troubleshooting →](20-troubleshooting.md)
