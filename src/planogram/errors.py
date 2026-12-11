"""RFC 9457 problem+json errors with stable codes.

Every code gets a test before it is raised (same discipline as repo 1.0).
Registered codes: NOT_FOUND, DUPLICATE_BARCODE, INVALID_MEASUREMENT,
PLACEMENT_OVERLAP, RULE_BLOCKED.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

TICKET_TYPE = "urn:planogram:error:{code}"


class Problem(Exception):
    def __init__(self, status: int, code: str, detail: str, title: str | None = None) -> None:
        self.status = status
        self.code = code
        self.detail = detail
        self.title = title or "Request failed"
        super().__init__(detail)


async def problem_handler(request: Request, exc: Problem) -> JSONResponse:
    _ = request  # handler signature required by Starlette
    return JSONResponse(
        status_code=exc.status,
        media_type="application/problem+json",
        content={
            "type": TICKET_TYPE.format(code=exc.code.lower()),
            "title": exc.title,
            "status": exc.status,
            "code": exc.code,
            "detail": exc.detail,
        },
    )
