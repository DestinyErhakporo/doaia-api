import pytest
from pydantic import ValidationError

from doaia import (
    APIError,
    APIValidationError,
    AuthenticationError,
    ConflictError,
    DoaiaConnectionError,
    DoaiaError,
    DoaiaTimeoutError,
    ForbiddenError,
    IdempotencyConflictError,
    InvalidRequestError,
    InvalidStateError,
    NotFoundError,
    RateLimitError,
    RequestTooLargeError,
    RunNotCompletedError,
    RunWaitTimeoutError,
    ServerError,
    TransportError,
)
from doaia.errors import error_from_response

from .spec import SPEC, error_example

RESPONSES = {
    "BadRequest": (400, InvalidRequestError),
    "Unauthorized": (401, AuthenticationError),
    "Forbidden": (403, ForbiddenError),
    "NotFound": (404, NotFoundError),
    "Conflict": (409, InvalidStateError),
    "PayloadTooLarge": (413, RequestTooLargeError),
    "ValidationError": (422, APIValidationError),
    "TooManyRequests": (429, RateLimitError),
    "InternalError": (500, ServerError),
    "ServiceUnavailable": (503, ServerError),
}


def test_every_error_response_in_the_contract_is_covered() -> None:
    assert set(RESPONSES) == set(SPEC["components"]["responses"])


@pytest.mark.parametrize("name", sorted(RESPONSES))
def test_each_documented_error_becomes_the_right_exception(name: str) -> None:
    status, expected = RESPONSES[name]
    body = error_example(name)
    headers = {"Retry-After": "1"} if status == 429 else {}
    error = error_from_response(status, body, headers)
    assert type(error) is expected
    assert error.status == status and error.code == body["error"]["code"]
    assert (
        error.message == body["error"]["message"]
        and error.request_id == body["error"]["request_id"]
    )


def test_validation_details_are_kept() -> None:
    error = error_from_response(422, error_example("ValidationError"), {})
    assert [(d.field, d.message) for d in error.details] == [
        ("steps[1].input.value", "References an output of a step that is not declared earlier.")
    ]


def test_the_code_decides_between_the_409_errors() -> None:
    def envelope(code: str) -> dict[str, object]:
        return {"error": {"code": code, "message": "m", "request_id": "r", "details": []}}

    assert type(error_from_response(409, envelope("RUN_NOT_COMPLETED"), {})) is RunNotCompletedError
    assert (
        type(error_from_response(409, envelope("IDEMPOTENCY_CONFLICT"), {}))
        is IdempotencyConflictError
    )
    assert type(error_from_response(409, envelope("INVALID_STATE"), {})) is InvalidStateError
    assert type(error_from_response(409, envelope("SOMETHING_NEW"), {})) is ConflictError


def test_the_status_decides_when_the_body_is_not_the_usual_envelope() -> None:
    for body in (
        None,
        "oops",
        {"detail": "x"},
        {"error": "x"},
        {"error": {}},
        {"error": {"code": 5}},
    ):
        error = error_from_response(503, body, {})
        assert type(error) is ServerError and error.code is None and error.request_id is None
    assert type(error_from_response(418, None, {})) is APIError


def test_missing_optional_fields_are_fine_and_bad_details_are_skipped() -> None:
    body = {
        "error": {
            "code": "VALIDATION_ERROR",
            "details": [{"field": "a"}, {"field": "b", "message": "bad"}, 7],
        }
    }
    error = error_from_response(422, body, {})
    assert error.message == "" and [d.field for d in error.details] == ["b"]


def test_rate_limit_error_reads_retry_after() -> None:
    assert error_from_response(429, None, {"Retry-After": "2.5"}).retry_after == 2.5  # type: ignore[attr-defined]
    assert error_from_response(429, None, {"retry-after": "soon"}).retry_after is None  # type: ignore[attr-defined]
    assert error_from_response(429, None, {}).retry_after is None  # type: ignore[attr-defined]


def test_headers_are_kept_in_lower_case() -> None:
    error = error_from_response(429, None, {"X-RateLimit-Limit": "60"})
    assert error.headers == {"x-ratelimit-limit": "60"}


def test_an_error_reads_well_as_text() -> None:
    error = error_from_response(404, error_example("NotFound"), {})
    assert (
        str(error)
        == "404 RESOURCE_NOT_FOUND: The requested resource was not found. (request req_01JXYZ127)"
    )
    assert str(APIError(500)) == "500"


def test_the_hierarchy() -> None:
    assert issubclass(TransportError, DoaiaError) and issubclass(APIError, DoaiaError)
    assert issubclass(DoaiaConnectionError, TransportError) and issubclass(
        DoaiaTimeoutError, TransportError
    )
    assert not issubclass(TransportError, APIError) and not issubclass(APIError, TransportError)
    for conflict in (InvalidStateError, RunNotCompletedError, IdempotencyConflictError):
        assert issubclass(conflict, ConflictError) and issubclass(conflict, APIError)
    assert issubclass(RunWaitTimeoutError, DoaiaError)
    assert not issubclass(RunWaitTimeoutError, (TransportError, APIError))
    assert not issubclass(APIValidationError, ValidationError)
    assert not issubclass(APIError, ValueError)


def test_the_wait_timeout_error_carries_what_it_last_saw() -> None:
    error = RunWaitTimeoutError("gave up", timeout=5)
    assert error.run is None and error.timeout == 5 and str(error) == "gave up"
