"""The mock API itself. It takes a plain request and returns a plain response, with no web
framework involved, so the whole thing can be tested directly. app.py puts a thin FastAPI layer
on top for real HTTP.

Requests for unknown paths or methods get a 404 in the usual error envelope. The contract defines
no other answer, so the mock doesn't invent one.

A synchronous run never really waits. The mock works out whether the run would finish inside the
wait, answers accordingly, and treats that run as having moved forward by that much time. The shared
clock is not touched.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import UTC, datetime
from typing import Any

from .clock import Clock, FakeClock, SystemClock, iso
from .engine import plan_execution, timeline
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
from .runs import IdempotencyStore, RunRecord, RunStore
from .scenarios import HEADER, Scenario, parse_scenario
from .schema import validate_instance
from .store import WorkflowRecord, WorkflowStore
from .validation import (
    DEFAULT_WAIT_SECONDS,
    MAX_BODY_BYTES,
    check_create_shape,
    check_run_shape,
    check_update_shape,
    parse_body,
    validate_definition,
)

DEFAULT_TOKEN = "local_test_key"
EMPTY_INPUT_SCHEMA: JsonObject = {"type": "object", "properties": {}}
FAILURE_KINDS = ("rate-limit", "server-error", "unavailable")
IN_PROGRESS = "idempotency-in-progress"
RUN_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
TERMINAL = ("succeeded", "failed", "cancelled")

_WORKFLOW_PATH = re.compile(r"/v1/workflows/([^/]+)")
_WORKFLOW_RUNS = re.compile(r"/v1/workflows/([^/]+)/runs")
_RUN_PATH = re.compile(r"/v1/runs/([^/]+)")
_RUN_ACTION = re.compile(r"/v1/runs/([^/]+)/(results|cancel|retry)")
_WORKFLOW_ID = re.compile(r"wf_[A-Za-z0-9_]+")
_RUN_ID = re.compile(r"run_[A-Za-z0-9_]+")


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
        self._runs = RunStore(self._clock, self._ids)
        self._keys = IdempotencyStore(self._clock)
        self._pending_failures: dict[str, int] = {}
        self._in_progress_armed = 0

    def arm_failures(self, kind: str, count: int) -> None:
        """Make the next `count` requests fail in the given way. For tests only."""
        if kind == IN_PROGRESS:
            self._in_progress_armed = count
        else:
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
        if path == "/v1/runs" and method == "GET":
            return self._list_runs(request, None)
        match = _WORKFLOW_RUNS.fullmatch(path)
        if match:
            if method == "POST":
                return self._create_run(request, match.group(1))
            if method == "GET":
                return self._list_runs(request, match.group(1))
        match = _WORKFLOW_PATH.fullmatch(path)
        if match:
            workflow_id = match.group(1)
            if method == "GET":
                return HttpResponse(200, self._find(workflow_id).full())
            if method == "PATCH":
                return self._update_workflow(request, workflow_id)
            if method == "DELETE":
                return self._archive_workflow(workflow_id)
        match = _RUN_ACTION.fullmatch(path)
        if match:
            run_id, action = match.group(1), match.group(2)
            if action == "results" and method == "GET":
                return self._results(run_id)
            if action == "cancel" and method == "POST":
                return self._cancel(run_id)
            if action == "retry" and method == "POST":
                return self._retry(request, run_id)
        match = _RUN_PATH.fullmatch(path)
        if match and method == "GET":
            return HttpResponse(200, self._find_run(match.group(1)).to_json(self._clock.now()))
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

    def _find_run(self, run_id: str) -> RunRecord:
        run = self._runs.get(run_id) if _RUN_ID.fullmatch(run_id) else None
        if run is None or run.expired(self._clock.now()):
            raise not_found("The run was not found.")
        return run

    def _paging(self, query: dict[str, str]) -> tuple[int, str | None]:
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
        return limit, cursor

    def _scenario(self, request: HttpRequest, step_ids: list[str]) -> Scenario:
        if not self._controls:
            return Scenario()
        return parse_scenario(request.header(HEADER), step_ids)

    # ---- workflows

    def _list_workflows(self, request: HttpRequest) -> HttpResponse:
        query = request.query
        limit, cursor = self._paging(query)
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

    # ---- runs

    def _create_run(self, request: HttpRequest, workflow_id: str) -> HttpResponse:
        workflow = self._find(workflow_id)
        body = self._read_body(request)
        mode, wait, run_input = check_run_shape(body)
        key = request.header("idempotency-key")
        fingerprint = ""
        if key is not None:
            if not 1 <= len(key) <= 255:
                raise invalid_request(
                    "The Idempotency-Key header must be 1 to 255 characters.",
                    [detail("Idempotency-Key", "Must be 1 to 255 characters.")],
                )
            fingerprint = json.dumps(
                {"method": request.method.upper(), "path": request.path, "body": body},
                sort_keys=True,
            )
            seen = self._keys.lookup(key)
            if seen is not None:
                if seen.fingerprint != fingerprint:
                    raise ApiError(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "This Idempotency-Key was already used with a different request.",
                    )
                return HttpResponse(
                    seen.status, copy.deepcopy(seen.body), {"Idempotent-Replayed": "true"}
                )
            if self._in_progress_armed > 0:
                self._in_progress_armed -= 1
                raise ApiError(
                    409,
                    "IDEMPOTENCY_CONFLICT",
                    "The first request with this Idempotency-Key is still being processed.",
                )
        if workflow.status == "archived":
            raise invalid_state("Archived workflows cannot start new runs.")
        version = workflow.latest
        problems = validate_instance(run_input, version.input_schema, "input")
        if problems:
            raise validation_error(problems, "The run input is invalid.")
        scenario = self._scenario(request, [step["id"] for step in version.steps])
        plan = plan_execution(version.steps, version.outputs, run_input, scenario)
        end_offset, outcome = timeline(plan, len(version.steps), scenario)
        limit = wait or DEFAULT_WAIT_SECONDS
        finishes_in_time = mode == "sync" and end_offset <= limit
        wait_seconds = 0.0
        if mode == "sync":
            wait_seconds = end_offset if finishes_in_time else float(limit)
        run = self._runs.create(
            workflow_id=workflow.id,
            workflow_version=version.version,
            execution_mode=mode,
            attempt=1,
            original_run_id=None,
            run_input=copy.deepcopy(run_input),
            plan=plan,
            end_offset=end_offset,
            outcome=outcome,
            wait_seconds=wait_seconds,
        )
        result = run.to_json(self._clock.now())
        status = 202
        if finishes_in_time:
            result["result"] = copy.deepcopy(plan.result) if outcome == "succeeded" else None
            status = 200
        if key is not None:
            self._keys.remember(key, fingerprint, status, copy.deepcopy(result))
        return HttpResponse(status, result)

    def _list_runs(self, request: HttpRequest, workflow_id: str | None) -> HttpResponse:
        if workflow_id is not None:
            self._find(workflow_id)
        query = request.query
        limit, cursor = self._paging(query)
        status = query.get("status")
        if status is not None and status not in RUN_STATUSES:
            raise invalid_request(
                "The status parameter is not valid.",
                [detail("status", f"Must be one of: {', '.join(RUN_STATUSES)}.")],
            )
        scope = workflow_id if workflow_id is not None else query.get("workflow_id")
        if workflow_id is None and scope is not None and not _WORKFLOW_ID.fullmatch(scope):
            raise invalid_request(
                "The workflow_id parameter is not valid.",
                [detail("workflow_id", "Not a workflow ID.")],
            )
        after = self._time(query, "created_after")
        before = self._time(query, "created_before")
        now = self._clock.now()
        found = []
        for run in self._runs.visible():
            if scope is not None and run.workflow_id != scope:
                continue
            if status is not None and run.evaluate(now).status != status:
                continue
            if after is not None and run.created_at < after:
                continue
            if before is not None and run.created_at >= before:
                continue
            found.append(run)
        fingerprint = "|".join(
            [
                "runs",
                scope or "",
                status or "",
                query.get("created_after", ""),
                query.get("created_before", ""),
            ]
        )
        page, next_cursor, has_more = paginate(found, limit, cursor, fingerprint)
        body = {
            "data": [run.to_json(now) for run in page],
            "pagination": {"limit": limit, "next_cursor": next_cursor, "has_more": has_more},
        }
        return HttpResponse(200, body)

    @staticmethod
    def _time(query: dict[str, str], name: str) -> datetime | None:
        raw = query.get(name)
        if raw is None:
            return None
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            raise invalid_request(
                f"The {name} parameter is not valid.",
                [detail(name, "Must be an ISO 8601 date and time.")],
            ) from None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

    def _results(self, run_id: str) -> HttpResponse:
        run = self._find_run(run_id)
        found = run.evaluate(self._clock.now())
        if found.status == "succeeded":
            body = {
                "run_id": run.id,
                "status": "succeeded",
                "result": copy.deepcopy(run.plan.result),
                "step_outputs": copy.deepcopy(run.plan.step_outputs),
                "completed_at": iso(found.completed_at) if found.completed_at else None,
            }
            return HttpResponse(200, body)
        if found.status in ("queued", "running"):
            raise ApiError(409, "RUN_NOT_COMPLETED", "Results are not available yet.")
        raise invalid_state("This run ended without results. Retrieve the run for failure details.")

    def _cancel(self, run_id: str) -> HttpResponse:
        run = self._find_run(run_id)
        now = self._clock.now()
        if run.evaluate(now).status in TERMINAL:
            raise invalid_state("Only queued or running runs can be cancelled.")
        if run.cancel_requested_at is None:
            run.cancel_requested_at = run.view_time(now)
        return HttpResponse(202, run.to_json(now))

    def _retry(self, request: HttpRequest, run_id: str) -> HttpResponse:
        run = self._find_run(run_id)
        now = self._clock.now()
        if run.evaluate(now).status != "failed":
            raise invalid_state("Only failed runs can be retried.")
        if run.retried:
            raise invalid_state(
                "This run was already retried. Retry the newest failed run in the chain."
            )
        workflow = self._find(run.workflow_id)
        if workflow.status == "archived":
            raise invalid_state("Archived workflows cannot start new runs.")
        version = workflow.at_version(run.workflow_version)
        if version is None:
            raise internal_error()
        scenario = self._scenario(request, [step["id"] for step in version.steps])
        plan = plan_execution(version.steps, version.outputs, run.run_input, scenario)
        end_offset, outcome = timeline(plan, len(version.steps), scenario)
        again = self._runs.create(
            workflow_id=run.workflow_id,
            workflow_version=run.workflow_version,
            execution_mode="async",
            attempt=run.attempt + 1,
            original_run_id=run.original_run_id or run.id,
            run_input=copy.deepcopy(run.run_input),
            plan=plan,
            end_offset=end_offset,
            outcome=outcome,
            wait_seconds=0.0,
        )
        run.retried = True
        return HttpResponse(202, again.to_json(now))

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
            kinds = (*FAILURE_KINDS, IN_PROGRESS)
            if kind not in kinds:
                raise invalid_request(
                    "The scenario is not known.",
                    [detail("kind", f"Use one of: {', '.join(kinds)}.")],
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
