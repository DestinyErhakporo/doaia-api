"""API errors and the one error envelope every endpoint uses."""

from __future__ import annotations

from .http import Detail, JsonObject


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: list[Detail] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or []
        self.headers = headers or {}


def envelope(error: ApiError, request_id: str) -> JsonObject:
    return {
        "error": {
            "code": error.code,
            "message": error.message,
            "request_id": request_id,
            "details": error.details,
        }
    }


def detail(field: str, message: str) -> Detail:
    return {"field": field, "message": message}


def invalid_request(message: str, details: list[Detail] | None = None) -> ApiError:
    return ApiError(400, "INVALID_REQUEST", message, details)


def unauthenticated() -> ApiError:
    return ApiError(401, "UNAUTHENTICATED", "Missing or invalid API key.")


def forbidden(message: str) -> ApiError:
    return ApiError(403, "FORBIDDEN", message)


def not_found(message: str = "The requested resource was not found.") -> ApiError:
    return ApiError(404, "RESOURCE_NOT_FOUND", message)


def invalid_state(message: str) -> ApiError:
    return ApiError(409, "INVALID_STATE", message)


def request_too_large(limit_bytes: int) -> ApiError:
    return ApiError(
        413, "REQUEST_TOO_LARGE", f"The request body is larger than {limit_bytes // 1024} KB."
    )


def validation_error(details: list[Detail], message: str = "The request is invalid.") -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, details)


def rate_limited(headers: dict[str, str]) -> ApiError:
    return ApiError(
        429,
        "RATE_LIMITED",
        "Too many requests. Retry after the number of seconds in the Retry-After header.",
        headers=headers,
    )


def internal_error() -> ApiError:
    return ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred.")


def service_unavailable() -> ApiError:
    return ApiError(503, "SERVICE_UNAVAILABLE", "The service is temporarily unavailable.")
