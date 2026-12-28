import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from doaia import (
    APIError,
    DoaiaClient,
    DoaiaConnectionError,
    DoaiaTimeoutError,
    InvalidStateError,
    NotFoundError,
    RateLimitError,
    Run,
    RunNotCompletedError,
    RunResult,
    RunWithResult,
    ServerError,
    TransportError,
    Workflow,
    WorkflowList,
    ai_generate,
    data_transform,
    ref,
)
from doaia.models import RunList

from .spec import error_example, example

BASE = "http://mock.test"


class Server:
    """A fake server. It hands out canned answers in order and remembers every request."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]

    def sent(self) -> Any:
        return json.loads(self.last.content)


def reply(status: int, body: Any = None, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers)


def client_for(server: Server, **options: Any) -> DoaiaClient:
    return DoaiaClient("test-key", base_url=BASE, transport=httpx.MockTransport(server), **options)


# ---- every request


def test_requests_carry_the_key_and_an_honest_user_agent() -> None:
    server = Server(reply(200, example("WorkflowListExample")))
    client_for(server).workflows.list()
    headers = server.last.headers
    assert headers["authorization"] == "Bearer test-key"
    assert headers["user-agent"] == "doaia-python/0.1.0 (prototype)"
    assert headers["accept"] == "application/json"


def test_a_missing_key_is_refused_up_front(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOAIA_API_KEY", raising=False)
    with pytest.raises(ValueError, match="DOAIA_API_KEY"):
        DoaiaClient(base_url=BASE)


def test_the_key_and_address_can_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOAIA_API_KEY", "from-env")
    monkeypatch.setenv("DOAIA_BASE_URL", "http://env.test/")
    server = Server(reply(200, example("WorkflowListExample")))
    DoaiaClient(transport=httpx.MockTransport(server)).workflows.list()
    assert server.last.headers["authorization"] == "Bearer from-env"
    assert server.last.url.host == "env.test" and server.last.url.path == "/v1/workflows"


def test_the_default_address_is_the_placeholder_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOAIA_BASE_URL", raising=False)
    server = Server(reply(200, example("WorkflowListExample")))
    DoaiaClient("k", transport=httpx.MockTransport(server)).workflows.list()
    assert server.last.url.host == "api.example.com"


def test_ids_cannot_break_out_of_their_place_in_the_path() -> None:
    server = Server(reply(200, example("WorkflowExample")))
    client_for(server).workflows.get("wf/../x")
    assert server.last.url.raw_path == b"/v1/workflows/wf%2F..%2Fx"


def test_the_client_works_as_a_context_manager() -> None:
    with DoaiaClient("k", base_url=BASE) as client:
        assert isinstance(client, DoaiaClient)


# ---- workflows


def test_list_workflows_sends_the_filters_and_returns_models() -> None:
    server = Server(reply(200, example("WorkflowListExample")))
    page = client_for(server).workflows.list(limit=5, cursor="abc", type="custom", status="all")
    assert server.last.method == "GET" and server.last.url.path == "/v1/workflows"
    assert dict(server.last.url.params) == {
        "limit": "5",
        "cursor": "abc",
        "type": "custom",
        "status": "all",
    }
    assert isinstance(page, WorkflowList) and len(page.data) == 2 and not page.pagination.has_more


def test_list_workflows_sends_nothing_it_was_not_asked_to() -> None:
    server = Server(reply(200, example("WorkflowListExample")))
    client_for(server).workflows.list()
    assert dict(server.last.url.params) == {}


def test_create_workflow_sends_exactly_the_contract_example() -> None:
    sample = example("WorkflowCreateExample")
    server = Server(reply(201, example("WorkflowExample")))
    workflow = client_for(server).workflows.create(
        name=sample["name"],
        description=sample["description"],
        input_schema=sample["input_schema"],
        steps=[
            ai_generate(
                "generate_welcome",
                prompt=ref("input.customer_name"),
                instruction="Write a two-sentence welcome message for the customer named in the prompt.",
            ),
            data_transform(
                "tidy_welcome", value=ref("steps.generate_welcome.output.text"), operation="trim"
            ),
        ],
        outputs={"welcome_message": ref("steps.tidy_welcome.output.value")},
    )
    assert server.last.method == "POST" and server.last.url.path == "/v1/workflows"
    assert server.sent() == sample
    assert isinstance(workflow, Workflow) and workflow.version == 1


def test_a_bad_workflow_is_refused_before_anything_is_sent() -> None:
    server = Server()
    client = client_for(server)
    with pytest.raises(ValidationError):
        client.workflows.create(
            name="x",
            steps=[{"id": "a", "type": "http.request", "input": {}}],
            outputs={"o": ref("input.a")},
        )
    with pytest.raises(ValidationError):
        client.workflows.update("wf_1")
    assert server.requests == []


def test_get_update_and_archive() -> None:
    server = Server(
        reply(200, example("WorkflowExample")),
        reply(200, example("WorkflowExample")),
        httpx.Response(204),
    )
    client = client_for(server)
    assert isinstance(client.workflows.get("wf_customer_onboarding"), Workflow)
    assert (
        server.last.method == "GET"
        and server.last.url.path == "/v1/workflows/wf_customer_onboarding"
    )
    client.workflows.update("wf_customer_onboarding", name="Renamed")
    assert server.last.method == "PATCH" and server.sent() == {"name": "Renamed"}
    assert client.workflows.archive("wf_customer_onboarding") is None
    assert server.last.method == "DELETE" and server.last.content == b""


def test_runs_of_one_workflow() -> None:
    server = Server(reply(200, example("RunListExample")))
    page = client_for(server).workflows.runs(
        "wf_customer_onboarding",
        limit=2,
        status="failed",
        created_after=datetime(2026, 12, 1, tzinfo=UTC),
    )
    assert server.last.url.path == "/v1/workflows/wf_customer_onboarding/runs"
    assert dict(server.last.url.params) == {
        "limit": "2",
        "status": "failed",
        "created_after": "2026-12-01T00:00:00+00:00",
    }
    assert isinstance(page, RunList) and len(page.data) == 2


# ---- runs


def test_an_async_run_returns_a_plain_run() -> None:
    server = Server(reply(202, example("RunQueuedExample")))
    run = client_for(server).runs.create("wf_customer_onboarding", input={"customer_name": "Alex"})
    assert (
        server.last.method == "POST"
        and server.last.url.path == "/v1/workflows/wf_customer_onboarding/runs"
    )
    assert server.sent() == {"input": {"customer_name": "Alex"}}
    assert "idempotency-key" not in server.last.headers
    assert type(run) is Run and run.status == "queued"


def test_a_sync_run_that_finishes_returns_the_result() -> None:
    server = Server(reply(200, example("RunSyncSucceededExample")))
    run = client_for(server).runs.create(
        "wf_customer_onboarding",
        input={"customer_name": "Alex"},
        mode="sync",
        wait_timeout_seconds=20,
    )
    assert server.sent() == {
        "input": {"customer_name": "Alex"},
        "execution_mode": "sync",
        "wait_timeout_seconds": 20,
    }
    assert isinstance(run, RunWithResult) and run.result is not None and run.is_finished


def test_a_sync_run_whose_wait_ran_out_returns_a_plain_run() -> None:
    server = Server(reply(202, example("RunQueuedExample")))
    run = client_for(server).runs.create("wf_1", input={}, mode="sync")
    assert type(run) is Run


def test_the_idempotency_key_is_sent_as_a_header() -> None:
    server = Server(reply(202, example("RunQueuedExample")))
    client_for(server).runs.create("wf_1", input={}, idempotency_key="onboarding-001")
    assert server.last.headers["idempotency-key"] == "onboarding-001"


def test_a_run_request_the_contract_would_refuse_is_never_sent() -> None:
    server = Server()
    client = client_for(server)
    with pytest.raises(ValidationError, match="sync"):
        client.runs.create("wf_1", input={}, wait_timeout_seconds=5)
    with pytest.raises(ValidationError):
        client.runs.create("wf_1", input={}, mode="sync", wait_timeout_seconds=31)
    assert server.requests == []


def test_get_list_results_cancel_and_retry() -> None:
    server = Server(
        reply(200, example("RunFailedExample")),
        reply(200, example("RunListExample")),
        reply(200, example("RunResultExample")),
        reply(202, example("RunCancelRequestedExample")),
        reply(202, example("RunRetryExample")),
    )
    runs = client_for(server).runs
    assert runs.get("run_01JXYZ150").failure is not None
    assert server.last.method == "GET" and server.last.url.path == "/v1/runs/run_01JXYZ150"

    page = runs.list(
        limit=10, status="queued", workflow_id="wf_1", created_before="2026-12-02T00:00:00Z"
    )
    assert server.last.url.path == "/v1/runs"
    assert dict(server.last.url.params) == {
        "limit": "10",
        "status": "queued",
        "workflow_id": "wf_1",
        "created_before": "2026-12-02T00:00:00Z",
    }
    assert len(page.data) == 2

    result = runs.results("run_01JXYZ140")
    assert (
        isinstance(result, RunResult) and server.last.url.path == "/v1/runs/run_01JXYZ140/results"
    )

    cancelled = runs.cancel("run_01JXYZ123")
    assert server.last.method == "POST" and server.last.url.path == "/v1/runs/run_01JXYZ123/cancel"
    assert server.last.content == b"" and cancelled.cancel_requested_at is not None

    retried = runs.retry("run_01JXYZ150")
    assert server.last.method == "POST" and server.last.url.path == "/v1/runs/run_01JXYZ150/retry"
    assert retried.attempt == 2 and retried.original_run_id == "run_01JXYZ150"


# ---- errors


def test_an_error_response_becomes_the_matching_exception() -> None:
    server = Server(reply(404, error_example("NotFound")))
    with pytest.raises(NotFoundError) as caught:
        client_for(server).runs.get("run_missing")
    assert caught.value.status == 404 and caught.value.request_id == "req_01JXYZ127"


def test_the_error_code_picks_the_conflict_type() -> None:
    not_done = {
        "error": {
            "code": "RUN_NOT_COMPLETED",
            "message": "Results are not available yet.",
            "request_id": "r",
            "details": [],
        }
    }
    server = Server(reply(409, not_done), reply(409, error_example("Conflict")))
    client = client_for(server)
    with pytest.raises(RunNotCompletedError):
        client.runs.results("run_1")
    with pytest.raises(InvalidStateError):
        client.runs.cancel("run_1")


def test_a_rate_limit_keeps_the_retry_after_hint() -> None:
    server = Server(reply(429, error_example("TooManyRequests"), {"Retry-After": "1"}))
    with pytest.raises(RateLimitError) as caught:
        client_for(server).workflows.list()
    assert caught.value.retry_after == 1.0


def test_server_errors_and_unexpected_statuses() -> None:
    server = Server(
        reply(503, error_example("ServiceUnavailable")), httpx.Response(418, content=b"teapot")
    )
    client = client_for(server)
    with pytest.raises(ServerError):
        client.workflows.list()
    with pytest.raises(APIError) as caught:
        client.workflows.list()
    assert type(caught.value) is APIError and caught.value.status == 418


# ---- trouble before an answer arrives


def test_network_failures_are_transport_errors_not_api_errors() -> None:
    server = Server(
        httpx.ConnectError("refused"),
        httpx.ReadTimeout("too slow"),
        httpx.RemoteProtocolError("hung up"),
    )
    client = client_for(server)
    with pytest.raises(DoaiaConnectionError):
        client.workflows.list()
    with pytest.raises(DoaiaTimeoutError):
        client.workflows.list()
    with pytest.raises(DoaiaConnectionError) as caught:
        client.workflows.list()
    assert isinstance(caught.value, TransportError) and not isinstance(caught.value, APIError)


def test_a_success_that_is_not_json_is_a_transport_error() -> None:
    server = Server(httpx.Response(200, content=b"<html>hello</html>"))
    with pytest.raises(TransportError, match="not valid JSON"):
        client_for(server).workflows.list()


def test_an_answer_that_breaks_the_contract_is_reported_not_swallowed() -> None:
    broken = dict(example("RunQueuedExample"))
    del broken["workflow_version"]
    server = Server(reply(202, broken))
    with pytest.raises(ValidationError, match="workflow_version"):
        client_for(server).runs.get("run_1")
