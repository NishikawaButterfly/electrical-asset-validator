# 14. The PDF report

[← Added, removed, and modified assets](13-added-removed-modified.md) · [Manual index](README.md) · [Next: The Excel report →](15-xlsx-report.md)

## Downloading it

Click **Download PDF**, top right of the validation result. The button reads
**Preparing…** while the server builds it, then your browser downloads it as
`<your file name>-validation-report.pdf` — validating `invalid-register.csv`
gives `invalid-register-validation-report.pdf`.

A report can be produced at any time, including for a run you reopened from
history (chapter [16](16-validation-history.md)). It is generated fresh on each
download from the stored result, so the same run always produces the same
document. Nothing in the file depends on when you download it.

Over the API the file is named after the run instead:

```bash
curl -O -J --cookie jar.txt \
  http://localhost:8000/api/v1/validations/<id>/report.pdf
```

gives `validation-<id>.pdf`.

## What is on page 1

Landscape A4. Top to bottom:

1. **The title** — `Electrical Asset Validation Report`.
2. **One identification line** — `Source: invalid-register.csv    Validation ID:
   0a0b7205-fa0b-44be-b575-9bcb44fb51af`. When the report has characters that
   it cannot show, a note about them follows
   ([Which scripts it shows](#which-scripts-it-shows)).
3. **Whether the register can be accepted**, in bold, with what that rests on
   (chapter [6](06-running-a-validation.md#reading-the-decision)):
   `Cannot be accepted: the rules found 7 errors.` A register without an error reads
   `Can be accepted: the rules found no error and 5 warnings.` When the list of
   findings is cut, the line goes on with the two numbers of errors:
   `Errors found: 12,000. Errors listed: 9,999.`
4. **The panel types** that the register named for itself (chapter
   [3](03-preparing-a-register.md#getting-the-panel-hierarchy-right)):
   `Panel types named: MCC, DB`, or `none`, or `not recorded` for a run made
   before they were stored.
5. **The summary table**, six columns across:

   | Quality score | Rows | Valid rows | Errors | Warnings | Information |
   |---|---|---|---|---|---|
   | 58.2 | 17 | 12 | 7 | 5 | 0 |

6. **A heading, `Findings`,** followed by one note:

   > Long values are truncated in this PDF for readability; the XLSX report
   > preserves the accepted source values.

7. **The findings table** — eight columns: Severity, Rule, Row, Asset tag, Field,
   Value, Message, Suggestion. Every finding, in the same order as the screen
   (chapter [10](10-reading-findings.md)), one row each.
8. **The last line** — see [below](#the-last-line-of-each-page).

For `invalid-register.csv` the whole report is a single page.

## Subsequent pages

When the findings do not fit, the table continues onto further pages and **the
column headings repeat at the top of each one**, so a page pulled out of a bundle
is still readable. The last line is on each page too. The title, decision, summary,
and note appear on page 1 only. A validation with 150 findings produced an eight-page
report.

## The last line of each page

```
Run at 2026-08-14 15:10 UTC, software version 0.3.0                 Page 1 of 1
```

- **When the validation ran**, in UTC. It is not the time of the download, and
  not your local time; the page shows the same line under the filename.
- **The version of the software that made the run.** Rules change between
  releases, so it ties the findings to the rules that produced them. A report
  downloaded after an update still names the version that made the run. A run made
  before the version was stored says `software version not recorded`.
- **The page and the number of pages**, so that you can check that a printed copy
  is complete.

The creation date in the file's PDF metadata is the time of the run as well.

## Truncation of long values

Any cell longer than 500 characters is cut and ends with an ellipsis. In
practice this affects only registers with very long asset names or tags. The note
under the Findings heading says so, and the Excel report
(chapter [15](15-xlsx-report.md)) keeps the full text.

A row that needs more than a page, such as one with a very long tag without a
space, goes on over the next page. No other row is cut in two.

The Value column is shorter: each finding keeps at most 200 characters of the
value (chapter [10](10-reading-findings.md#the-value-column)), and a long one
wraps within its column.

## Which scripts it shows

The report shows Latin, Greek and Cyrillic text, and also Armenian and Georgian.
The letters it uses are embedded in the file, in DejaVu Sans, so it looks the
same on a computer without that font.

It does not show:

- **Scripts that the font does not have**, such as Chinese, Japanese, Korean and
  Thai.
- **Scripts that cannot be set one letter after another from left to right.**
  Hebrew and Arabic run from right to left; Arabic, Devanagari and Lao join
  letters or place marks by rules of their own.
- **Emoji beyond the basic plane of Unicode**, which are most of them. A few
  older symbols, such as ⚡, are shown.
- **Control characters and private use characters.** The Value column has an
  escape for them, such as `\x07`, and shows that.

Each character that it cannot show is printed as �, the replacement character of
Unicode, and a note under the source line says so:

> This PDF cannot show some characters of the register and prints � in their
> place; the XLSX report preserves the accepted source values.

A letter that the register writes as a base letter and a mark, as files from
macOS often do, is printed as one letter (Unicode normalization form C). The
stored values and the Excel report keep the original form. A few such pairs have
no single letter, such as a Cyrillic vowel with a stress mark; the mark is then
printed over the letter, and may touch a capital.

## A clean register

The line with the decision reads
`Can be accepted: the rules found no error and no warning.` The summary table is the
same, and the findings table is replaced by one line:

> No issues were found.

`revision-a.csv` produces a short, one-page PDF — which is exactly the
document you want to attach to a handover when the register is clean.

## The report of a comparison

A comparison has a PDF of its own (chapter
[12](12-comparing-revisions.md#taking-a-comparison-away)). The paper, the last
line of each page, the truncation and the scripts are the same as above. It has,
top to bottom:

1. **The title** — `Electrical Asset Comparison Report`.
2. **One identification line** with both filenames and the comparison ID.
3. **The summary table**: Added, Removed, Changed, and Unchanged.
4. **Changed assets**, with the columns Asset tag, Field, Before, and After. There
   is one row for each field, so an asset with three changed fields takes three.
5. **Added assets** and **Removed assets**, each with the tag and its row in the
   file that has it.

A part with nothing to list says so: `No asset changed.`, `No asset was added.`,
`No asset was removed.` Values read as they do on the page
(chapter [13](13-added-removed-modified.md)): a blank cell is `Empty`, and a
character that you could not see is written as its escape. Two long values that
only differ further on than the 500 characters are shown from shortly before the
difference, after a `…`.

Over the API it is at `/api/v1/comparisons/<id>/report.pdf`, and the file is
named `comparison-<id>.pdf`.

## What is not in it

Read this list before you rely on the PDF as evidence.

- **No register data beyond the findings.** Each finding shows the value that its
  rule rejected, such as `-230`, and not the rest of the row. To see the register,
  use the Excel report's Data sheet.
- **No signature, approval, or sign-off block.** `Can be accepted` says that the
  rules found no error, and not that somebody accepted the register.

## When to use the PDF rather than the Excel report

| Use the PDF | Use the Excel report |
|-------------|---------------------|
| Attaching a fixed record to a handover pack or a report | Doing the corrections |
| Circulating a result to people who will read, not edit | Sorting or filtering findings |
| A clean register — the one-page "no issues were found" is a good certificate | Anything over about fifty findings |
| Anywhere the finding list must not be silently editable | When you need the validated data alongside the findings |

For a register with hundreds of findings, the PDF is a long table nobody will
read. Attach the Excel report and quote the summary numbers in the covering note.

---

[← Added, removed, and modified assets](13-added-removed-modified.md) · [Manual index](README.md) · [Next: The Excel report →](15-xlsx-report.md)
