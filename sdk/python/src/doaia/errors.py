"""The SDK's exceptions.

    DoaiaError
    |-- TransportError              no usable response arrived
    |   |-- DoaiaConnectionError
    |   `-- DoaiaTimeoutError
    |-- RunWaitTimeoutError         runs.wait() ran out of time
    `-- APIError                    the API answered with an error
        |-- InvalidRequestError     400
        |-- AuthenticationError     401
        |-- ForbiddenError          403
        |-- NotFoundError           404
        |-- ConflictError           409
        |   |-- InvalidStateError
        |   |-- RunNotCompletedError
        |   `-- IdempotencyConflictError
        |-- RequestTooLargeError    413
        |-- APIValidationError      422
        |-- RateLimitError          429
        `-- ServerError             500, 503

`APIValidationError` is not called ValidationError so it can't be confused with Pydantic's.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from .models.common import ErrorDetail
from .models.runs import Run


class DoaiaError(Exception):
    """Base class for everything the SDK raises on purpose."""


class TransportError(DoaiaError):
    """The request failed before a usable response came back."""


class DoaiaConnectionError(TransportError):
    """The server couldn't be reached."""


class DoaiaTimeoutError(TransportError):
    """The server didn't answer in time."""


class RunWaitTimeoutError(DoaiaError):
    """`runs.wait()` ran out of time. `run` is the last state it saw, if it saw one."""

    def __init__(self, message: str, run: Run | None = None, timeout: float | None = None) -> None:
        super().__init__(message)
        self.run = run
        self.timeout = timeout


class APIError(DoaiaError):
    """The API answered with an error. Keeps whatever the server sent."""

    def __init__(
        self,
        status: int,
        code: str | None = None,
        message: str = "",
        request_id: str | None = None,
        details: list[ErrorDetail] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message or f"The API answered {status}.")
        self.status = status
        self.code = code
        self.message = message
        self.request_id = request_id
        self.details = details or []
        self.headers = {key.lower(): value for key, value in (headers or {}).items()}

    def __str__(self) -> str:
        label = f"{self.status} {self.code}" if self.code else str(self.status)
        text = f"{label}: {self.message}" if self.message else label
        return f"{text} (request {self.request_id})" if self.request_id else text


class InvalidRequestError(APIError):
    """400. The request itself was wrong."""


class AuthenticationError(APIError):
    """401. The API key is missing or not accepted."""


class ForbiddenError(APIError):
    """403. The key is valid but the action isn't allowed, such as changing a predefined workflow."""


class NotFoundError(APIError):
    """404. The resource doesn't exist, has expired, or isn't visible to you."""


class ConflictError(APIError):
    """409. The request clashes with the current state of the resource."""


class InvalidStateError(ConflictError):
    """The action isn't valid for the resource's current state."""


class RunNotCompletedError(ConflictError):
    """Results were asked for before the run finished."""


class IdempotencyConflictError(ConflictError):
    """The idempotency key was used with a different request, or the first request is still running."""


class RequestTooLargeError(APIError):
    """413. The request body is over the size limit."""


class APIValidationError(APIError):
    """422. The request is well formed, but its content failed validation. See `details`."""


class RateLimitError(APIError):
    """429. Too many requests. `retry_after` is the number of seconds to wait, if the server said."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.retry_after = _seconds(self.headers.get("retry-after"))


class ServerError(APIError):
    """500 or 503. Something went wrong on the server's side."""


_BY_CODE: dict[str, type[APIError]] = {
    "INVALID_REQUEST": InvalidRequestError,
    "UNAUTHENTICATED": AuthenticationError,
    "FORBIDDEN": ForbiddenError,
    "RESOURCE_NOT_FOUND": NotFoundError,
    "INVALID_STATE": InvalidStateError,
    "RUN_NOT_COMPLETED": RunNotCompletedError,
    "IDEMPOTENCY_CONFLICT": IdempotencyConflictError,
    "REQUEST_TOO_LARGE": RequestTooLargeError,
    "VALIDATION_ERROR": APIValidationError,
    "RATE_LIMITED": RateLimitError,
    "INTERNAL_ERROR": ServerError,
    "SERVICE_UNAVAILABLE": ServerError,
}

_BY_STATUS: dict[int, type[APIError]] = {
    400: InvalidRequestError,
    401: AuthenticationError,
    403: ForbiddenError,
    404: NotFoundError,
    409: ConflictError,
    413: RequestTooLargeError,
    422: APIValidationError,
    429: RateLimitError,
    500: ServerError,
    503: ServerError,
}


def _seconds(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _details(raw: Any) -> list[ErrorDetail]:
    found: list[ErrorDetail] = []
    if isinstance(raw, list):
        for item in raw:
            try:
                found.append(ErrorDetail.model_validate(item))
            except ValidationError:
                continue
    return found


def error_from_response(status: int, body: object, headers: Mapping[str, str]) -> APIError:
    """Turn an error response into the right exception.

    The error code decides first, because several codes share one status. If the body isn't the
    usual envelope, the status decides. Nothing in the envelope is assumed to be present.
    """
    payload = body.get("error") if isinstance(body, dict) else None
    code: str | None = None
    message = ""
    request_id: str | None = None
    details: list[ErrorDetail] = []
    if isinstance(payload, dict):
        raw_code, raw_message, raw_id = (
            payload.get("code"),
            payload.get("message"),
            payload.get("request_id"),
        )
        code = raw_code if isinstance(raw_code, str) else None
        message = raw_message if isinstance(raw_message, str) else ""
        request_id = raw_id if isinstance(raw_id, str) else None
        details = _details(payload.get("details"))
    cls = _BY_CODE.get(code or "") or _BY_STATUS.get(status) or APIError
    return cls(status, code, message, request_id, details, headers)
