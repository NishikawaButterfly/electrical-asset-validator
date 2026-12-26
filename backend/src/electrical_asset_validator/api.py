from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import cast

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from . import __version__
from .auth import get_scope_key, require_token
from .config import Settings
from .database import get_session
from .models import (
    ComparisonDiff,
    ComparisonRun,
    ValidationIssue,
    ValidationRun,
)
from .schemas import (
    AssetSnapshot,
    ChangedAsset,
    ComparisonResponse,
    ComparisonSummary,
    ConfigResponse,
    DownloadUrls,
    FieldChange,
    HealthResponse,
    InspectedColumn,
    InspectionResponse,
    IssueResponse,
    Severity,
    ValidationHistoryItem,
    ValidationMetrics,
    ValidationResponse,
)
from .services.comparison import compare_datasets
from .services.finding_value import shown_value
from .services.ingest import (
    CANONICAL_COLUMNS,
    Dataset,
    DatasetError,
    MappingError,
    normalize_header,
    parse_column_mapping,
    parse_dataset,
)
from .services.reports import build_excel_report, build_pdf_report
from .services.validation import validate_dataset

router = APIRouter()


def _settings(request: Request) -> Settings:
    # Starlette application state is untyped; create_app always stores Settings.
    settings: Settings = request.app.state.settings
    return settings


def _read_upload(upload: UploadFile, settings: Settings) -> bytes:
    if not upload.filename:
        raise HTTPException(status_code=400, detail="An uploaded filename is required.")
    maximum_bytes = settings.max_upload_mb * 1024 * 1024
    content = upload.file.read(maximum_bytes + 1)
    if len(content) > maximum_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Each file must be no larger than {settings.max_upload_mb} MB.",
        )
    return content


def _column_mapping(mapping: str | None) -> dict[str, str] | None:
    if mapping is None:
        return None
    try:
        return parse_column_mapping(mapping)
    except MappingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _parse_revision(
    label: str,
    upload: UploadFile,
    content: bytes,
    shared_mapping: dict[str, str] | None,
    own_mapping: str | None,
) -> Dataset:
    """Read one file of a comparison, naming the file in a mapping error."""
    try:
        mapping = shared_mapping if own_mapping is None else parse_column_mapping(own_mapping)
        return parse_dataset(upload.filename or "", content, mapping)
    except MappingError as exc:
        raise HTTPException(status_code=422, detail=f"{label} file: {exc}") from exc


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _safe_filename(filename: str | None, fallback: str) -> str:
    candidate = (filename or "").replace("\\", "/")
    name = Path(candidate).name.strip()[:255]
    return name or fallback


def _metrics(validation: ValidationRun) -> ValidationMetrics:
    return ValidationMetrics(
        total_rows=validation.total_rows,
        valid_rows=validation.valid_rows,
        issue_count=validation.issue_count,
        returned_issue_count=validation.returned_issue_count,
        issues_truncated=validation.issues_truncated,
        error_count=validation.error_count,
        warning_count=validation.warning_count,
        info_count=validation.info_count,
    )


def _validation_response(
    validation: ValidationRun,
    api_prefix: str = "/api/v1",
) -> ValidationResponse:
    route_prefix = "/" + api_prefix.strip("/")
    return ValidationResponse(
        id=validation.id,
        filename=validation.filename,
        created_at=_utc_datetime(validation.created_at),
        software_version=validation.software_version,
        quality_score=validation.quality_score,
        metrics=_metrics(validation),
        issues=[
            IssueResponse(
                id=str(issue.id),
                # The column stores a plain string; only the rule engine's
                # Severity literals are ever written to it.
                severity=cast(Severity, issue.severity),
                rule=issue.rule,
                row=issue.row_number,
                asset_tag=issue.asset_tag,
                field=issue.field,
                value=issue.value,
                message=issue.message,
                suggestion=issue.suggestion,
            )
            for issue in validation.issues
        ],
        download_urls=DownloadUrls(
            excel=f"{route_prefix}/validations/{validation.id}/report.xlsx",
            pdf=f"{route_prefix}/validations/{validation.id}/report.pdf",
        ),
    )


def _history_item(validation: ValidationRun) -> ValidationHistoryItem:
    return ValidationHistoryItem(
        id=validation.id,
        filename=validation.filename,
        created_at=_utc_datetime(validation.created_at),
        software_version=validation.software_version,
        quality_score=validation.quality_score,
        metrics=_metrics(validation),
    )


def _comparison_response(comparison: ComparisonRun) -> ComparisonResponse:
    return ComparisonResponse(
        id=comparison.id,
        before_filename=comparison.before_filename,
        after_filename=comparison.after_filename,
        created_at=_utc_datetime(comparison.created_at),
        summary=ComparisonSummary(
            added=comparison.added_count,
            removed=comparison.removed_count,
            changed=comparison.changed_count,
            unchanged=comparison.unchanged_count,
        ),
        added=[AssetSnapshot.model_validate(item) for item in comparison.added],
        removed=[AssetSnapshot.model_validate(item) for item in comparison.removed],
        changed=[
            ChangedAsset(
                asset_tag=item["asset_tag"],
                changes=[FieldChange.model_validate(change) for change in item.get("changes", [])],
            )
            for item in comparison.changed
        ],
    )


def _load_validation(
    session: Session,
    validation_id: str,
    scope_key: str,
) -> ValidationRun:
    validation = session.scalar(
        select(ValidationRun)
        .options(selectinload(ValidationRun.issues))
        .where(
            ValidationRun.id == validation_id,
            ValidationRun.session_token == scope_key,
        )
    )
    if validation is None:
        raise HTTPException(status_code=404, detail="Validation not found.")
    return validation


@router.get("/health", response_model=HealthResponse, tags=["system"])
def health(
    request: Request,
    session: Session = Depends(get_session),
) -> HealthResponse:
    session.execute(text("SELECT 1"))
    settings = _settings(request)
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        database="ok",
    )


@router.get("/config", response_model=ConfigResponse, tags=["system"])
def get_config(request: Request) -> ConfigResponse:
    """Capability discovery for clients, deliberately unauthenticated.

    The frontend must learn whether to ask the user for a token before it
    has one, and orchestrator health checks likewise keep ``/health`` open;
    neither route exposes stored data.
    """
    return ConfigResponse(auth_required=bool(_settings(request).api_tokens))


@router.post(
    "/validations",
    response_model=ValidationResponse,
    status_code=201,
    tags=["validations"],
)
def create_validation(
    request: Request,
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    session: Session = Depends(get_session),
    scope_key: str = Depends(get_scope_key),
) -> ValidationResponse:
    settings = _settings(request)
    content = _read_upload(file, settings)
    column_mapping = _column_mapping(mapping)
    try:
        dataset = parse_dataset(file.filename or "", content, column_mapping)
    except MappingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatasetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    outcome = validate_dataset(dataset)
    validation = ValidationRun(
        session_token=scope_key,
        filename=_safe_filename(file.filename, "upload"),
        software_version=__version__,
        quality_score=outcome.quality_score,
        total_rows=outcome.total_rows,
        valid_rows=outcome.valid_rows,
        issue_count=outcome.issue_count,
        returned_issue_count=outcome.returned_issue_count,
        issues_truncated=outcome.issues_truncated,
        error_count=outcome.error_count,
        warning_count=outcome.warning_count,
        info_count=outcome.info_count,
        records=outcome.records,
        source_columns=dataset.source_columns,
    )
    validation.issues = [
        ValidationIssue(
            severity=finding.severity,
            rule=finding.rule,
            row_number=finding.row,
            asset_tag=finding.asset_tag,
            field=finding.field,
            value=shown_value(finding.value),
            message=finding.message,
            suggestion=finding.suggestion,
        )
        for finding in outcome.findings
    ]
    session.add(validation)
    session.commit()
    return _validation_response(validation, settings.api_prefix)


@router.get(
    "/validations",
    response_model=list[ValidationHistoryItem],
    tags=["validations"],
)
def list_validations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    scope_key: str = Depends(get_scope_key),
) -> list[ValidationHistoryItem]:
    validations = session.scalars(
        select(ValidationRun)
        .where(ValidationRun.session_token == scope_key)
        .order_by(ValidationRun.created_at.desc(), ValidationRun.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_history_item(validation) for validation in validations]


@router.get(
    "/validations/{validation_id}",
    response_model=ValidationResponse,
    tags=["validations"],
)
def get_validation(
    request: Request,
    validation_id: str,
    session: Session = Depends(get_session),
    scope_key: str = Depends(get_scope_key),
) -> ValidationResponse:
    return _validation_response(
        _load_validation(session, validation_id, scope_key),
        _settings(request).api_prefix,
    )


@router.get(
    "/validations/{validation_id}/report.xlsx",
    response_class=StreamingResponse,
    tags=["reports"],
)
def download_excel_report(
    validation_id: str,
    session: Session = Depends(get_session),
    scope_key: str = Depends(get_scope_key),
) -> StreamingResponse:
    validation = _load_validation(session, validation_id, scope_key)
    report = build_excel_report(validation)
    return StreamingResponse(
        BytesIO(report),
        media_type=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        headers={
            "Content-Disposition": (f'attachment; filename="validation-{validation.id}.xlsx"')
        },
    )


@router.get(
    "/validations/{validation_id}/report.pdf",
    response_class=StreamingResponse,
    tags=["reports"],
)
def download_pdf_report(
    validation_id: str,
    session: Session = Depends(get_session),
    scope_key: str = Depends(get_scope_key),
) -> StreamingResponse:
    validation = _load_validation(session, validation_id, scope_key)
    report = build_pdf_report(validation)
    return StreamingResponse(
        BytesIO(report),
        media_type="application/pdf",
        headers={
            "Content-Disposition": (f'attachment; filename="validation-{validation.id}.pdf"')
        },
    )


@router.post(
    "/comparisons",
    response_model=ComparisonResponse,
    status_code=201,
    tags=["comparisons"],
)
def create_comparison(  # noqa: PLR0913, PLR0917 -- every parameter is a FastAPI injection point
    request: Request,
    before_file: UploadFile = File(...),
    after_file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    before_mapping: str | None = Form(default=None),
    after_mapping: str | None = Form(default=None),
    session: Session = Depends(get_session),
    scope_key: str = Depends(get_scope_key),
) -> ComparisonResponse:
    settings = _settings(request)
    before_content = _read_upload(before_file, settings)
    after_content = _read_upload(after_file, settings)
    shared_mapping = _column_mapping(mapping)
    if shared_mapping is not None and (before_mapping is not None or after_mapping is not None):
        raise HTTPException(
            status_code=422,
            detail=(
                "Send mapping for both files, or before_mapping and after_mapping, not both kinds."
            ),
        )
    try:
        before_dataset = _parse_revision(
            "Before", before_file, before_content, shared_mapping, before_mapping
        )
        after_dataset = _parse_revision(
            "After", after_file, after_content, shared_mapping, after_mapping
        )
        outcome = compare_datasets(before_dataset, after_dataset)
    except DatasetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    comparison = ComparisonRun(
        session_token=scope_key,
        before_filename=_safe_filename(before_file.filename, "before"),
        after_filename=_safe_filename(after_file.filename, "after"),
        added_count=len(outcome.added),
        removed_count=len(outcome.removed),
        changed_count=len(outcome.changed),
        unchanged_count=outcome.unchanged,
        added=outcome.added,
        removed=outcome.removed,
        changed=outcome.changed,
    )
    for item in outcome.added:
        comparison.diffs.append(
            ComparisonDiff(
                asset_tag=item["asset_tag"],
                change_type="added",
                field=None,
                before_value=None,
                after_value=item["row"],
            )
        )
    for item in outcome.removed:
        comparison.diffs.append(
            ComparisonDiff(
                asset_tag=item["asset_tag"],
                change_type="removed",
                field=None,
                before_value=item["row"],
                after_value=None,
            )
        )
    for item in outcome.changed:
        for change in item["changes"]:
            comparison.diffs.append(
                ComparisonDiff(
                    asset_tag=item["asset_tag"],
                    change_type="changed",
                    field=change["field"],
                    before_value=change["before"],
                    after_value=change["after"],
                )
            )

    session.add(comparison)
    session.commit()
    return _comparison_response(comparison)


@router.get(
    "/comparisons/{comparison_id}",
    response_model=ComparisonResponse,
    tags=["comparisons"],
)
def get_comparison(
    comparison_id: str,
    session: Session = Depends(get_session),
    scope_key: str = Depends(get_scope_key),
) -> ComparisonResponse:
    comparison = session.scalar(
        select(ComparisonRun).where(
            ComparisonRun.id == comparison_id,
            ComparisonRun.session_token == scope_key,
        )
    )
    if comparison is None:
        raise HTTPException(status_code=404, detail="Comparison not found.")
    return _comparison_response(comparison)


@router.post(
    "/inspections",
    response_model=InspectionResponse,
    tags=["inspections"],
    # Inspections store nothing, so they need authentication (when enabled)
    # but no scope key.
    dependencies=[Depends(require_token)],
)
def create_inspection(
    request: Request,
    file: UploadFile = File(...),
) -> InspectionResponse:
    settings = _settings(request)
    content = _read_upload(file, settings)
    try:
        dataset = parse_dataset(file.filename or "", content)
    except DatasetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    columns = []
    for header in dataset.source_columns:
        normalized = normalize_header(header)
        columns.append(
            InspectedColumn(
                header=header,
                canonical_field=(normalized if normalized in CANONICAL_COLUMNS else None),
            )
        )
    unmatched = [field for field in CANONICAL_COLUMNS if field not in dataset.present_columns]
    return InspectionResponse(
        filename=_safe_filename(file.filename, "upload"),
        columns=columns,
        unmatched_canonical_fields=unmatched,
    )
