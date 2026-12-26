from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import get_close_matches
from math import isfinite
from typing import Any, Literal

from .ingest import CANONICAL_COLUMNS, Dataset, normalize_header
from .spelling import SpellingCheck, index_repeated_values, wording

Severity = Literal["error", "warning", "info"]

ASSET_TAG_PATTERN = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*$")
CIRCUIT_PATTERN = re.compile(r"^[A-Z0-9]+(?:[-/.][A-Z0-9]+)*$")
ALLOWED_STATUSES = (
    "active",
    "standby",
    "maintenance",
    "decommissioned",
)
ROW_REQUIRED_FIELDS = (
    "asset_tag",
    "asset_name",
    "asset_type",
    "location",
    "voltage_v",
    "power_kw",
    "status",
)
PANEL_TYPE_MARKERS = (
    "panel",
    "switchboard",
    "distribution board",
    "distribution_board",
)
MAX_ELECTRICAL_VALUE = 1_000_000
MAX_ASSET_TAG_CHARACTERS = 128
MAX_FINDINGS = 10_000
MAX_LOOP_ASSETS_SHOWN = 10
# A value seen on at least this many rows counts as repeated, whether that
# makes it a duplicate to report or an established spelling to suggest.
MIN_REPEATED_OCCURRENCES = 2


@dataclass(frozen=True)
class Finding:
    severity: Severity
    rule: str
    row: int | None
    asset_tag: str | None
    field: str | None
    message: str
    suggestion: str | None = None
    # The value that the rule rejected, as the register has it, or the one that
    # ties the rows of a finding about several.
    value: str | None = None


class FindingCollector(list[Finding]):
    """Retain a bounded set of actionable findings for one validation."""

    def __init__(self) -> None:
        super().__init__()
        self._truncated = False
        self.total_count = 0
        self.error_count = 0
        self.warning_count = 0
        self.info_count = 0
        self.error_rows: set[int] = set()
        self.dataset_error = False

    def append(self, finding: Finding) -> None:
        self.total_count += 1
        if finding.severity == "error":
            self.error_count += 1
            if finding.row is None:
                self.dataset_error = True
            else:
                self.error_rows.add(finding.row)
        elif finding.severity == "warning":
            self.warning_count += 1
        else:
            self.info_count += 1

        # Reserve the final slot for a visible truncation notice.
        if len(self) < MAX_FINDINGS - 1:
            super().append(finding)
            return
        self._truncated = True

    def append_notice(self, finding: Finding) -> None:
        """Append a finding about the run itself, which is returned even if details are cut."""
        if len(self) == MAX_FINDINGS - 1:
            self.pop()
            self._truncated = True
        self.append(finding)

    @property
    def truncated(self) -> bool:
        return self._truncated

    def finalize(self) -> None:
        if not self._truncated:
            return
        super().append(
            Finding(
                severity="warning",
                rule="FINDING_LIMIT_REACHED",
                row=None,
                asset_tag=None,
                field=None,
                message=(
                    f"The validation reached the {MAX_FINDINGS:,}-finding output "
                    "limit. Correct the listed findings and run validation again."
                ),
            )
        )


@dataclass(frozen=True)
class ValidationOutcome:
    records: list[dict[str, Any]]
    findings: list[Finding]
    quality_score: float
    total_rows: int
    valid_rows: int
    error_count: int
    warning_count: int
    info_count: int
    returned_issue_count: int
    issues_truncated: bool

    @property
    def issue_count(self) -> int:
        return self.error_count + self.warning_count + self.info_count


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def compact_spaces(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value).strip())


def normalize_asset_tag(value: Any) -> str:
    tag = compact_spaces(value).upper()
    tag = re.sub(r"[\s_]+", "-", tag)
    return re.sub(r"-+", "-", tag)


def normalize_circuit(value: Any) -> str:
    circuit = compact_spaces(value).upper()
    circuit = re.sub(r"[\s_]+", "-", circuit)
    return re.sub(r"-+", "-", circuit)


def normalize_category(value: Any) -> str:
    return compact_spaces(value).casefold().replace("-", "_").replace(" ", "_")


def is_panel_asset(asset_type: Any) -> bool:
    if is_blank(asset_type):
        return False
    normalized = compact_spaces(asset_type).casefold()
    return any(marker in normalized for marker in PANEL_TYPE_MARKERS)


def parse_number(value: Any) -> float | None:
    if is_blank(value) or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    return parsed if isfinite(parsed) else None


def _add_required_findings(
    dataset: Dataset,
    findings: FindingCollector,
) -> None:
    for field in CANONICAL_COLUMNS:
        if field not in dataset.present_columns:
            findings.append(
                Finding(
                    severity="error",
                    rule="MISSING_COLUMN",
                    row=None,
                    asset_tag=None,
                    field=field,
                    message=f"Required column '{field}' is missing.",
                    suggestion=field,
                )
            )
    headers = {normalize_header(header): header.strip() for header in dataset.source_columns}
    for field in dataset.unexpected_columns:
        findings.append(
            Finding(
                severity="info",
                rule="UNEXPECTED_COLUMN",
                row=None,
                asset_tag=None,
                field=field,
                message=f"Column '{field}' is not part of the canonical schema.",
                suggestion=None,
                value=headers[field],
            )
        )


def _add_naming_findings(
    records: list[dict[str, Any]],
    row_numbers: list[int],
    findings: FindingCollector,
) -> None:
    spelling_check = SpellingCheck()
    fields = ("asset_type", "location")
    for field in fields:
        values = [
            compact_spaces(record[field]) for record in records if not is_blank(record.get(field))
        ]
        if not values:
            continue

        variants: dict[str, Counter[str]] = defaultdict(Counter)
        for value in values:
            variants[value.casefold()][value] += 1
        preferred_by_key = {key: counts.most_common(1)[0][0] for key, counts in variants.items()}

        canonical_counts = Counter(value.casefold() for value in values)
        canonical_labels = {key: preferred_by_key[key] for key in canonical_counts}
        repeated_values = index_repeated_values(
            key for key, count in canonical_counts.items() if count >= MIN_REPEATED_OCCURRENCES
        )
        # Room 101 and Room 102 are one wording on two rows, not two spellings.
        wording_counts: Counter[tuple[str, ...]] = Counter()
        for key, count in canonical_counts.items():
            wording_counts[wording(key)] += count

        for row_number, record in zip(row_numbers, records, strict=True):
            raw_value = record.get(field)
            if is_blank(raw_value):
                continue
            compact = compact_spaces(raw_value)
            key = compact.casefold()
            preferred = preferred_by_key[key]
            # Its suggestion has the right spaces too, so one warning is enough.
            if compact != preferred:
                findings.append(
                    Finding(
                        severity="warning",
                        rule="NAMING_NORMALIZATION",
                        row=row_number,
                        asset_tag=_display_tag(record),
                        field=field,
                        message=f"Use a consistent spelling for '{field}'.",
                        suggestion=preferred,
                        value=str(raw_value),
                    )
                )
                continue

            _add_whitespace_finding(row_number, record, field, findings)
            if not repeated_values or wording_counts[wording(key)] != 1:
                continue
            closest = spelling_check.closest(key, repeated_values)
            if closest is not None:
                findings.append(
                    Finding(
                        severity="warning",
                        rule="POSSIBLE_TYPO",
                        row=row_number,
                        asset_tag=_display_tag(record),
                        field=field,
                        message=f"'{compact}' may be a typo or naming variant.",
                        suggestion=canonical_labels[closest],
                        value=str(raw_value),
                    )
                )

    if spelling_check.unchecked_values:
        findings.append_notice(
            Finding(
                severity="info",
                rule="TYPO_CHECK_INCOMPLETE",
                row=None,
                asset_tag=None,
                field=None,
                message=spelling_check.unchecked_message(),
            )
        )


def _display_tag(record: dict[str, Any]) -> str | None:
    value = record.get("asset_tag")
    return None if is_blank(value) else str(value)


def _add_asset_tag_findings(
    row_number: int,
    asset_tag: str,
    findings: FindingCollector,
) -> None:
    normalized_tag = normalize_asset_tag(asset_tag)
    if len(asset_tag) > MAX_ASSET_TAG_CHARACTERS:
        findings.append(
            Finding(
                severity="error",
                rule="ASSET_TAG_LENGTH",
                row=row_number,
                asset_tag=asset_tag,
                field="asset_tag",
                message=(
                    f"Asset tags may contain no more than {MAX_ASSET_TAG_CHARACTERS} characters."
                ),
                value=asset_tag,
            )
        )
    if not ASSET_TAG_PATTERN.fullmatch(asset_tag):
        suggestion = normalized_tag if ASSET_TAG_PATTERN.fullmatch(normalized_tag) else None
        findings.append(
            Finding(
                severity="error",
                rule="ASSET_TAG_FORMAT",
                row=row_number,
                asset_tag=asset_tag,
                field="asset_tag",
                message=(
                    "Asset tags must start with a letter and contain only "
                    "uppercase letters, numbers, and hyphens."
                ),
                suggestion=suggestion,
                value=asset_tag,
            )
        )


def _add_electrical_findings(
    row_number: int,
    record: dict[str, Any],
    asset_tag: str | None,
    rating_texts: dict[str, dict[int, str]],
    findings: FindingCollector,
) -> None:
    for field, minimum, inclusive in (
        ("voltage_v", 0, False),
        ("power_kw", 0, True),
    ):
        value = record.get(field)
        if is_blank(value):
            continue
        text = rating_texts.get(field, {}).get(row_number, str(value))
        parsed = parse_number(value)
        if parsed is None:
            findings.append(
                Finding(
                    severity="error",
                    rule="INVALID_NUMBER",
                    row=row_number,
                    asset_tag=asset_tag,
                    field=field,
                    message=f"'{field}' must be a finite number.",
                    value=text,
                )
            )
            continue
        below_minimum = parsed < minimum if inclusive else parsed <= minimum
        if below_minimum or parsed > MAX_ELECTRICAL_VALUE:
            boundary = "at least 0" if inclusive else "greater than 0"
            findings.append(
                Finding(
                    severity="error",
                    rule="VALUE_OUT_OF_RANGE",
                    row=row_number,
                    asset_tag=asset_tag,
                    field=field,
                    message=(
                        f"'{field}' must be {boundary} and no greater than "
                        f"{MAX_ELECTRICAL_VALUE:,}."
                    ),
                    value=text,
                )
            )


def _add_status_findings(
    row_number: int,
    record: dict[str, Any],
    asset_tag: str | None,
    findings: FindingCollector,
) -> None:
    status = record.get("status")
    if is_blank(status):
        return
    normalized_status = normalize_category(status)
    if normalized_status not in ALLOWED_STATUSES:
        matches = get_close_matches(normalized_status, ALLOWED_STATUSES, n=1, cutoff=0.8)
        findings.append(
            Finding(
                severity="error",
                rule="INVALID_STATUS",
                row=row_number,
                asset_tag=asset_tag,
                field="status",
                message=("Status must be one of: " + ", ".join(ALLOWED_STATUSES) + "."),
                suggestion=matches[0] if matches else None,
                value=str(status),
            )
        )
    elif str(status) != normalized_status:
        findings.append(
            Finding(
                severity="warning",
                rule="NAMING_NORMALIZATION",
                row=row_number,
                asset_tag=asset_tag,
                field="status",
                message="Use the canonical lowercase status value.",
                suggestion=normalized_status,
                value=str(status),
            )
        )


def _add_whitespace_finding(
    row_number: int,
    record: dict[str, Any],
    field: str,
    findings: FindingCollector,
) -> None:
    value = record.get(field)
    if is_blank(value) or str(value) == compact_spaces(value):
        return
    findings.append(
        Finding(
            severity="warning",
            rule="NAMING_NORMALIZATION",
            row=row_number,
            asset_tag=_display_tag(record),
            field=field,
            message=f"Remove repeated whitespace from '{field}'.",
            suggestion=compact_spaces(value),
            value=str(value),
        )
    )


def _add_row_findings(
    dataset: Dataset,
    findings: FindingCollector,
) -> tuple[dict[str, list[int]], dict[str, dict[str, Any]]]:
    """Run the per-row rules; return the tag-to-rows and tag-to-record indexes."""
    tag_rows: dict[str, list[int]] = defaultdict(list)
    records_by_tag: dict[str, dict[str, Any]] = {}

    for row_number, record in zip(dataset.row_numbers, dataset.records, strict=True):
        asset_tag = _display_tag(record)
        for field in ROW_REQUIRED_FIELDS:
            if is_blank(record.get(field)):
                findings.append(
                    Finding(
                        severity="error",
                        rule="REQUIRED_FIELD",
                        row=row_number,
                        asset_tag=asset_tag,
                        field=field,
                        message=f"'{field}' is required.",
                    )
                )

        if asset_tag is not None:
            normalized_tag = normalize_asset_tag(asset_tag)
            tag_rows[normalized_tag].append(row_number)
            records_by_tag.setdefault(normalized_tag, record)
            _add_asset_tag_findings(row_number, asset_tag, findings)

        _add_electrical_findings(row_number, record, asset_tag, dataset.rating_texts, findings)
        _add_status_findings(row_number, record, asset_tag, findings)
        _add_whitespace_finding(row_number, record, "asset_name", findings)

    return tag_rows, records_by_tag


def _add_duplicate_tag_findings(
    tag_rows: dict[str, list[int]],
    records_by_row: dict[int, dict[str, Any]],
    findings: FindingCollector,
) -> None:
    for normalized_tag, row_numbers in tag_rows.items():
        if len(row_numbers) < MIN_REPEATED_OCCURRENCES:
            continue
        for row_number in row_numbers:
            record = records_by_row[row_number]
            findings.append(
                Finding(
                    severity="error",
                    rule="DUPLICATE_ASSET_TAG",
                    row=row_number,
                    asset_tag=_display_tag(record),
                    field="asset_tag",
                    message=f"Asset tag '{normalized_tag}' occurs more than once.",
                    suggestion=None,
                    value=normalized_tag,
                )
            )


def _add_panel_findings(
    row_number: int,
    record: dict[str, Any],
    asset_tag: str | None,
    records_by_tag: dict[str, dict[str, Any]],
    findings: FindingCollector,
) -> str:
    """Check one row's panel reference; return the normalized panel tag."""
    panel_tag = record.get("panel_tag")
    normalized_panel = normalize_asset_tag(panel_tag)
    if not ASSET_TAG_PATTERN.fullmatch(str(panel_tag)):
        suggestion = normalized_panel if ASSET_TAG_PATTERN.fullmatch(normalized_panel) else None
        findings.append(
            Finding(
                severity="warning",
                rule="ASSET_TAG_FORMAT",
                row=row_number,
                asset_tag=asset_tag,
                field="panel_tag",
                message="Panel references must use the canonical asset-tag format.",
                suggestion=suggestion,
                value=str(panel_tag),
            )
        )
    target = records_by_tag.get(normalized_panel)
    if target is None:
        findings.append(
            Finding(
                severity="warning",
                rule="UNKNOWN_PANEL_REFERENCE",
                row=row_number,
                asset_tag=asset_tag,
                field="panel_tag",
                message=f"Panel '{normalized_panel}' is not present in this register.",
                value=str(panel_tag),
            )
        )
        return normalized_panel

    if not is_panel_asset(target.get("asset_type")):
        findings.append(
            Finding(
                severity="warning",
                rule="INVALID_PANEL_REFERENCE",
                row=row_number,
                asset_tag=asset_tag,
                field="panel_tag",
                message=(f"Referenced asset '{normalized_panel}' is not classified as a panel."),
                value=normalized_panel,
            )
        )
    source_location = record.get("location")
    target_location = target.get("location")
    if (
        not is_blank(source_location)
        and not is_blank(target_location)
        and compact_spaces(source_location).casefold()
        != compact_spaces(target_location).casefold()
    ):
        findings.append(
            Finding(
                severity="warning",
                rule="PANEL_LOCATION_MISMATCH",
                row=row_number,
                asset_tag=asset_tag,
                field="panel_tag",
                message=(f"Asset location differs from panel '{normalized_panel}' location."),
                suggestion=str(target_location),
                value=normalized_panel,
            )
        )
    return normalized_panel


def _add_reference_findings(
    dataset: Dataset,
    records_by_tag: dict[str, dict[str, Any]],
    findings: FindingCollector,
) -> dict[tuple[str, str], list[int]]:
    """Run the cross-reference rules; return rows indexed by panel and circuit."""
    circuit_rows: dict[tuple[str, str], list[int]] = defaultdict(list)
    for row_number, record in zip(dataset.row_numbers, dataset.records, strict=True):
        asset_tag = _display_tag(record)
        panel_tag = record.get("panel_tag")
        circuit_ref = record.get("circuit_ref")
        panel_asset = is_panel_asset(record.get("asset_type"))
        decommissioned = normalize_category(record.get("status")) == "decommissioned"

        if not panel_asset and not decommissioned:
            if is_blank(panel_tag):
                findings.append(
                    Finding(
                        severity="warning",
                        rule="MISSING_PANEL_REFERENCE",
                        row=row_number,
                        asset_tag=asset_tag,
                        field="panel_tag",
                        message="A non-panel asset should reference its supplying panel.",
                    )
                )
            if is_blank(circuit_ref):
                findings.append(
                    Finding(
                        severity="warning",
                        rule="MISSING_CIRCUIT_REFERENCE",
                        row=row_number,
                        asset_tag=asset_tag,
                        field="circuit_ref",
                        message="A non-panel asset should reference its supplying circuit.",
                    )
                )

        normalized_panel: str | None = None
        if not is_blank(panel_tag):
            normalized_panel = _add_panel_findings(
                row_number, record, asset_tag, records_by_tag, findings
            )

        if not is_blank(circuit_ref):
            normalized_circuit = normalize_circuit(circuit_ref)
            if not CIRCUIT_PATTERN.fullmatch(str(circuit_ref)):
                suggestion = (
                    normalized_circuit if CIRCUIT_PATTERN.fullmatch(normalized_circuit) else None
                )
                findings.append(
                    Finding(
                        severity="warning",
                        rule="CIRCUIT_REFERENCE_FORMAT",
                        row=row_number,
                        asset_tag=asset_tag,
                        field="circuit_ref",
                        message=(
                            "Circuit references may contain uppercase letters, numbers, "
                            "hyphens, slashes, and periods."
                        ),
                        suggestion=suggestion,
                        value=str(circuit_ref),
                    )
                )
            if normalized_panel is not None and not decommissioned:
                circuit_rows[(normalized_panel, normalized_circuit)].append(row_number)
    return circuit_rows


def _add_duplicate_circuit_findings(
    circuit_rows: dict[tuple[str, str], list[int]],
    records_by_row: dict[int, dict[str, Any]],
    findings: FindingCollector,
) -> None:
    for (panel_tag, circuit_ref), row_numbers in circuit_rows.items():
        if len(row_numbers) < MIN_REPEATED_OCCURRENCES:
            continue
        for row_number in row_numbers:
            record = records_by_row[row_number]
            findings.append(
                Finding(
                    severity="warning",
                    rule="DUPLICATE_CIRCUIT_REFERENCE",
                    row=row_number,
                    asset_tag=_display_tag(record),
                    field="circuit_ref",
                    message=(
                        f"Circuit '{circuit_ref}' on panel '{panel_tag}' is assigned "
                        "to multiple active assets."
                    ),
                    value=circuit_ref,
                )
            )


def _supply_loops(suppliers: dict[str, str]) -> Iterator[list[str]]:
    """Yield the assets of each loop. An asset has one supplier, so no walk up has a branch."""
    seen: set[str] = set()
    for start in suppliers:
        walk: list[str] = []
        asset = start
        while asset in suppliers and asset not in seen:
            seen.add(asset)
            walk.append(asset)
            asset = suppliers[asset]
        if asset in walk:
            yield walk[walk.index(asset) :]


def _add_supply_loop_findings(
    tag_rows: dict[str, list[int]],
    records_by_tag: dict[str, dict[str, Any]],
    findings: FindingCollector,
) -> None:
    """Report each loop once, on its first row, with the path through it."""
    suppliers = {
        tag: normalize_asset_tag(record["panel_tag"])
        for tag, record in records_by_tag.items()
        if not is_blank(record.get("panel_tag"))
    }
    for loop in _supply_loops(suppliers):
        first = min(range(len(loop)), key=lambda place: tag_rows[loop[place]][0])
        path = loop[first:] + loop[:first]
        record = records_by_tag[path[0]]
        if len(path) == 1:
            message = "The asset names itself as its panel."
        else:
            steps = [
                f"{_display_tag(records_by_tag[tag])} (row {tag_rows[tag][0]})"
                for tag in path[:MAX_LOOP_ASSETS_SHOWN]
            ]
            if len(path) > MAX_LOOP_ASSETS_SHOWN:
                steps.append(f"{len(path) - MAX_LOOP_ASSETS_SHOWN:,} more")
            message = (
                "The supply goes round in a loop, each asset fed from the next: "
                f"{' → '.join(steps)} → {_display_tag(record)}."
            )
        findings.append(
            Finding(
                severity="error" if len(path) == 1 else "warning",
                rule="SUPPLY_LOOP",
                row=tag_rows[path[0]][0],
                asset_tag=_display_tag(record),
                field="panel_tag",
                message=message,
                value=str(record["panel_tag"]),
            )
        )


def _quality_score(findings: FindingCollector, total_rows: int) -> float:
    if findings.dataset_error:
        return 0.0
    penalty = findings.error_count * 8 + findings.warning_count * 3
    maximum_penalty = max(10, total_rows * 10)
    quality_score = round(max(0.0, 100.0 - penalty * 100 / maximum_penalty), 1)
    if findings.error_count or findings.warning_count:
        quality_score = min(quality_score, 99.9)
    return quality_score


def validate_dataset(dataset: Dataset) -> ValidationOutcome:
    findings = FindingCollector()
    records = dataset.records
    records_by_row = dict(zip(dataset.row_numbers, records, strict=True))

    _add_required_findings(dataset, findings)
    tag_rows, records_by_tag = _add_row_findings(dataset, findings)
    _add_duplicate_tag_findings(tag_rows, records_by_row, findings)
    circuit_rows = _add_reference_findings(dataset, records_by_tag, findings)
    _add_duplicate_circuit_findings(circuit_rows, records_by_row, findings)
    _add_supply_loop_findings(tag_rows, records_by_tag, findings)
    _add_naming_findings(records, dataset.row_numbers, findings)
    findings.finalize()

    total_rows = len(records)
    valid_rows = 0 if findings.dataset_error else total_rows - len(findings.error_rows)
    return ValidationOutcome(
        records=records,
        findings=findings,
        quality_score=_quality_score(findings, total_rows),
        total_rows=total_rows,
        valid_rows=valid_rows,
        error_count=findings.error_count,
        warning_count=findings.warning_count,
        info_count=findings.info_count,
        returned_issue_count=len(findings),
        issues_truncated=findings.truncated,
    )
