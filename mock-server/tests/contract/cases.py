"""Every documented response, as a case the mock has to answer the way the contract says.

Each case names an operation and a status code from the OpenAPI file, builds a request that
should produce that status, and checks the answer against the contract. The coverage test fails if
the contract documents a response that has no case.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from doaia_mock.api import MockApi
from doaia_mock.clock import FakeClock
from doaia_mock.http import HttpResponse

from ..helpers import call, new_workflow, onboarding, scenario, start
from .oas import check_response

BIG_BODY = b"x" * (256 * 1024 + 1)


@dataclass
class World:
    """A mock with a workflow and a few runs in known states."""

    api: MockApi
    clock: FakeClock
    workflow: str
    archived: str
    done: str
    failed: str
    cancelled: str
    queued: str


def build_world() -> World:
    clock = FakeClock()
    api = MockApi(clock=clock, enable_test_controls=True)
    workflow = new_workflow(api)
    archived = new_workflow(api)
    call(api, "DELETE", f"/v1/workflows/{archived}")
    done = str(start(api, workflow).body["id"])
    failed = str(start(api, workflow, scenario("fail-step=tidy_welcome")).body["id"])
    cancelled = str(start(api, workflow).body["id"])
    call(api, "POST", f"/v1/runs/{cancelled}/cancel")
    clock.advance(5)
    queued = str(start(api, workflow).body["id"])
    return World(api, clock, workflow, archived, done, failed, cancelled, queued)


@dataclass
class Req:
    method: str
    path: str
    body: Any = None
    query: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    token: str | None = "local_test_key"


@dataclass
class Case:
    op: str
    status: int
    note: str
    build: Callable[[World], Req]
    prepare: Callable[[World], None] | None = None


def run_case(case: Case) -> HttpResponse:
    world = build_world()
    if case.prepare:
        case.prepare(world)
    req = case.build(world)
    response = call(world.api, req.method, req.path, req.body, req.query, req.token, req.headers)
    assert response.status == case.status, (
        f"{case.op}: {case.note}: expected {case.status}, got {response.status} {response.body}"
    )
    check_response(case.op, response)
    return response


RUN_INPUT = {"input": {"customer_name": "Alex"}}

HAPPY: dict[str, tuple[int, Callable[[World], Req]]] = {
    "listWorkflows": (200, lambda w: Req("GET", "/v1/workflows")),
    "createWorkflow": (201, lambda w: Req("POST", "/v1/workflows", onboarding())),
    "getWorkflow": (200, lambda w: Req("GET", f"/v1/workflows/{w.workflow}")),
    "updateWorkflow": (
        200,
        lambda w: Req("PATCH", f"/v1/workflows/{w.workflow}", {"name": "Renamed"}),
    ),
    "archiveWorkflow": (204, lambda w: Req("DELETE", f"/v1/workflows/{w.workflow}")),
    "createRun": (202, lambda w: Req("POST", f"/v1/workflows/{w.workflow}/runs", RUN_INPUT)),
    "listWorkflowRuns": (200, lambda w: Req("GET", f"/v1/workflows/{w.workflow}/runs")),
    "listRuns": (200, lambda w: Req("GET", "/v1/runs")),
    "getRun": (200, lambda w: Req("GET", f"/v1/runs/{w.done}")),
    "getRunResults": (200, lambda w: Req("GET", f"/v1/runs/{w.done}/results")),
    "cancelRun": (202, lambda w: Req("POST", f"/v1/runs/{w.queued}/cancel")),
    "retryRun": (202, lambda w: Req("POST", f"/v1/runs/{w.failed}/retry")),
}


def _arm(kind: str) -> Callable[[World], None]:
    return lambda w: w.api.arm_failures(kind, 1)


def _unauthenticated(build: Callable[[World], Req]) -> Callable[[World], Req]:
    def with_no_token(w: World) -> Req:
        req = build(w)
        req.token = None
        return req

    return with_no_token


def _cases() -> list[Case]:
    cases: list[Case] = []
    for op, (status, build) in HAPPY.items():
        cases.append(Case(op, status, "a normal request", build))
        cases.append(Case(op, 401, "no API key", _unauthenticated(build)))
        for code, kind in ((429, "rate-limit"), (500, "server-error"), (503, "unavailable")):
            cases.append(Case(op, code, f"{kind} scenario", build, _arm(kind)))

    def add(op: str, status: int, note: str, build: Callable[[World], Req]) -> None:
        cases.append(Case(op, status, note, build))

    wf = "/v1/workflows"
    # workflows
    add(
        "listWorkflows",
        200,
        "a page with more to come",
        lambda w: Req("GET", wf, query={"limit": "1"}),
    )
    add("listWorkflows", 400, "limit of zero", lambda w: Req("GET", wf, query={"limit": "0"}))
    add(
        "listWorkflows",
        400,
        "a cursor that isn't one",
        lambda w: Req("GET", wf, query={"cursor": "junk"}),
    )
    add(
        "createWorkflow",
        400,
        "name is not a string",
        lambda w: Req("POST", wf, {"name": 5, "steps": [], "outputs": {}}),
    )
    add("createWorkflow", 400, "body is not JSON", lambda w: Req("POST", wf, b"{nope"))
    add("createWorkflow", 413, "body over 256 KB", lambda w: Req("POST", wf, BIG_BODY))
    add(
        "createWorkflow",
        422,
        "a reference to a later step",
        lambda w: Req("POST", wf, _forward_reference()),
    )
    add(
        "createWorkflow",
        422,
        "an unsupported schema keyword",
        lambda w: Req("POST", wf, _bad_keyword()),
    )
    add("getWorkflow", 404, "unknown workflow", lambda w: Req("GET", f"{wf}/wf_missing"))
    add("getWorkflow", 200, "an archived workflow", lambda w: Req("GET", f"{wf}/{w.archived}"))
    add("updateWorkflow", 400, "empty body", lambda w: Req("PATCH", f"{wf}/{w.workflow}", {}))
    add(
        "updateWorkflow",
        403,
        "predefined workflow",
        lambda w: Req("PATCH", f"{wf}/wf_trim_text", {"name": "x"}),
    )
    add(
        "updateWorkflow",
        404,
        "unknown workflow",
        lambda w: Req("PATCH", f"{wf}/wf_missing", {"name": "x"}),
    )
    add(
        "updateWorkflow",
        409,
        "archived workflow",
        lambda w: Req("PATCH", f"{wf}/{w.archived}", {"name": "x"}),
    )
    add(
        "updateWorkflow",
        413,
        "body over 256 KB",
        lambda w: Req("PATCH", f"{wf}/{w.workflow}", BIG_BODY),
    )
    add(
        "updateWorkflow",
        422,
        "an output that points nowhere",
        lambda w: Req(
            "PATCH", f"{wf}/{w.workflow}", {"outputs": {"x": {"ref": "steps.gone.output.text"}}}
        ),
    )
    add(
        "updateWorkflow",
        422,
        "a name that is too long",
        lambda w: Req("PATCH", f"{wf}/{w.workflow}", {"name": "n" * 121}),
    )
    add(
        "archiveWorkflow", 403, "predefined workflow", lambda w: Req("DELETE", f"{wf}/wf_trim_text")
    )
    add("archiveWorkflow", 404, "unknown workflow", lambda w: Req("DELETE", f"{wf}/wf_missing"))
    add("archiveWorkflow", 204, "already archived", lambda w: Req("DELETE", f"{wf}/{w.archived}"))
    # runs
    runs = f"{wf}/{{w}}/runs"
    add(
        "createRun",
        200,
        "sync run that finishes",
        lambda w: Req("POST", runs.format(w=w.workflow), {"execution_mode": "sync", **RUN_INPUT}),
    )
    add(
        "createRun",
        200,
        "sync run that fails",
        lambda w: Req(
            "POST",
            runs.format(w=w.workflow),
            {"execution_mode": "sync", **RUN_INPUT},
            headers=scenario("fail-step=generate_welcome"),
        ),
    )
    add(
        "createRun",
        202,
        "sync wait that runs out",
        lambda w: Req(
            "POST",
            runs.format(w=w.workflow),
            {"execution_mode": "sync", "wait_timeout_seconds": 1, **RUN_INPUT},
        ),
    )
    add("createRun", 400, "no input", lambda w: Req("POST", runs.format(w=w.workflow), {}))
    add(
        "createRun",
        400,
        "wait on an async run",
        lambda w: Req("POST", runs.format(w=w.workflow), {"wait_timeout_seconds": 5, **RUN_INPUT}),
    )
    add(
        "createRun",
        404,
        "unknown workflow",
        lambda w: Req("POST", runs.format(w="wf_missing"), RUN_INPUT),
    )
    add(
        "createRun",
        409,
        "archived workflow",
        lambda w: Req("POST", runs.format(w=w.archived), RUN_INPUT),
    )
    add(
        "createRun",
        413,
        "body over 256 KB",
        lambda w: Req("POST", runs.format(w=w.workflow), BIG_BODY),
    )
    add(
        "createRun",
        422,
        "input that breaks the schema",
        lambda w: Req("POST", runs.format(w=w.workflow), {"input": {}}),
    )
    add(
        "listWorkflowRuns",
        400,
        "limit of zero",
        lambda w: Req("GET", runs.format(w=w.workflow), query={"limit": "0"}),
    )
    add(
        "listWorkflowRuns",
        404,
        "unknown workflow",
        lambda w: Req("GET", runs.format(w="wf_missing")),
    )
    add(
        "listRuns",
        400,
        "a status that doesn't exist",
        lambda w: Req("GET", "/v1/runs", query={"status": "sleeping"}),
    )
    add(
        "listRuns",
        200,
        "filtered by status",
        lambda w: Req("GET", "/v1/runs", query={"status": "failed"}),
    )
    add("getRun", 404, "unknown run", lambda w: Req("GET", "/v1/runs/run_missing"))
    add("getRun", 200, "a failed run", lambda w: Req("GET", f"/v1/runs/{w.failed}"))
    add("getRun", 200, "a cancelled run", lambda w: Req("GET", f"/v1/runs/{w.cancelled}"))
    add("getRun", 200, "a run that hasn't started", lambda w: Req("GET", f"/v1/runs/{w.queued}"))
    add("getRunResults", 404, "unknown run", lambda w: Req("GET", "/v1/runs/run_missing/results"))
    add(
        "getRunResults",
        409,
        "run still in progress",
        lambda w: Req("GET", f"/v1/runs/{w.queued}/results"),
    )
    add(
        "getRunResults",
        409,
        "run that failed",
        lambda w: Req("GET", f"/v1/runs/{w.failed}/results"),
    )
    add("cancelRun", 404, "unknown run", lambda w: Req("POST", "/v1/runs/run_missing/cancel"))
    add(
        "cancelRun",
        409,
        "run that already finished",
        lambda w: Req("POST", f"/v1/runs/{w.done}/cancel"),
    )
    add("retryRun", 404, "unknown run", lambda w: Req("POST", "/v1/runs/run_missing/retry"))
    add("retryRun", 409, "run that didn't fail", lambda w: Req("POST", f"/v1/runs/{w.done}/retry"))
    return cases


def _forward_reference() -> dict[str, Any]:
    body = onboarding()
    body["steps"][0]["input"]["prompt"] = {"ref": "steps.tidy_welcome.output.value"}
    return body


def _bad_keyword() -> dict[str, Any]:
    body = onboarding()
    body["input_schema"]["properties"]["customer_name"]["pattern"] = "^a"
    return body


CASES: list[Case] = _cases()
# Responses the contract documents that the mock can't produce, with the reason. Empty for now.
EXEMPT: dict[tuple[str, int], str] = {}
