# 5. Mapping non-standard columns

[← Uploading a file](04-uploading.md) · [Manual index](README.md) · [Next: Running a validation →](06-running-a-validation.md)

Nobody hands you snake_case. This chapter is about validating a register whose
headers are the ones the contractor's tool wrote, without editing the file.

## When the mapping panel appears

The moment you select a file, the page asks the server what its headers are. If
every canonical field was matched, nothing happens and you go straight to
**Run validation**. If one or more canonical fields could not be matched, a panel
appears under the file, headed **Map unrecognized columns**.

The panel shows only the source headers that matched *nothing*. Headers that
already matched are not listed, because there is nothing to decide about them.

The **Compare revisions** tab offers the same panel for its two files. Chapter
[12](12-comparing-revisions.md) shows how one panel serves both.

## A worked example

`sample-data/case-study/register-as-received.csv` is a 22-row register from a
fictional Block C fit-out. Its header row:

```csv
Tag,Asset Name,Asset Type,Location,Panel,Circuit Ref,Voltage (V),Power (kW),Status
```

Five of the nine match on their own — `Asset Name`, `Asset Type`, `Location`,
`Circuit Ref`, and `Status`, because matching ignores case and turns spaces into
underscores. Four do not: `Tag` and `Panel` are shorter than the canonical
names, and the parentheses in `Voltage (V)` and `Power (kW)` survive
normalization as `voltage_(v)` and `power_(kw)`.

So the panel appears, and says:

> **Map unrecognized columns**
> Still missing: asset_tag, panel_tag, voltage_v, power_kw.

with one row per unmatched header:

| Source header | Dropdown offers |
|---------------|-----------------|
| `Tag` | Don't map · asset_tag · panel_tag · voltage_v · power_kw |
| `Panel` | Don't map · asset_tag · panel_tag · voltage_v · power_kw |
| `Voltage (V)` | Don't map · asset_tag · panel_tag · voltage_v · power_kw |
| `Power (kW)` | Don't map · asset_tag · panel_tag · voltage_v · power_kw |

Each dropdown offers only the canonical fields that are still missing, plus
**Don't map**. You cannot use the panel to redirect a header that already
matched.

**Step by step:**

1. Set `Tag` to `asset_tag`.
2. Set `Panel` to `panel_tag`.
3. Set `Voltage (V)` to `voltage_v`.
4. Set `Power (kW)` to `power_kw`.

The line at the top of the panel updates as you go, and when the last one is set
it reads:

> Every canonical field is covered.

5. Click **Run validation**.

## Saving a mapping for the next file

A register that arrives every month with the same headers needs those four
choices once.

**Save it.** When the choices are made, type a name in **Save these choices as**,
for example `Block C`, and click **Save mapping**. The page answers:

> Saved “Block C”.

**Come back with another file.** Select `register-corrected.csv`, the next issue
of the same register. It has the same headers, so the panel offers the mapping:

> “Block C” fits this file. Apply it to use it.

A mapping is offered when the file has every one of its headers and lacks the
fields that they stand for. It is not applied by itself.

**Apply it.** Click **Apply mapping**. The four dropdowns are set, and the panel
says what it did:

> Applied “Block C”: Tag as asset_tag, Panel as panel_tag, Voltage (V) as
> voltage_v, Power (kW) as power_kw.

You can still change a dropdown. **Run validation** then gives 100, as chapter
[11](11-correcting-and-revalidating.md) shows.

**If the file lacks a saved header**, the mapping is not offered. You can still
choose it under **Saved mapping** and apply it. It sets the columns that the file
has and names the others. With `Power (kW)` renamed to `kW`:

> Applied “Block C”: Tag as asset_tag, Panel as panel_tag, Voltage (V) as
> voltage_v. Not in this file: Power (kW).

The line above still says `Still missing: power_kw.`, so set `kW` by hand. The
panel also says when it changes a choice that you had made, and when the file
already has a field under its own name.

**Replacing and deleting.** To save over a name, the page asks first:

> A mapping named 'Block C' is already saved. Replace it?

**Delete mapping** asks too. Neither touches the dropdowns or a run that you
already made: a run keeps its own data and does not refer to a saved mapping.

**Names.** A name has 1 to 100 characters, without the spaces around it, and no
control characters. Upper and lower case do not make two names: `Block C` and
`block c` are the same mapping, shown as you last wrote it. You can keep 50
mappings.

**Whose they are.** A saved mapping belongs to what your runs belong to (chapter
[17](17-authentication.md)):

- With an API token, everyone with that token shares its mappings, and they are
  there next month.
- Without tokens, they belong to your browser session. Its cookie has no expiry
  date, so a browser may drop it when you close it, and the mappings are then out
  of reach. For a monthly register use a deployment with a token, or keep the
  mapping in a file and send it over the API.

Where a deployment deletes runs after a time, it deletes a mapping that long after
it was last saved, and the panel says so. On the public demo that is 30 minutes.

## Naming the panel types of a register

Once a file is selected in the **Validate file** tab, the field **Panel types of
this register** is under it, below the mapping panel when there is one. Enter the
asset types that are panels in this register, one on each line, for example
`MCC` and under it `DB`. The page sends them with the validation, and chapter
[3](03-preparing-a-register.md#getting-the-panel-hierarchy-right) says how they
are compared. A type that contains `panel`, `switchboard`, `distribution board`
or `distribution_board` is a panel without being named, and the text under the
field says so.

- Selecting another file empties the field.
- **Save mapping** saves the types of the field with the column choices, and
  none when the field is empty. **Apply mapping** fills the field with the types
  of the saved mapping, and leaves it as it is when the mapping has none.
- A register whose headers all match has no mapping panel, so the page cannot
  save its types.
- When the server refuses the types, for example one of more than 64 characters,
  its sentence appears under the field and the field takes the focus.
- A line of the field is one type, so a type can contain a comma. A type has no
  line break: the server reads one that is sent inside a type as a space.
- The **Compare revisions** tab has no such field, because a comparison takes no
  panel types.

## What the mapping changes

The same file, same data, same rules:

| | Unmapped | Mapped |
|---|---------|--------|
| Quality score | **0.0** | **72.7** |
| Rows | 22 | 22 |
| Valid rows | 0 | 16 |
| Errors | 72 | 6 |
| Warnings | 19 | 4 |
| Information | 4 | 0 |
| Total findings | 95 | 10 |

Unmapped, the register produces four `MISSING_COLUMN` errors, which force the
score to zero and make every row untrusted, plus a `REQUIRED_FIELD` error on
every row for each of the four fields that now look empty, plus four
`UNEXPECTED_COLUMN` information findings for the headers that matched nothing.
None of those 95 findings describes anything wrong with the data.

Mapped, you get the 10 findings that are actually about the register — a
duplicate tag, a missing status, a missing power, a negative voltage, an unknown
status value, a panel that is not in the file, and a fan with no supply
information. Chapter [11](11-correcting-and-revalidating.md) works through
correcting them.

## Rules the mapping panel enforces for you

The panel will not let you build most invalid mappings, but the server checks
anyway, and its refusals are worth recognising if you ever send a mapping
yourself:

| Mistake | Response |
|---------|----------|
| Two headers mapped to the same field | `Multiple source headers map to the same canonical field: asset_tag.` |
| A target that is not one of the nine | `'asset_reference' is not a canonical field. Canonical fields are: asset_tag, asset_name, asset_type, location, panel_tag, circuit_ref, voltage_v, power_kw, status.` |
| A source header that is not in the file | `Mapped source headers are not present in the file: nope.` |
| A mapping that collides with a header that already matched | `Applying the mapping produces duplicate columns: asset_type.` |
| A mapping that is not valid JSON | `The column mapping must be a valid JSON object of source headers to canonical fields.` |

All five come back as HTTP 422, and the page shows them in the red banner. That
fourth one is the subtle case: mapping `Asset Name` to `asset_type` in a file
that already has an `Asset Type` column would produce two `asset_type` columns,
so it is refused rather than silently preferring one.

On a comparison, a mapping error about one file starts with that file, for
example `After file: Mapped source headers are not present in the file: tag.` An
error in the field `mapping` itself, such as invalid JSON, names no file, because
that field is for both.

Mapped source headers are normalized the same way as file headers, so
`{"Voltage (V)": "voltage_v"}` and `{"voltage (v)": "voltage_v"}` mean the same
thing.

## Mapping over the API

The same mapping is a `mapping` form field holding a JSON object of source
header to canonical field:

```bash
curl --fail-with-body --cookie-jar jar.txt --cookie jar.txt \
  -F "file=@sample-data/case-study/register-as-received.csv;type=text/csv" \
  -F 'mapping={"Tag":"asset_tag","Panel":"panel_tag","Voltage (V)":"voltage_v","Power (kW)":"power_kw"}' \
  http://localhost:8000/api/v1/validations
```

A comparison takes one mapping for each file. Chapter
[12](12-comparing-revisions.md) has the command.

To save the mapping under a name, send it as JSON. The option `--json` needs curl
7.82 or later:

```bash
curl --fail-with-body --cookie-jar jar.txt --cookie jar.txt \
  --json '{"name":"Block C","mapping":{"Tag":"asset_tag","Panel":"panel_tag","Voltage (V)":"voltage_v","Power (kW)":"power_kw"}}' \
  http://localhost:8000/api/v1/mappings
```

```json
{
  "id": "ddfcb3c6-6505-4bc3-b465-efaea0e855ae",
  "name": "Block C",
  "mapping": {"Tag": "asset_tag", "Panel": "panel_tag", "Voltage (V)": "voltage_v", "Power (kW)": "power_kw"},
  "panel_types": [],
  "created_at": "2027-01-02T06:59:26.648487Z",
  "updated_at": "2027-01-02T06:59:26.648487Z"
}
```

`GET /api/v1/mappings` lists yours in the order of their names. The `mapping` of
an entry is what the form field of an upload takes. This takes it from the list
and validates the next file with it:

```bash
curl -s --cookie jar.txt http://localhost:8000/api/v1/mappings \
  | python -c "import json,sys; print(json.dumps(next(m['mapping'] for m in json.load(sys.stdin) if m['name'] == 'Block C')))" \
  > mapping.json
curl --fail-with-body --cookie jar.txt \
  -F "file=@sample-data/case-study/register-corrected.csv;type=text/csv" \
  -F "mapping=<mapping.json" \
  http://localhost:8000/api/v1/validations
```

A saved mapping can also keep the panel types of its register
(chapter [3](03-preparing-a-register.md#getting-the-panel-hierarchy-right)). Add
`"panel_types": ["MCC", "DB"]` to the body. The answer and the list give them
back, each once and without the space around it, and the form field
`panel_types` of an upload takes them as they are. A validation has that form
field with or without a mapping. A comparison does not run the rules, so it
takes no panel types. Replacing a mapping without `panel_types` keeps the ones
that it has; an empty array takes them away. The **Validate file** tab of the
page sends the types of its
[field](#naming-the-panel-types-of-a-register), an empty array when the field is
empty. The **Compare revisions** tab sends none.

An upload uses a saved mapping in no other way: it takes no name. A mapping that
an upload would refuse is refused when you save it, for the reasons in the table
above. The other refusals:

| Request | Response |
|---------|----------|
| A name that you already use | HTTP 409, `A mapping named 'Block C' is already saved.` Add `"replace": true` to save over it. |
| A 51st mapping | HTTP 422, `No more than 50 mappings can be saved. Delete one first.` |
| A mapping without a column | HTTP 422, `A saved mapping must map at least one column.` |
| Panel types that are not a JSON array of texts | HTTP 422, `panel_types must be a JSON array of texts.` |
| A panel type that is blank or longer than 64 characters | HTTP 422, `Each panel type must have 1 to 64 characters.` |
| A panel type with a control character that is not white space. A tab or a line break counts as a space | HTTP 422, `A panel type cannot contain a control character.` |
| Panel types that are not valid Unicode text | HTTP 422, `panel_types must be valid Unicode text.` |
| A panel type with a character that cannot be printed, such as a zero-width space or a byte-order mark | HTTP 422, `A panel type cannot contain a character that cannot be printed, such as a zero-width space.` |
| A 21st panel type | HTTP 422, `No more than 20 panel types can be named.` |

A refusal of the panel types, of a saved mapping or of a validation, names the
field beside the sentence, so that a client can tell it from the other refusals
without reading the sentence:

```json
{"detail": "No more than 20 panel types can be named.", "field": "panel_types"}
```

`DELETE /api/v1/mappings/<id>` deletes one and answers 204. An identifier that
does not exist, or that is somebody else's, gives 404
`Saved mapping not found.`

You can also ask what the headers are without validating anything. This is what
the page does when you select a file, and it stores nothing:

```bash
curl -F "file=@sample-data/case-study/register-as-received.csv;type=text/csv" \
  http://localhost:8000/api/v1/inspections
```

```json
{
  "filename": "register-as-received.csv",
  "columns": [
    {"header": "Tag", "canonical_field": null},
    {"header": "Asset Name", "canonical_field": "asset_name"},
    {"header": "Asset Type", "canonical_field": "asset_type"},
    {"header": "Location", "canonical_field": "location"},
    {"header": "Panel", "canonical_field": null},
    {"header": "Circuit Ref", "canonical_field": "circuit_ref"},
    {"header": "Voltage (V)", "canonical_field": null},
    {"header": "Power (kW)", "canonical_field": null},
    {"header": "Status", "canonical_field": "status"}
  ],
  "unmatched_canonical_fields": ["asset_tag", "panel_tag", "voltage_v", "power_kw"]
}
```

## One limitation worth planning around

**In a comparison, a header has one choice for both files.** If both revisions
have a header `Rating` that means voltage in one and power in the other, the page
cannot say so. Rename it in one of your copies, or send a mapping for each file
over the API.

---

[← Uploading a file](04-uploading.md) · [Manual index](README.md) · [Next: Running a validation →](06-running-a-validation.md)
