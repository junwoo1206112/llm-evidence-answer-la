"""API 오류 응답 계약: {"error": {"code", "message", "details?"}}."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    code = "E_INTERNAL"
    status_code = 500

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details

    def to_body(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            error["details"] = self.details
        return {"error": error}


class NotFoundError(AppError):
    code = "E_NOT_FOUND"
    status_code = 404


class ConflictError(AppError):
    code = "E_CONFLICT"
    status_code = 409


class ValidationError(AppError):
    code = "E_VALIDATION"
    status_code = 422


class ForbiddenError(AppError):
    code = "E_FORBIDDEN"
    status_code = 403


class ProviderDisabledError(AppError):
    code = "E_PROVIDER_DISABLED"
    status_code = 403
