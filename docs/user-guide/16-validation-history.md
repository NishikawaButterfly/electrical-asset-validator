# 16. Run history

[← The Excel report](15-xlsx-report.md) · [Manual index](README.md) · [Next: Authentication →](17-authentication.md)

## Recent runs

At the bottom of the page, headed **Recent runs**. One entry per validation or
comparison, newest first. Each shows when it ran, in your local time zone, and:

- for a validation, the source filename, whether the register can be accepted, the
  quality score, and the finding count, and under the time the panel types that the
  run had, as `Panel types named: MCC, DB`, `none`, or `not recorded` for a run made
  before they were stored;
- for a comparison, both filenames, the word **Comparison**, and how many assets
  differ, which is the added, removed, and changed ones together.

Whether the register can be accepted stands first and looks as it does in the
result (chapter [6](06-running-a-validation.md#reading-the-decision)): with another
icon and colour for an error, for a warning, and for neither. The score has one
colour whatever its value.

```
revision-a.csv → revision-b.csv   Jan 2, 2027, 6:59 AM   Comparison   6 assets differ
revision-a.csv                    Jan 2, 2027, 6:59 AM   Can be accepted      100   0 issues
invalid-register.csv              Jan 2, 2027, 6:59 AM   Cannot be accepted  58.2   12 issues
```

Before your first run it reads **No runs yet — Completed runs will appear here.**

## Reopening a run

Click an entry. The full result loads exactly as it was: the same score, the same
counts, the same finding list, and both download buttons. Reopening
`invalid-register.csv` from the list restored all 12 findings, starting with the
same `VALUE_OUT_OF_RANGE` on row 12. A comparison opens the same way, with its
counts, its changes, and its download buttons.

This is how you get a report for a run that you did not export at the time.
Nothing expires within a session, and the reports are generated from the stored
result, so a report downloaded a week later is identical to one downloaded at the
time — as long as the run still exists
(chapter [18](18-privacy-and-retention.md)).

Reopening replaces whatever is currently on screen. Reopening the run you are
already looking at is harmless.

## What history is scoped to

**Your browser session**, and nothing else. The list contains the runs created
from this browser, and no others. Two people using the same server see two
separate histories; the same person on a laptop and a phone sees two separate
histories. There is no shared or team view.

On a deployment that requires a token, the scope is the **token** instead of the
browser: everyone holding the same token sees the same history, from any browser.
A run created from the command line with a token appeared in the browser's
history as soon as the same token was entered. Chapter
[17](17-authentication.md) covers this.

If history is empty when you expect entries, the usual causes are a different
browser or profile, private browsing, cleared cookies, or a retention window that
has passed. Chapter [20](20-troubleshooting.md) works through them.

## What history does not hold

- **No search or filter.** No box, no date range, no filter by score or
  filename. Validate the same file five times and you get five identical-looking
  entries distinguishable only by their timestamps.
- **No delete.** You cannot remove a run. Uploading the wrong file leaves it in
  the list until the retention window removes it, or forever on a deployment with
  retention switched off.
- **No rename, note, or tag.** The filename is all the identification there is.
  Name your files well.
- **No comparison between two runs.** Nothing shows the score moving from 72.7
  to 100 across two validations of the same register. That is a comparison you do
  by hand.

## Over the API

```bash
curl --cookie jar.txt http://localhost:8000/api/v1/validations
```

Returns the summaries — id, filename, timestamp, software version, score,
`can_be_accepted`, panel types, and metrics — newest first, but **not** the
findings. Fetch a single run by id for those:

```bash
curl --cookie jar.txt http://localhost:8000/api/v1/validations/<id>
```

`/api/v1/comparisons` does the same for comparisons: it returns the id, both
filenames, the timestamp, the software version, and the four counts, but not what
changed. `/api/v1/comparisons/<id>` returns that too.

Paging is by `limit` and `offset`:

```bash
curl --cookie jar.txt "http://localhost:8000/api/v1/validations?limit=10&offset=20"
```

`limit` must be between 1 and 200; anything outside that is rejected with HTTP
422, so `limit=0` and `limit=500` both fail rather than being clamped. The
default is 50. The web page asks for 50 of each kind and **shows the 50 most
recent runs of the two together**, with no way to reach older ones from the
browser.

An identifier that does not exist, or belongs to another session, answers the
same way:

```json
{"detail": "Validation not found."}
```

That is deliberate: a foreign run is indistinguishable from a missing one, so
nobody can probe for other people's identifiers.

---

[← The Excel report](15-xlsx-report.md) · [Manual index](README.md) · [Next: Authentication →](17-authentication.md)
