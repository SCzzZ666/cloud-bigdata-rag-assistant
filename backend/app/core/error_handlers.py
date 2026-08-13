from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


def _envelope(success: bool, data: Any, message: str, error_code: str | None) -> dict[str, Any]:
    return {"success": success, "data": data, "message": message, "error_code": error_code}


def _jsonable_errors(raw_errors: list[Any]) -> list[dict[str, Any]]:
    """Convert FastAPI validation errors into JSON-serializable primitives.

    ``ctx.error`` may contain objects (e.g. pydantic ValueError) that the JSON
    encoder cannot serialize; only stable scalar fields are kept.
    """
    cleaned: list[dict[str, Any]] = []
    for error in raw_errors[:5]:
        entry: dict[str, Any] = {}
        for key in ("type", "loc", "msg", "input"):
            value = getattr(error, key, None)
            if value is not None:
                entry[key] = value
        cleaned.append(entry)
    return cleaned


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(False, exc.data, exc.message, exc.error_code),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_envelope(
                False,
                _jsonable_errors(exc.errors()),
                "Request validation failed.",
                "VALIDATION_ERROR",
            ),
        )

    @app.exception_handler(IntegrityError)
    async def handle_integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=_envelope(
                False,
                None,
                "A record with the same unique key already exists.",
                "ALREADY_EXISTS",
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content=_envelope(
                False,
                None,
                "Internal server error.",
                "INTERNAL_ERROR",
            ),
        )