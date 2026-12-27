"""Convert domain/application exceptions into safe HTTP responses."""

import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.errors import AppError

logger = logging.getLogger(__name__)


async def app_error_handler(request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, AppError):
        logger.exception("unhandled application exception", extra={"path": request.url.path})
        return JSONResponse(status_code=500, content={"code": "internal_error", "message": "An internal error occurred.", "details": {}})
    status_by_category = {
        "invalid_input": 422,
        "not_found": 404,
        "conflict": 409,
        "upstream": 502,
        "internal": 500,
    }
    if error.category.value == "internal":
        logger.exception("internal application error", extra={"path": request.url.path})
    status = status_by_category[error.category.value]
    body = error.to_dict() if error.is_client_error else {
        "code": error.code,
        "message": "An internal error occurred.",
        "details": {},
    }
    return JSONResponse(status_code=status, content=body)
