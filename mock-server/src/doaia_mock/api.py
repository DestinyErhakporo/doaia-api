"""The mock API itself. It takes a plain request and returns a plain response, with no web
framework involved, so the whole thing can be tested directly. app.py puts a thin FastAPI layer
on top for real HTTP.

Requests for unknown paths or methods get a 404 in the usual error envelope. The contract defines
no other answer, so the mock doesn't invent one.
"""

from __future__ import annotations

import re
from typing import Any

from .clock import Clock, FakeClock, SystemClock, iso
from .errors import (
    ApiError,
    detail,
    envelope,
    forbidden,
    internal_error,
    invalid_request,
    invalid_state,
    not_found,
    rate_limited,
    request_too_large,
    service_unavailable,
    unauthenticated,
    validation_error,
)
from .http import HttpRequest, HttpResponse, JsonObject
from .ids import Sequence
from .pagination import DEFAULT_LIMIT, MAX_LIMIT, paginate
from .store import WorkflowRecord, WorkflowStore
from .validation import (
    MAX_BODY_BYTES,
    check_create_shape,
    check_update_shape,
    parse_body,
    validate_definition,
)

DEFAULT_TOKEN = "local_test_key"
EMPTY_INPUT_SCHEMA: JsonObject = {"type": "object", "properties": {}}
FAILURE_KINDS = ("rate-limit", "server-error", "unavailable")

_WORKFLOW_PATH = re.compile(r"/v1/workflows/([^/]+)")
_WORKFLOW_ID = re.compile(r"wf_[A-Za-z0-9_]+")


class MockApi:
    def __init__(
        self,
        *,
        clock: Clock | None = None,
        token: str = DEFAULT_TOKEN,
        enable_test_controls: bool = False,
    ) -> None:
        self._clock: Clock = clock or SystemClock()
        self._token = token
        self._controls = enable_test_controls
        self.reset()

    def reset(self) -> None:
        """Forget everything and start again with the seed data."""
        self._ids = Sequence()
        self._request_ids = Sequence()
        self._store = WorkflowStore(self._clock, self._ids)
        self._pending_failures: dict[str, int] = {}

    def arm_failures(self, kind: str, count: int) -> None:
        """Make the next `count` requests fail in the given way. For tests only."""
        self._pending_failures[kind] = count

    # ---- entry point

    def handle(self, request: HttpRequest) -> HttpResponse:
        request_id = self._request_ids.next("req", 8)
        try:
            return self._dispatch(request)
        except ApiError as error:
            return HttpResponse(error.status, envelope(error, request_id), dict(error.headers))
        except Exception:
            return HttpResponse(500, envelope(internal_error(), request_id))

    def _dispatch(self, request: HttpRequest) -> HttpResponse:
        path = request.path.rstrip("/") or "/"
        method = request.method.upper()
        if self._controls and path.startswith("/__mock/"):
            return self._control(method, path, request)
        self._apply_pending_failures()
        self._authenticate(request)
        if path == "/v1/workflows":
            if method == "GET":
                return self._list_workflows(request)
            if method == "POST":
                return self._create_workflow(request)
        match = _WORKFLOW_PATH.fullmatch(path)
        if match:
            workflow_id = match.group(1)
            if method == "GET":
                return HttpResponse(200, self._find(workflow_id).full())
            if method == "PATCH":
                return self._update_workflow(request, workflow_id)
            if method == "DELETE":
                return self._archive_workflow(workflow_id)
        raise not_found()

    # ---- cross-cutting checks

    def _authenticate(self, request: HttpRequest) -> None:
        scheme, _, token = (request.header("authorization") or "").partition(" ")
        if scheme.lower() != "bearer" or token.strip() != self._token:
            raise unauthenticated()

    def _apply_pending_failures(self) -> None:
        for kind in FAILURE_KINDS:
            if self._pending_failures.get(kind, 0) > 0:
                self._pending_failures[kind] -= 1
                if kind == "rate-limit":
                    reset_at = int(self._clock.now().timestamp()) + 1
                    raise rate_limited(
                        {
                            "Retry-After": "1",
                            "X-RateLimit-Limit": "60",
                            "X-RateLimit-Remaining": "0",
                            "X-RateLimit-Reset": str(reset_at),
                        }
                    )
                if kind == "server-error":
                    raise internal_error()
                raise service_unavailable()

    def _read_body(self, request: HttpRequest) -> JsonObject:
        if len(request.body) > MAX_BODY_BYTES:
            raise request_too_large(MAX_BODY_BYTES)
        return parse_body(request.body)

    def _find(self, workflow_id: str) -> WorkflowRecord:
        record = self._store.get(workflow_id) if _WORKFLOW_ID.fullmatch(workflow_id) else None
        if record is None:
            raise not_found("The workflow was not found.")
        return record

    # ---- workflows

    def _list_workflows(self, request: HttpRequest) -> HttpResponse:
        query = request.query
        limit = DEFAULT_LIMIT
        if "limit" in query:
            try:
                limit = int(query["limit"])
            except ValueError:
                limit = 0
            if not 1 <= limit <= MAX_LIMIT:
                raise invalid_request(
                    f"The limit parameter must be between 1 and {MAX_LIMIT}.",
                    [detail("limit", f"Must be a whole number from 1 to {MAX_LIMIT}.")],
                )
        cursor = query.get("cursor")
        if cursor is not None and not 1 <= len(cursor) <= 512:
            raise invalid_request(
                "The cursor is not valid.", [detail("cursor", "Must be 1 to 512 characters.")]
            )
        kind = query.get("type")
        if kind is not None and kind not in ("predefined", "custom"):
            raise invalid_request(
                "The type parameter is not valid.",
                [detail("type", "Must be predefined or custom.")],
            )
        status = query.get("status", "active")
        if status not in ("active", "archived", "all"):
            raise invalid_request(
                "The status parameter is not valid.",
                [detail("status", "Must be active, archived or all.")],
            )
        records = self._store.find_all(kind, status)
        page, next_cursor, has_more = paginate(records, limit, cursor, f"{kind or ''}|{status}")
        body = {
            "data": [record.summary() for record in page],
            "pagination": {"limit": limit, "next_cursor": next_cursor, "has_more": has_more},
        }
        return HttpResponse(200, body)

    def _create_workflow(self, request: HttpRequest) -> HttpResponse:
        body = self._read_body(request)
        check_create_shape(body)
        definition: JsonObject = {
            "name": body["name"],
            "description": body.get("description", ""),
            "input_schema": body.get("input_schema", dict(EMPTY_INPUT_SCHEMA)),
            "steps": body["steps"],
            "outputs": body["outputs"],
        }
        problems = validate_definition(**definition)
        if problems:
            raise validation_error(problems, "The workflow definition is invalid.")
        return HttpResponse(201, self._store.create(definition).full())

    def _update_workflow(self, request: HttpRequest, workflow_id: str) -> HttpResponse:
        record = self._find(workflow_id)
        if record.type == "predefined":
            raise forbidden("Predefined workflows are read-only.")
        body = self._read_body(request)
        check_update_shape(body)
        if record.status == "archived":
            raise invalid_state("Archived workflows cannot be updated.")
        definition = {**record.definition(), **body}
        problems = validate_definition(**definition)
        if problems:
            raise validation_error(problems, "The workflow definition is invalid.")
        self._store.update(record, definition)
        return HttpResponse(200, record.full())

    def _archive_workflow(self, workflow_id: str) -> HttpResponse:
        record = self._find(workflow_id)
        if record.type == "predefined":
            raise forbidden("Predefined workflows cannot be archived.")
        if record.status == "active":
            self._store.archive(record)
        return HttpResponse(204)

    # ---- test controls (only when switched on)

    def _control(self, method: str, path: str, request: HttpRequest) -> HttpResponse:
        if method != "POST":
            raise not_found()
        if path == "/__mock/reset":
            self.reset()
            return HttpResponse(200, {"status": "reset"})
        if path == "/__mock/clock/advance":
            seconds = self._number(self._read_body(request), "seconds")
            if not isinstance(self._clock, FakeClock):
                raise invalid_request("The clock can't be moved. Start the mock with --fake-clock.")
            self._clock.advance(seconds)
            return HttpResponse(200, {"now": iso(self._clock.now())})
        if path == "/__mock/scenario":
            body = self._read_body(request)
            kind, count = body.get("kind"), self._number(body, "count")
            if kind not in FAILURE_KINDS:
                allowed = ", ".join(FAILURE_KINDS)
                raise invalid_request(
                    "The scenario is not known.", [detail("kind", f"Use one of: {allowed}.")]
                )
            self.arm_failures(str(kind), int(count))
            return HttpResponse(200, {"kind": kind, "count": int(count)})
        raise not_found()

    @staticmethod
    def _number(body: dict[str, Any], key: str) -> float:
        value = body.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise invalid_request(
                "The request is not valid.", [detail(key, "Must be a number of 0 or more.")]
            )
        return float(value)
