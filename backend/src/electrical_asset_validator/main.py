from __future__ import annotations

import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import PanelTypesRefused, router
from .config import Settings, get_settings
from .database import build_engine, build_session_factory
from .middleware import RequestBodyLimitMiddleware
from .migrations import bring_up_to_date
from .retention import enforce_retention

# Windows keeps the types of files in its registry, where any program can change them. A browser
# does not run a module that comes as text, so the page would stay empty.
_PAGE_TYPES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}


async def _refuse_request(_request: Request, refusal: Exception) -> JSONResponse:
    """Say what is wrong without the value, which a JSON answer may be unable to hold."""
    errors = cast("RequestValidationError", refusal).errors()
    detail = [{key: error[key] for key in ("type", "loc", "msg")} for error in errors]
    return JSONResponse({"detail": detail}, status_code=422)


async def _refuse_panel_types(_request: Request, refusal: Exception) -> JSONResponse:
    """Name the field beside the sentence, so that a client need not read the sentence."""
    refused = cast("PanelTypesRefused", refusal)
    return JSONResponse({"detail": refused.detail, "field": refused.field}, status_code=422)


def create_app(settings: Settings | None = None) -> FastAPI:
    runtime_settings = settings or get_settings()
    engine = build_engine(runtime_settings.database_url)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        try:
            bring_up_to_date(engine)
            yield
        finally:
            engine.dispose()

    docs_url = "/docs" if runtime_settings.docs_enabled else None
    redoc_url = "/redoc" if runtime_settings.docs_enabled else None
    openapi_url = "/openapi.json" if runtime_settings.docs_enabled else None
    application = FastAPI(
        title=runtime_settings.app_name,
        version=runtime_settings.app_version,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    application.add_exception_handler(RequestValidationError, _refuse_request)
    application.add_exception_handler(PanelTypesRefused, _refuse_panel_types)
    application.state.settings = runtime_settings
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.add_middleware(
        RequestBodyLimitMiddleware,
        api_prefix=runtime_settings.api_prefix,
        max_upload_bytes=runtime_settings.max_upload_mb * 1024 * 1024,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(
        router,
        prefix=runtime_settings.api_prefix,
        dependencies=[Depends(enforce_retention)],
    )
    if runtime_settings.static_dir is not None:
        static_root = Path(runtime_settings.static_dir)
        if not static_root.is_dir():
            raise ValueError(f"EAV_STATIC_DIR is not a directory: {static_root}")
        for suffix, media_type in _PAGE_TYPES.items():
            mimetypes.add_type(media_type, suffix)
        # Registered after the API router, so /api/v1 and /docs keep priority.
        application.mount("/", StaticFiles(directory=static_root, html=True), name="frontend")
    return application


app = create_app()
