# 4. Uploading a file

[← Preparing a register](03-preparing-a-register.md) · [Manual index](README.md) · [Next: Mapping non-standard columns →](05-column-mapping.md)

## The workspace

Open the address your operator gave you. The page has one working area, headed
**Start an analysis**, with two tabs:

| Tab | What it takes | What it produces |
|-----|---------------|------------------|
| **Validate file** | One register | Whether it can be accepted, a score and a finding list (chapter [6](06-running-a-validation.md)) |
| **Compare revisions** | Two registers, before and after | Added, removed, and changed assets (chapter [12](12-comparing-revisions.md)) |

Below the working area is **Recent runs** — the history of the validations and
comparisons from this browser (chapter [16](16-validation-history.md)). On a deployment that requires a
token, an **API token required** panel appears above everything else; see chapter
[17](17-authentication.md).

## The language of the page

The header has a selector, **Language**, with eleven languages: English, Español,
简体中文, العربية, Deutsch, हिन्दी, ไทย, Polski, Français, Русский and 日本語.
Choose one and the page is written again in it at once. Nothing is loaded anew:
the files you chose, a result, the filter and the search of the findings, and a
text you typed stay as they were.

The page picks its language in this order:

1. `?lang=` in the address, for example `?lang=de`. It holds for that visit and
   does not replace your choice.
2. The language you chose in the selector. The browser keeps it, under the name
   `eav_language`, and it is never sent to the server.
3. The first language of your browser that the page has. Any Chinese gives
   简体中文.
4. English.

Arabic is read from right to left, and the page turns with it. What is data
keeps its direction: a rule code, the name of a file or of a column, a number
with its unit and the score.

Numbers and dates are written as the language writes them, always with the
digits 0 to 9 and the Gregorian calendar: a score of `58.2` is `58,2` in
German. The time of a run stays as the reports give it, in UTC, and the size of
a file stays in KB and MB.

**What stays in English.** This manual and the other documents, the PDF and the
Excel report, the command line and the API. So does every text that the server
sends or that comes from your register: the message and the suggestion of a
finding, the sentence of a refusal, a rule code, the name of a file, a value.
The page shows them as they are. In another language than English, a refusal
has a heading in that language before the sentence of the server.

If the text of a language cannot be loaded, the page stays in the language it
was in and says **This language could not be loaded.** Choose the language
again to try again. English is part of the page itself, so the page is never
without its text.

The translations were written without a review by native speakers of each
language. If a sentence is wrong or awkward, open an issue with the language,
the English text and a better wording.

## Selecting a file

1. Make sure the **Validate file** tab is selected. It is, when you arrive.
2. Drag your register onto the dashed area marked **Drop your file here**, or
   click **Choose file** and pick it.
3. The dashed area is replaced by the file's name and size. A small **×** next to
   it clears the selection.
4. Click **Run validation**.

Until you pick a file the button is disabled and the line beside it reads
`Select one file to continue`. Once a file is chosen it reads `Ready to
validate`.

The note beside the heading reads `Files are sent when you select them`. The next
section says what for.

## What happens the instant you choose a file

On both tabs, the page immediately sends the file to the server once, to ask what
its column headers are. This is how it knows whether to offer you the mapping
panel in chapter [5](05-column-mapping.md).

This header inspection **stores nothing**. It reads the file, reports the
headers and which canonical field each one matches, and discards it. No
validation is created, nothing appears in your history, and nothing is written to
the database. It is worth knowing about anyway, because on a metered or slow
connection the file does travel twice.

If the inspection fails for any reason, the page says nothing and lets you carry
on; the real refusal, if there is one, comes when you press **Run validation** or
**Compare revisions**.

## Files the page refuses without asking the server

The file picker only offers `.csv` and `.xlsx`, and dragging anything else in is
stopped in the browser:

> **Analysis could not be completed**
> Choose a CSV or XLSX file.

This check looks only at the filename ending. A PDF renamed `register.csv` gets
past it and is refused by the server instead.

## Errors from the server

Anything the server refuses appears in the same red banner, with the server's own
words. Selecting a header-only file and pressing **Run validation** gives:

> **Analysis could not be completed**
> The uploaded file does not contain any data rows.

Every such message is listed with its cause in chapters
[19](19-limits.md) and [20](20-troubleshooting.md). A refused upload creates
nothing: no validation, no history entry, no partial result. Fix the file and
select it again.

Dismiss the banner with the **×**, or simply choose another file — selecting a
file clears it.

## While it runs

A progress banner reads **Validating your asset register**, both tabs and the
button are disabled, and the result appears below when the server answers. There
is no cancel button; a validation of a large register runs to completion. In
practice this is quick — a 50,000-row file is well within the limits the software
imposes on itself, and the whole thing happens inside a single request.

When it finishes the page scrolls to the results. For screen readers it announces
whether the register can be accepted, and then the score.

## Uploading from the command line

Everything the page does is an HTTP request, and the equivalent is sometimes
easier — for instance when you want to validate the same file after each of five
corrections. `curl` needs a cookie jar, because that is what keeps the runs
yours (chapter [18](18-privacy-and-retention.md)):

```bash
curl --fail-with-body --cookie-jar jar.txt --cookie jar.txt \
  -F "file=@sample-data/invalid-register.csv;type=text/csv" \
  http://localhost:8000/api/v1/validations
```

The response is the whole result — decision, score, counts, and every finding — as
JSON, plus the two report URLs. Without `--cookie-jar` the run is created but you will
never be able to fetch it again, because the next request arrives as a different
session.

On a deployment that requires a token, add `-H "Authorization: Bearer <token>"`
and drop the cookie jar entirely.

---

[← Preparing a register](03-preparing-a-register.md) · [Manual index](README.md) · [Next: Mapping non-standard columns →](05-column-mapping.md)
