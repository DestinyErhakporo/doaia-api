import uuid
from typing import Any

import httpx
import pytest

from doaia import (
    APIError,
    DoaiaClient,
    DoaiaConnectionError,
    DoaiaTimeoutError,
    InvalidRequestError,
    RateLimitError,
    ServerError,
    WorkflowList,
    ai_generate,
    ref,
)

from .fakes import FakeTime, Server, reply, timed_client
from .spec import error_example, example


def failure(status: int) -> httpx.Response:
    return reply(status, {"error": {"code": "X", "message": "m", "request_id": "r", "details": []}})


# ---- reads and run creation: retried on 429, 500, 503 and network failures


def test_a_read_is_retried_after_a_503_and_waits_before_trying_again() -> None:
    clock = FakeTime()
    server = Server(
        reply(503, error_example("ServiceUnavailable")), reply(200, example("WorkflowListExample"))
    )
    page = timed_client(server, clock).workflows.list()
    assert isinstance(page, WorkflowList) and len(server.requests) == 2
    assert len(clock.sleeps) == 1 and 0.25 <= clock.sleeps[0] <= 0.5


def test_it_gives_up_after_max_retries_and_raises_the_last_error() -> None:
    clock = FakeTime()
    server = Server(failure(503), failure(503), failure(503))
    with pytest.raises(ServerError):
        timed_client(server, clock).workflows.list()
    assert len(server.requests) == 3 and len(clock.sleeps) == 2
    assert 0.25 <= clock.sleeps[0] <= 0.5 and 0.5 <= clock.sleeps[1] <= 1.0


def test_zero_retries_means_one_try() -> None:
    server = Server(failure(503))
    with pytest.raises(ServerError):
        timed_client(server, FakeTime(), max_retries=0).workflows.list()
    assert len(server.requests) == 1


def test_a_negative_retry_count_is_refused() -> None:
    with pytest.raises(ValueError, match="max_retries"):
        DoaiaClient("k", max_retries=-1)


def test_the_wait_between_tries_has_a_ceiling() -> None:
    clock = FakeTime()
    server = Server(*[failure(500) for _ in range(11)])
    with pytest.raises(ServerError):
        timed_client(server, clock, max_retries=10, max_retry_seconds=10_000).workflows.list()
    assert len(clock.sleeps) == 10 and max(clock.sleeps) <= 8.0


def test_the_servers_retry_after_hint_is_honored_exactly() -> None:
    clock = FakeTime()
    server = Server(
        reply(429, error_example("TooManyRequests"), {"Retry-After": "2"}),
        reply(200, example("WorkflowListExample")),
    )
    timed_client(server, clock).workflows.list()
    assert clock.sleeps == [2.0]


def test_a_wait_that_would_break_the_time_budget_is_not_attempted() -> None:
    clock = FakeTime()
    server = Server(reply(429, error_example("TooManyRequests"), {"Retry-After": "40"}))
    with pytest.raises(RateLimitError) as caught:
        timed_client(server, clock, max_retry_seconds=30).workflows.list()
    assert caught.value.retry_after == 40.0 and clock.sleeps == [] and len(server.requests) == 1


def test_the_time_budget_counts_the_waiting_already_done() -> None:
    clock = FakeTime()
    hint = {"Retry-After": "20"}
    server = Server(
        reply(429, error_example("TooManyRequests"), hint),
        reply(429, error_example("TooManyRequests"), hint),
    )
    with pytest.raises(RateLimitError):
        timed_client(server, clock, max_retry_seconds=30).workflows.list()
    assert clock.sleeps == [20.0] and len(server.requests) == 2


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 413, 422])
def test_client_errors_are_never_retried(status: int) -> None:
    server = Server(failure(status))
    with pytest.raises(APIError):
        timed_client(server, FakeTime()).workflows.list()
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("refused"),
        httpx.ReadTimeout("slow"),
        httpx.RemoteProtocolError("hung up"),
    ],
)
def test_a_read_is_retried_after_a_network_failure(error: Exception) -> None:
    clock = FakeTime()
    server = Server(error, reply(200, example("WorkflowListExample")))
    timed_client(server, clock).workflows.list()
    assert len(server.requests) == 2 and len(clock.sleeps) == 1


def test_network_failures_that_never_clear_end_as_transport_errors() -> None:
    server = Server(httpx.ConnectError("a"), httpx.ReadTimeout("b"), httpx.ConnectError("c"))
    with pytest.raises(DoaiaConnectionError):
        timed_client(server, FakeTime()).workflows.list()
    server = Server(httpx.ReadTimeout("a"), httpx.ReadTimeout("b"), httpx.ReadTimeout("c"))
    with pytest.raises(DoaiaTimeoutError):
        timed_client(server, FakeTime()).workflows.list()


READS = {
    "get workflow": (lambda c: c.workflows.get("wf_1"), 200, "WorkflowExample"),
    "get run": (lambda c: c.runs.get("run_1"), 200, "RunQueuedExample"),
    "list runs": (lambda c: c.runs.list(), 200, "RunListExample"),
    "results": (lambda c: c.runs.results("run_1"), 200, "RunResultExample"),
    "runs of a workflow": (lambda c: c.workflows.runs("wf_1"), 200, "RunListExample"),
}


@pytest.mark.parametrize("name", sorted(READS))
def test_every_read_is_retried(name: str) -> None:
    call, status, body = READS[name]
    server = Server(httpx.ConnectError("refused"), reply(status, example(body)))
    call(timed_client(server, FakeTime()))
    assert len(server.requests) == 2


def test_archiving_is_retried_because_doing_it_twice_is_harmless() -> None:
    server = Server(httpx.ConnectError("refused"), httpx.Response(204))
    timed_client(server, FakeTime()).workflows.archive("wf_1")
    assert len(server.requests) == 2


# ---- run creation keeps one idempotency key across its retries


def test_run_creation_is_retried_with_the_same_key() -> None:
    server = Server(
        httpx.ConnectError("refused"), failure(503), reply(202, example("RunQueuedExample"))
    )
    run = timed_client(server, FakeTime()).runs.create("wf_1", input={"customer_name": "Alex"})
    keys = {request.headers["idempotency-key"] for request in server.requests}
    assert run.status == "queued" and len(server.requests) == 3 and len(keys) == 1
    uuid.UUID(keys.pop())


def test_separate_calls_get_separate_keys() -> None:
    server = Server(
        reply(202, example("RunQueuedExample")), reply(202, example("RunQueuedExample"))
    )
    client = timed_client(server, FakeTime())
    client.runs.create("wf_1", input={})
    client.runs.create("wf_1", input={})
    assert (
        server.requests[0].headers["idempotency-key"]
        != server.requests[1].headers["idempotency-key"]
    )


def test_your_own_key_is_used_on_every_try() -> None:
    server = Server(failure(503), reply(202, example("RunQueuedExample")))
    timed_client(server, FakeTime()).runs.create("wf_1", input={}, idempotency_key="mine-001")
    assert [r.headers["idempotency-key"] for r in server.requests] == ["mine-001", "mine-001"]


# ---- anything that could create a duplicate is retried only on 429


def _create(client: DoaiaClient) -> Any:
    return client.workflows.create(
        name="x",
        steps=[ai_generate("g", prompt=ref("input.a"))],
        outputs={"o": ref("steps.g.output.text")},
        input_schema={"type": "object", "properties": {"a": {"type": "string"}}},
    )


MUTATIONS = {
    "create workflow": (_create, 201, "WorkflowExample"),
    "update workflow": (lambda c: c.workflows.update("wf_1", name="y"), 200, "WorkflowExample"),
    "cancel run": (lambda c: c.runs.cancel("run_1"), 202, "RunCancelRequestedExample"),
    "retry run": (lambda c: c.runs.retry("run_1"), 202, "RunRetryExample"),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_a_mutation_is_retried_when_the_server_says_it_did_nothing(name: str) -> None:
    call, status, body = MUTATIONS[name]
    clock = FakeTime()
    server = Server(
        reply(429, error_example("TooManyRequests"), {"Retry-After": "1"}),
        reply(status, example(body)),
    )
    call(timed_client(server, clock))
    assert len(server.requests) == 2 and clock.sleeps == [1.0]


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_a_mutation_is_not_retried_after_a_server_error(name: str) -> None:
    call = MUTATIONS[name][0]
    server = Server(failure(503), failure(503))
    with pytest.raises(ServerError):
        call(timed_client(server, FakeTime()))
    assert len(server.requests) == 1


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_a_mutation_is_not_retried_after_a_network_failure(name: str) -> None:
    call = MUTATIONS[name][0]
    server = Server(httpx.ConnectError("refused"), httpx.ConnectError("refused"))
    with pytest.raises(DoaiaConnectionError):
        call(timed_client(server, FakeTime()))
    assert len(server.requests) == 1


def test_a_bad_request_is_an_error_and_stays_one_request() -> None:
    server = Server(failure(400))
    with pytest.raises(InvalidRequestError):
        timed_client(server, FakeTime()).runs.cancel("run_1")
    assert len(server.requests) == 1
