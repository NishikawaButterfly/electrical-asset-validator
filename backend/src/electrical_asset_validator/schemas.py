from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["error", "warning", "info"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    database: Literal["ok"]


class ConfigResponse(BaseModel):
    auth_required: bool
    retention_minutes: int


class IssueResponse(BaseModel):
    id: str
    severity: Severity
    rule: str
    row: int | None
    asset_tag: str | None
    field: str | None
    value: str | None
    message: str
    suggestion: str | None


class ValidationMetrics(BaseModel):
    total_rows: int
    valid_rows: int
    issue_count: int
    returned_issue_count: int
    issues_truncated: bool
    error_count: int
    warning_count: int
    info_count: int


class DownloadUrls(BaseModel):
    excel: str
    pdf: str


class ValidationResponse(BaseModel):
    id: str
    filename: str
    created_at: datetime
    software_version: str | None
    quality_score: float = Field(ge=0, le=100)
    # True exactly when the validation found no error, whatever the score and the warnings.
    can_be_accepted: bool
    # The panel types that the register named for itself, or None for a run
    # made before they were stored.
    panel_types: list[str] | None = None
    metrics: ValidationMetrics
    issues: list[IssueResponse]
    download_urls: DownloadUrls


class ValidationHistoryItem(BaseModel):
    id: str
    filename: str
    created_at: datetime
    software_version: str | None
    quality_score: float
    # As in ValidationResponse.
    can_be_accepted: bool
    panel_types: list[str] | None = None
    metrics: ValidationMetrics


class ValidationHistoryResponse(BaseModel):
    items: list[ValidationHistoryItem]
    total: int
    limit: int
    offset: int


class ComparisonSummary(BaseModel):
    added: int
    removed: int
    changed: int
    unchanged: int


class AssetSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_tag: str
    row: int = Field(ge=2)


class FieldChange(BaseModel):
    field: str
    before: Any | None
    after: Any | None


class ChangedAsset(BaseModel):
    asset_tag: str
    changes: list[FieldChange]


class ComparisonHistoryItem(BaseModel):
    id: str
    before_filename: str
    after_filename: str
    created_at: datetime
    software_version: str | None
    summary: ComparisonSummary


class ComparisonResponse(ComparisonHistoryItem):
    added: list[AssetSnapshot]
    removed: list[AssetSnapshot]
    changed: list[ChangedAsset]
    download_urls: DownloadUrls


class InspectedColumn(BaseModel):
    header: str
    canonical_field: str | None


class InspectionResponse(BaseModel):
    filename: str
    columns: list[InspectedColumn]
    unmatched_canonical_fields: list[str]


class SaveMappingRequest(BaseModel):
    # Any, so that services/saved_mapping.py refuses what is wrong, with one
    # sentence for the page to show, and the mapping in the words of an upload.
    name: Any = Field(json_schema_extra={"type": "string"})
    mapping: Any = Field(
        json_schema_extra={"type": "object", "additionalProperties": {"type": "string"}}
    )
    # Checked by services/validation.py, for the same reason.
    panel_types: Any = Field(
        default=None, json_schema_extra={"type": "array", "items": {"type": "string"}}
    )
    replace: bool = False


class SavedMappingResponse(BaseModel):
    id: str
    name: str
    mapping: dict[str, str]
    panel_types: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
