from __future__ import annotations

from fastapi import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MULTIPART_OVERHEAD_BYTES = 1024 * 1024
REQUEST_TOO_LARGE_DETAIL = "The multipart request body is too large for this upload route."
MAX_SAVED_MAPPING_BYTES = 64 * 1024
SAVED_MAPPING_TOO_LARGE_DETAIL = "A saved mapping must be no larger than 64 KiB."


class RequestBodyTooLarge(OSError, HTTPException):
    """Trigger multipart-file cleanup while preserving an HTTP 413 response."""

    def __init__(self, detail: str) -> None:
        OSError.__init__(self, detail)
        HTTPException.__init__(
            self,
            status_code=413,
            detail=detail,
        )


class RequestBodyLimitMiddleware:
    """Reject oversized bodies before they are spooled or parsed."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        api_prefix: str,
        max_upload_bytes: int,
    ) -> None:
        self.app = app
        self.api_prefix = "/" + api_prefix.strip("/")
        self.max_upload_bytes = max_upload_bytes

    def _route_limit(self, scope: Scope) -> tuple[int, str] | None:
        """Return the most bytes that the route takes, and what it answers to more."""
        if scope.get("type") != "http" or scope.get("method") != "POST":
            return None
        path = str(scope.get("path", "")).rstrip("/")
        if path == f"{self.api_prefix}/validations":
            file_count = 1
        elif path == f"{self.api_prefix}/comparisons":
            file_count = 2
        elif path == f"{self.api_prefix}/inspections":
            file_count = 1
        elif path == f"{self.api_prefix}/mappings":
            return MAX_SAVED_MAPPING_BYTES, SAVED_MAPPING_TOO_LARGE_DETAIL
        else:
            return None
        limit = self.max_upload_bytes * file_count + MULTIPART_OVERHEAD_BYTES
        return limit, REQUEST_TOO_LARGE_DETAIL

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send, detail: str) -> None:
        response = JSONResponse(
            status_code=413,
            content={"detail": detail},
        )
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        route_limit = self._route_limit(scope)
        if route_limit is None:
            await self.app(scope, receive, send)
            return
        limit, detail = route_limit

        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > limit:
                    await self._reject(scope, receive, send, detail)
                    return
            except ValueError:
                # A malformed value cannot bypass the streaming byte counter.
                pass

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise RequestBodyTooLarge(detail)
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except RequestBodyTooLarge:
            if response_started:
                raise
            await self._reject(scope, receive, send, detail)
