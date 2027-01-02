# 9. Rule reference

[← Errors versus warnings](08-errors-and-warnings.md) · [Manual index](README.md) · [Next: Reading and filtering findings →](10-reading-findings.md)

Every rule the engine can report, with the message it actually produces. Each
message below was copied from a run against a file built to trigger that rule;
where a rule produces more than one wording, all of them are here.

A finding always carries the **rule name**, a **severity**, the **row** in your
file (empty for findings about the file as a whole), the **asset tag** on that
row (empty when the tag itself is missing), the **field**, the **value** that the
rule rejected, the **message**, and sometimes a **suggestion** — a corrected value
you can paste back. Chapter [10](10-reading-findings.md#the-value-column) says
how the value is shown. The examples below leave it out.

| # | Rule | Severity | About |
|---|------|----------|-------|
| 1 | [`MISSING_COLUMN`](#1-missing_column) | error | The file |
| 2 | [`UNEXPECTED_COLUMN`](#2-unexpected_column) | info | The file |
| 3 | [`REQUIRED_FIELD`](#3-required_field) | error | A cell |
| 4 | [`DUPLICATE_ASSET_TAG`](#4-duplicate_asset_tag) | error | Identity |
| 5 | [`ASSET_TAG_FORMAT`](#5-asset_tag_format) | error / warning | Identity |
| 6 | [`ASSET_TAG_LENGTH`](#6-asset_tag_length) | error | Identity |
| 7 | [`INVALID_NUMBER`](#7-invalid_number) | error | A rating |
| 8 | [`VALUE_OUT_OF_RANGE`](#8-value_out_of_range) | error | A rating |
| 9 | [`INVALID_STATUS`](#9-invalid_status) | error | Lifecycle |
| 10 | [`NAMING_NORMALIZATION`](#10-naming_normalization) | warning | Consistency |
| 11 | [`POSSIBLE_TYPO`](#11-possible_typo) | warning | Consistency |
| 12 | [`MISSING_PANEL_REFERENCE`](#12-missing_panel_reference) | warning | Supply |
| 13 | [`MISSING_CIRCUIT_REFERENCE`](#13-missing_circuit_reference) | warning | Supply |
| 14 | [`UNKNOWN_PANEL_REFERENCE`](#14-unknown_panel_reference) | warning | Supply |
| 15 | [`INVALID_PANEL_REFERENCE`](#15-invalid_panel_reference) | warning | Supply |
| 16 | [`PANEL_LOCATION_MISMATCH`](#16-panel_location_mismatch) | warning | Supply |
| 17 | [`DUPLICATE_CIRCUIT_REFERENCE`](#17-duplicate_circuit_reference) | warning | Supply |
| 18 | [`CIRCUIT_REFERENCE_FORMAT`](#18-circuit_reference_format) | warning | Supply |
| 19 | [`SUPPLY_LOOP`](#19-supply_loop) | error / warning | Supply |
| 20 | [`FINDING_LIMIT_REACHED`](#20-finding_limit_reached) | warning | The result |
| 21 | [`TYPO_CHECK_INCOMPLETE`](#21-typo_check_incomplete) | info | The result |
| 22 | [`UNNAMED_PANEL_TYPE`](#22-unnamed_panel_type) | info | The result |

---

## 1. `MISSING_COLUMN`

**Severity:** error · **Field:** the missing column · **Row:** none

**Checks** that all nine canonical columns are present after header matching.
One finding per missing column, with the canonical name as the suggestion.

```
Required column 'asset_tag' is missing.
Required column 'panel_tag' is missing.
Required column 'voltage_v' is missing.
Required column 'power_kw' is missing.
```

**Why it matters.** Nothing else in the result can be trusted. A missing
`voltage_v` column does not mean the equipment has no voltage; it means the
software never saw the column, and every row is now reporting a blank one. This
rule forces the score to **0** and marks every row invalid, no matter how good
the data is.

**How to fix.** Almost always the file is fine and the *headers* are not. Check
the header row against chapter [2](02-input-files.md), and use the column mapping
in chapter [5](05-column-mapping.md) rather than editing the file. Seeing all
nine reported at once — as a semicolon-delimited CSV produces — means the file was
not split into columns at all; see chapter [20](20-troubleshooting.md).

---

## 2. `UNEXPECTED_COLUMN`

**Severity:** info · **Field:** the column · **Row:** none

**Checks** for columns outside the nine canonical ones. One finding per column,
using the normalized form of the header.

```
Column 'commissioning_date' is not part of the canonical schema.
Column 'voltage_(v)' is not part of the canonical schema.
```

**Why it matters.** It usually does not. No rule checks what is in an extra column,
and the score does not change — a register with two of them scored 100. They do add
to the size of the file (chapter [19](19-limits.md#file-size)). Its real use is as a
check on a mapping: `voltage_(v)` appearing here means the header `Voltage (V)` was not
mapped and `voltage_v` is missing.

**How to fix.** Nothing, unless the column should have been mapped. Note that
extra columns are dropped from the Excel export's Data sheet
(chapter [15](15-xlsx-report.md)).

---

## 3. `REQUIRED_FIELD`

**Severity:** error · **Field:** the empty one · **Row:** the row

**Checks** that seven fields are non-empty in every row: `asset_tag`,
`asset_name`, `asset_type`, `location`, `voltage_v`, `power_kw`, `status`. A cell
containing only spaces counts as empty. `panel_tag` and `circuit_ref` are not in
this list — they have their own, gentler rules.

```
'asset_tag' is required.
'asset_name' is required.
'asset_type' is required.
'location' is required.
'voltage_v' is required.
'power_kw' is required.
'status' is required.
```

**Why it matters.** A row without a tag cannot be tracked between revisions at
all — it will appear as an addition every time. A missing `power_kw` or
`voltage_v` is a hole in the record that any downstream load schedule or
maintenance system will inherit. A missing `location` makes an asset
unfindable on site.

**How to fix.** Fill the cell. If the value is genuinely unknown, that is worth
knowing before handover — this rule is doing its job. There is no "not
applicable" value; the seven fields are required for every asset, including
panels.

Note that when `asset_tag` is the missing field, the finding has no asset tag to
show, and the findings table shows a dash. Use the row number.

---

## 4. `DUPLICATE_ASSET_TAG`

**Severity:** error · **Field:** `asset_tag` · **Row:** every row involved

**Checks** for the same tag appearing more than once. Comparison is done after
trimming, upper-casing, and turning spaces and underscores into single hyphens —
so `MTR-001`, `mtr 001`, and `MTR_001` are the same tag. **Every** row in the
group is reported, not just the second one.

```
Asset tag 'FAN-004' occurs more than once.
```

The tag in the message is the normalized form.

**Why it matters.** This is the most consequential error in the catalogue.
`asset_tag` is the identity used to match revisions, so a register with a
duplicate cannot be compared at all — the comparison refuses the whole file
(chapter [12](12-comparing-revisions.md)). It also means two different pieces of
equipment share one row of history in anything built on this register.

**How to fix.** Decide which asset keeps the tag and give the other one its own.
In `invalid-register.csv`, rows 15 and 16 are both `FAN-004`, and they are
different fans — an extract fan on circuit C18 and a "Duplicate Extract Fan" on
C19. The corrected case-study register does exactly this: the second `FAN-C-02`
becomes `FAN-C-03`.

Renaming a tag has a consequence in the next comparison: it shows as one removal
and one addition, not a rename. Chapter [13](13-added-removed-modified.md).

---

## 5. `ASSET_TAG_FORMAT`

**Severity:** **error** on `asset_tag`, **warning** on `panel_tag`

**Checks** that a tag starts with an upper-case letter and contains only
upper-case letters, digits, and single hyphens between groups. `MTR-001`,
`PNL-C-L1`, and `A1` pass. `mtr-007`, `MTR 009`, `7MTR-008`, and `MTR--001` do
not.

On `asset_tag`:

```
Asset tags must start with a letter and contain only uppercase letters, numbers, and hyphens.
```

On `panel_tag`, the same rule name with a different message and a lower severity:

```
Panel references must use the canonical asset-tag format.
```

Both offer a suggestion when the value can be cleaned into a legal tag —
`mtr-007` suggests `MTR-007`, `MTR 009` suggests `MTR-009`, `pnl mcc 01` suggests
`PNL-MCC-01`. When it cannot, the suggestion is empty: `7MTR-008` starts with a
digit and there is nothing to propose.

**Why it matters.** Tag matching between revisions is done on the normalized
form, so a tag that only differs in case or spacing will still match — but a tag
that is not in the canonical form at all is rejected outright by the comparison,
which refuses the file with `The before file has an invalid asset_tag 'mtr 001'
on row 3.` A register full of inconsistent tags is also a register where nobody
can search reliably.

**How to fix.** Apply the suggestion. Where there is no suggestion, invent a
conforming tag: tags must begin with a letter, so a purely numeric scheme needs a
prefix.

---

## 6. `ASSET_TAG_LENGTH`

**Severity:** error · **Field:** `asset_tag`

**Checks** that a tag is no longer than 128 characters.

```
Asset tags may contain no more than 128 characters.
```

**Why it matters.** Very long tags are almost always a symptom — a description
pasted into the tag column, or several concatenated fields. It is also the
boundary the comparison enforces, which refuses a file with an over-long tag.

**How to fix.** Shorten the tag, and check whether the tag column has been
loaded with something that belongs in `asset_name`. A description has spaces and
small letters, which fail the format rule as well, so expect two errors on the row.

---

## 7. `INVALID_NUMBER`

**Severity:** error · **Fields:** `voltage_v`, `power_kw`

**Checks** that a non-empty rating is a finite number.

```
'voltage_v' must be a finite number.
'power_kw' must be a finite number.
```

**Why it matters.** A rating that is not a number is not a rating. Anything
built on the register — a load schedule, a diversity calculation, a maintenance
plan — will either fail on it or silently treat it as zero.

**How to fix.** Remove whatever is not a number. In practice it is one of four
things:

- Text where a number belongs: `not-a-number`, `TBC`, `see note`, `twenty`.
- A unit suffix: `400 V`, `18.5 kW`. Strip the unit; the column names carry it.
- A comma decimal separator: `18,5`. Use `18.5`.
- **A broken formula in an XLSX file.** A formula is read as the result the
  workbook stored for it, so `=200*2` is `400` and passes. But if the workbook
  stored `#DIV/0!`, `#REF!`, or `#N/A`, that error value is what arrives here.
  Fix the formula in the source workbook and save it again.

A number too large to represent, such as `1e400`, is reported here too rather
than as an out-of-range value.

**What no longer produces this.** A working formula. Earlier versions read every
calculated cell as its own text and reported it here, which turned a register
assembled from another sheet into a wall of errors that said nothing about the
data. A workbook that has never been calculated at all — one
written by a script rather than saved by a spreadsheet program — is refused
before any rule runs, with a single message about the file; chapter
[2](02-input-files.md) shows it.

---

## 8. `VALUE_OUT_OF_RANGE`

**Severity:** error · **Fields:** `voltage_v`, `power_kw`

**Checks** the two ratings against their permitted ranges. The two fields have
deliberately different rules, and the messages say so:

```
'voltage_v' must be greater than 0 and no greater than 1,000,000.
'power_kw' must be at least 0 and no greater than 1,000,000.
```

| Value | `voltage_v` | `power_kw` |
|-------|-------------|-----------|
| Negative | error | error |
| `0` | **error** | **accepted** |
| `1` to `1,000,000` | accepted | accepted |
| Above `1,000,000` | error | error |

**Why it matters.** `power_kw` of zero is legal because that is how panels are
recorded — every panel in the sample registers carries `0`. `voltage_v` of zero
is not, because nothing in an electrical register operates at zero volts; a zero
there means the cell was never filled in properly. Negative values are almost
always a stray minus sign, and `LGT-101` in `invalid-register.csv` (`-2.4` kW)
and `LGT-C-202` in the case-study register (`-230` V) are exactly that.

**How to fix.** Correct the sign or the value. Be aware of what this rule does
**not** catch: `1` volt, `999,999` volts, and a 900 kW toilet extract fan all
pass. The range is a sanity bound, not an engineering check.

---

## 9. `INVALID_STATUS`

**Severity:** error · **Field:** `status`

**Checks** that `status` is one of exactly four values, compared after trimming,
lower-casing, and turning spaces and hyphens into underscores:

`active` · `standby` · `maintenance` · `decommissioned`

```
Status must be one of: active, standby, maintenance, decommissioned.
```

A suggestion is offered when the value is a close misspelling of a legal one:
`activ` suggests `active`, and `Decommisioned` suggests `decommissioned`. It is
not offered when the value is a different word: `commissioning` and `in service`
are both reported with no suggestion, even though `commissioning` is superficially
similar to `decommissioned`.

**Why it matters.** `status` is the only enumerated field in the contract, and
two rules depend on it: assets marked `decommissioned` are exempt from needing
supply information, and only non-decommissioned assets are counted when looking
for two loads on one circuit. An unrecognised status therefore does not just fail
this rule — it puts the row into the "live equipment" side of two other rules.

**How to fix.** Map your own vocabulary onto the four. `in service`,
`energised`, and `operational` are all `active`. `commissioning` needs a
decision: usually `active` if it is energised, `standby` if it is not. There is
no way to add a fifth status.

---

## 10. `NAMING_NORMALIZATION`

**Severity:** warning · **Fields:** `status`, `asset_name`, `asset_type`,
`location`

One rule name covering three different checks, each with its own message.

**Status that is legal but not lower case.** The value is accepted, and the
canonical spelling is suggested:

```
Use the canonical lowercase status value.        suggestion: active
```

`Active`, `ACTIVE`, and `Standby ` all produce this.

**Repeated whitespace inside a value:**

```
Remove repeated whitespace from 'asset_name'.    suggestion: Pump 1
Remove repeated whitespace from 'asset_type'.
Remove repeated whitespace from 'location'.
```

**A minority spelling of a value used elsewhere in the file.** Applies to
`asset_type` and `location`. The software sets repeated spaces aside, collects
every spelling that differs only in case, picks the most frequent as preferred,
and flags the others:

```
Use a consistent spelling for 'asset_type'.      suggestion: motor
Use a consistent spelling for 'location'.        suggestion: Plant Room A
```

`Motor` among six rows of `motor` gets the warning; `plant room a` among rows of
`Plant Room A` gets it too.

**Why it matters.** Inconsistent categories fragment every list built from the
register. A maintenance system filtering on `asset_type = motor` silently misses
the rows typed `Motor`. Trailing and repeated spaces are invisible in a
spreadsheet and cause exactly the same problem.

**How to fix.** Apply the suggestion — it is the spelling the rest of your file
already uses. Do it in the source register rather than the export, or it will
come back next revision.

**One `NAMING_NORMALIZATION` warning for each cell.** A value can have repeated
whitespace and be a minority spelling too, such as `plant  room  a` among rows of
`Plant Room A`. It gets the warning about the spelling alone, and its suggestion
corrects both. A possible typo in the same cell is a warning of its own: see
[`POSSIBLE_TYPO`](#11-possible_typo).

---

## 11. `POSSIBLE_TYPO`

**Severity:** warning · **Fields:** `asset_type`, `location`

**Checks** for a value that appears exactly once and closely resembles a value
that appears repeatedly: at least 88 % of the characters of the two match,
digits included, in the same order. Only compares values that start with the same
letter.

**A difference in the numbers alone is not reported.** `Room 101` and `Room 102`
are one wording that appears twice, not two spellings. The same goes for `Level 1`
and `Level -1`, and for `Room 2.14` and `Room 3-07`. A letter does count:
`Plant Room 1O1`, with the letter O, is reported next to `Plant Room 101`.

Three mistakes therefore go unnoticed:

- a wrong number, because nothing in the register tells a `Room 101` typed for
  `Room 102` from the real one;
- one number written in two ways, such as `Room 1` and `Room 01`;
- a misspelling made with two numbers, such as `Plant Rom 101` and
  `Plant Rom 102`, which is again one wording that appears twice.

```
'Plant Roon A' may be a typo or naming variant.      suggestion: Plant Room A
'Plant Room B' may be a typo or naming variant.      suggestion: Plant Room A
```

**Why it matters.** A misspelled location is worse than an inconsistent one,
because nothing will ever match it. A single `Plant Roon A` among forty
`Plant Room A` rows is invisible to the eye and to any filter.

**How to fix.** Check it, and correct it if it is a typo. **Expect false
positives.** The second example above is one: `Plant Room B` is a real, different
room in `invalid-register.csv`, and the rule flags it purely because it looks
like the room next door and appears only once. This warning asks a question; it
does not assert a defect. Where the value is correct, the right response is to
note it in your handover paperwork — there is no way to mark it accepted in the
tool.

---

## 12. `MISSING_PANEL_REFERENCE`

**Severity:** warning · **Field:** `panel_tag`

**Checks** that every asset which is neither a panel nor decommissioned names a
supplying panel.

```
A non-panel asset should reference its supplying panel.
```

**Why it matters.** A load with no recorded supply cannot be traced, isolated,
or included in a board schedule. For an operations team taking over a building,
"what feeds this?" is the first question, and this warning marks every asset that
cannot answer it.

**How to fix.** Fill in `panel_tag` with the tag of the board that supplies it.
Two exemptions are already built in, so you do not need to invent values for
them: rows whose `asset_type` contains `panel`, `switchboard`, or
`distribution board`, and rows whose `status` is `decommissioned`. If your boards
are typed something else — `MCC`, `DB`, `switchgear` — they are not recognised as
panels and will each collect this warning, until you name those types as panel
types; see chapter [3](03-preparing-a-register.md#getting-the-panel-hierarchy-right).

---

## 13. `MISSING_CIRCUIT_REFERENCE`

**Severity:** warning · **Field:** `circuit_ref`

**Checks** the same set of assets for a circuit reference.

```
A non-panel asset should reference its supplying circuit.
```

**Why it matters.** The panel tells you which board; the circuit tells you which
way out of it. Without it, isolating one load means isolating the board. Together
with the panel reference it is what makes a register usable as a schedule rather
than an inventory.

**How to fix.** Fill in `circuit_ref`. The same two exemptions apply as for the
panel reference, and the two warnings usually appear together on the same row —
`EF-C-01` in the case-study register, a car-park extract fan with no supply
information at all, collects both.

---

## 14. `UNKNOWN_PANEL_REFERENCE`

**Severity:** warning · **Field:** `panel_tag`

**Checks** that the panel a row names exists as a row in the same register.

```
Panel 'PNL-C-ROOF' is not present in this register.
Panel 'PNL-MCC-03' is not present in this register.
```

The tag in the message is the normalized form of what you wrote.

**Why it matters.** This is the rule that finds stale references. Either the
board was renamed and its loads were not updated, or the register is incomplete
and the board is missing from it. In `invalid-register.csv` the pump on row 17
points at `PNL-MCC-03`, which does not exist; in the case-study register a
chiller points at `PNL-C-ROOF`, a roof panel nobody put in the file.

**How to fix.** Either add the board as a row in its own right — with `power_kw`
of `0` and its own supply cells empty — or correct the reference to the board that
really feeds it. Adding the missing boards is usually right, and it is the single
change that clears the most warnings from a load-only register.

Remember there is no cross-file checking: a board in another register is an
unknown panel here (chapter [6](06-running-a-validation.md)).

---

## 15. `INVALID_PANEL_REFERENCE`

**Severity:** warning · **Field:** `panel_tag`

**Checks** that the row a `panel_tag` points at is classified as a panel.

```
Referenced asset 'MTR-001' is not classified as a panel.
```

**Why it matters.** A load fed from another load is either a data error — the
wrong tag was pasted in — or a real sub-feed that the flat register cannot express.
Either way somebody should look.

**How to fix.** First check whether it is a naming-convention artefact rather
than a fault. The software recognises a panel only by the words `panel`,
`switchboard`, `distribution board`, or `distribution_board` in `asset_type`, and
by the panel types that the register names for itself. If your boards are typed
`MCC` or `DB`, every load will produce this warning and the data is fine — name
those types in `panel_types` (chapter
[3](03-preparing-a-register.md#getting-the-panel-hierarchy-right)).
[`UNNAMED_PANEL_TYPE`](#22-unnamed_panel_type) findings name them. If the reference
really does point at a motor, correct it.

---

## 16. `PANEL_LOCATION_MISMATCH`

**Severity:** warning · **Field:** `panel_tag`

**Checks** whether an asset's `location` differs from its panel's `location`,
compared case-insensitively after collapsing whitespace. The panel's location is
offered as the suggestion.

```
Asset location differs from panel 'PNL-MCC-01' location.    suggestion: Plant Room A
Asset location differs from panel 'PNL-PWR-03' location.    suggestion: Loading Dock
```

**Why it matters.** It is the cheapest available check on whether the supply
hierarchy is plausible. A load recorded in one building fed from a board in
another is usually a stale reference.

**How to fix.** Usually nothing. **This is the warning most likely to be
correct** — a plant-room MCC feeding pumps all over a building produces one of
these per pump, and every one is right. Treat it as a prompt: look at the pairs it
lists, satisfy yourself the supply is real, and correct only the ones that are
wrong. In `invalid-register.csv`, `MTR-002` sits in `Plant Room B` and is fed from
a board in `Plant Room A` — plausible for a pump, and it also happens to be the
row that triggers `POSSIBLE_TYPO`.

The suggestion is the panel's location, which is only the right correction when
the asset's location is the wrong one.

---

## 17. `DUPLICATE_CIRCUIT_REFERENCE`

**Severity:** warning · **Field:** `circuit_ref`

**Checks** for two or more assets claiming the same panel and circuit
combination. Decommissioned assets are excluded, and only rows that name both a
panel and a circuit are considered. Every row in the group is reported.

```
Circuit 'C01' on panel 'PNL-MCC-01' is assigned to multiple active assets.
```

**Why it matters.** Two live loads on one way is either a data error or a real
shared circuit. If it is real, the board schedule and the protection need to
reflect it; if it is not, one of the two references is stale — and this is the
rule that catches a load moved to a new way without its old entry being updated.

**How to fix.** Look at both rows. Correct the one that is wrong, or — if the
circuit genuinely serves both, as a lighting way often does — record that
decision. The tool has no way to accept it, so the warning will return on every
revision.

Note that the same circuit reference on *different* panels is fine, which is why
`C01` appearing on every board in a register produces nothing.

---

## 18. `CIRCUIT_REFERENCE_FORMAT`

**Severity:** warning · **Field:** `circuit_ref`

**Checks** that a circuit reference is upper-case letters and digits, in groups
separated by single hyphens, slashes, or periods. `C01`, `L1/22`, and `DB-A.14`
pass. `c04` and `C05*1` do not.

```
Circuit references may contain uppercase letters, numbers, hyphens, slashes, and periods.
```

A suggestion appears when the value cleans up into a legal one — `c04` suggests
`C04`. `C05*1` gets none, because the asterisk cannot be removed automatically.

**Why it matters.** Consistency, mostly. Circuit references are compared exactly
when looking for two loads on one way, so `c04` and `C04` on the same board would
not be seen as the same circuit if the format rule did not push everyone to one
spelling.

**How to fix.** Apply the suggestion, or remove the character that is not
allowed. Spaces and underscores inside a reference are turned into hyphens by the
suggestion, so `C 04` becomes `C-04`, not `C04` — check that is what you want
before pasting it back.

---

## 19. `SUPPLY_LOOP`

**Severity:** error for an asset that names itself, warning for a longer loop ·
**Field:** `panel_tag`

**Checks** that the way up from an asset, from each `panel_tag` to the next, does not
come back to where it was. There is one finding for each loop, on its first row. An
asset that is only fed from a loop is not named.

```
The asset names itself as its panel.
```

```
The supply goes round in a loop, each asset fed from the next: DB-1 (row 3) → DB-3 (row 5) → DB-2 (row 4) → DB-1.
```

A loop of more than ten assets gives the first ten and says how many more there are.

**Why it matters.** Each row names a panel that is in the register, so every other
supply rule passes. But an asset has one `panel_tag`, so nothing in a loop leads back
to a source, and nobody can tell from the register what feeds it.

**How to fix.** Follow the path on the single-line diagram. In most loops one row names
a board that it feeds, instead of the one that feeds it. If the first board is fed from
outside the register, leave its `panel_tag` empty. A ring main can be drawn as a loop,
but the register has room for one supply only: give each board its normal feed, and
note the open point elsewhere.

---

## 20. `FINDING_LIMIT_REACHED`

**Severity:** warning · **Field:** none · **Row:** none

Not about your data. It appears as the last finding when a validation produced
more than 9,999 findings and the list was cut short. It does not count itself.

```
The validation found 0 errors, 12,000 warnings and 0 information findings. A result holds at most 10,000 details, so this one lists 0 errors, 9,999 warnings and 0 information findings, errors first, and this notice. Correct the listed findings and run validation again.
```

**Why it matters.** The counts and the score still reflect **every** finding —
a 6,001-row register that produced 12,000 warnings reported all 12,000 in its
warning count and scored 40.0 accordingly — but only 9,999 are listed, followed
by this notice. Anything that is not listed is invisible until you re-run.

**What is listed.** Errors are kept before warnings, and warnings before
information: no error is left out while a warning is listed. Within one severity
the first findings are kept, in the order that every result has (chapter
[10](10-reading-findings.md#the-order-findings-come-in)). The list is in the order
of severity too, so the errors are at its start. Compare the two halves of the
notice: when both give the same number of errors, every error is listed.

**How to fix.** Correct what is listed and validate again. A result this size
almost always comes from one systematic problem: 12,000 findings in that example
were two warnings on each of 6,000 rows, all fixed by one change. See chapter
[19](19-limits.md).

---

## 21. `TYPO_CHECK_INCOMPLETE`

**Severity:** info · **Field:** none · **Row:** none

Not about your data. [`POSSIBLE_TYPO`](#11-possible_typo) left some values out:
they, or a repeated value they could be a misspelling of, are longer than
128 characters, or comparing them would have passed the limit of 250,000
comparisons.

```
1 value was not checked for typos. The check makes at most 250,000 comparisons, on values of up to 128 characters.
750 values were not checked for typos. The check makes at most 250,000 comparisons, on values of up to 128 characters.
```

**Why it matters.** A value that was checked was compared in full. One that was
left out was not compared at all, so a missing warning on it says nothing. The
score does not change.

**How to fix.** Validate the register in parts, by building or by board: each part
has the whole limit to itself. A name longer than 128 characters is usually a note
in the wrong column. See chapter [19](19-limits.md).

---

## 22. `UNNAMED_PANEL_TYPE`

**Severity:** info · **Field:** `asset_type` · **Row:** none

Reported for a register in which rows name as their panel a row that is not a
panel asset. Each `asset_type` of such rows has a finding, in the order in which
the register first has it, with the number of those rows and the number of rows
that name them. A row that names itself is not counted, and neither is a named
row whose `asset_type` is blank. The value is the type, as `panel_types` takes
it.

```
value: DB
Other rows name as their panel rows of this type, which is not a panel type: 6 rows, named by 17 rows.
suggestion: If these are panels, send this type in panel_types and validate again. If they are not, correct panel_tag in the rows that name them.
```

Two kinds of finding of the rule have no value. A type that `panel_types` would refuse,
such as one of more than 64 characters, has a finding that shows its first 64
characters and says why it cannot be named. The first ten types have a finding,
and one more finding counts the rest. The type in the first message is cut to
four characters here:

```
Other rows name as their panel rows of a type that cannot be named in panel_types: 'TTTT…' (1 row, named by 1 row). Each panel type must have 1 to 64 characters.
Other rows name as their panel rows of more types that are not panel types. Types without a finding: 2.
```

**Why it matters.** A register that types its boards `DB` gets an
[`INVALID_PANEL_REFERENCE`](#15-invalid_panel_reference) on each load and a
[`MISSING_PANEL_REFERENCE`](#12-missing_panel_reference) and a
[`MISSING_CIRCUIT_REFERENCE`](#13-missing_circuit_reference) on each board. They
have one cause, and this finding states it. The warnings stay: the software does
not decide by itself that another family of equipment is a panel. A single load
that names a motor as its panel gets this finding too, with `motor` as its value.

**The score.** The finding is information. The score counts errors and warnings
(chapter [7](07-quality-score.md)), so this finding does not lower it.

**How to fix.** If the type is one of your boards, send it in `panel_types` with
the validation (chapter
[3](03-preparing-a-register.md#getting-the-panel-hierarchy-right)). On the page
a finding with a value can have a button for that; chapter
[10](10-reading-findings.md#naming-a-panel-type-from-its-finding) says when. If it is
not, correct `panel_tag` in the rows that name such rows.

---

## What no rule checks

Worth stating once more in the place people will look. There is no rule for:
protection coordination, cable sizing, discrimination, earthing, IP rating,
maintenance interval, asset age, duty and standby pairing, load balance across
phases, or compliance with any standard. There is no check that a `motor` has a
non-zero `power_kw`, that voltages within one board agree, or that the register
is complete.

---

[← Errors versus warnings](08-errors-and-warnings.md) · [Manual index](README.md) · [Next: Reading and filtering findings →](10-reading-findings.md)
