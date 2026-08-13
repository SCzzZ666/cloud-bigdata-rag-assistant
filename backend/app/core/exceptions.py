from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class AppError(Exception):
    message: str
    error_code: str = "INTERNAL_ERROR"
    status_code: int = 500
    data: Optional[Any] = None

    def __init__(self, message: str, error_code: str = "INTERNAL_ERROR", status_code: int = 500, data: Optional[Any] = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.data = data


class NotFoundError(AppError):
    def __init__(self, message: str, error_code: str = "NOT_FOUND", data: Optional[Any] = None):
        super().__init__(message=message, error_code=error_code, status_code=404, data=data)


class AlreadyExistsError(AppError):
    def __init__(self, message: str, error_code: str = "ALREADY_EXISTS", data: Optional[Any] = None):
        super().__init__(message=message, error_code=error_code, status_code=409, data=data)


class ValidationError(AppError):
    def __init__(self, message: str, error_code: str = "VALIDATION_ERROR", status_code: int = 422, data: Optional[Any] = None):
        super().__init__(message=message, error_code=error_code, status_code=status_code, data=data)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Unauthorized.", error_code: str = "UNAUTHORIZED", data: Optional[Any] = None):
        super().__init__(message=message, error_code=error_code, status_code=401, data=data)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Forbidden.", error_code: str = "FORBIDDEN", data: Optional[Any] = None):
        super().__init__(message=message, error_code=error_code, status_code=403, data=data)