"""Application errors. ``code`` is a stable machine key that the UI translates."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status = 400

    def __init__(self, code: str, message: str, *, field: str | None = None, **params: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.field, self.params = code, message, field, params

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "field": self.field, "params": self.params}


class ValidationError(AppError):
    status = 422


class NotFoundError(AppError):
    status = 404

    def __init__(self, what: str = "resource") -> None:
        super().__init__("not_found", f"{what} not found", what=what)


class ConflictError(AppError):
    status = 409


class AuthError(AppError):
    status = 401


class ForbiddenError(AppError):
    status = 403


class LimitError(AppError):
    status = 402


class RateLimitedError(AppError):
    status = 429


class UnavailableError(AppError):
    """An upstream dependency cannot answer. Never replaced by invented data."""

    status = 503
