import copy
from typing import Any

import pytest

from doaia import NotFoundError, Run, RunWaitTimeoutError

from .fakes import FakeTime, Server, reply, timed_client
from .spec import error_example, example


def run_in(status: str, **changes: Any) -> dict[str, Any]:
    body = copy.deepcopy(example("RunQueuedExample"))
    body["status"] = status
    body.update(changes)
    return body


QUEUED = run_in("queued")
RUNNING = run_in("running", started_at="2026-11-22T18:15:01Z")
SUCCEEDED = run_in(
    "succeeded", started_at="2026-11-22T18:15:01Z", completed_at="2026-11-22T18:15:04Z"
)


def test_wait_returns_the_run_once_it_has_finished() -> None:
    clock = FakeTime()
    server = Server(reply(200, QUEUED), reply(200, RUNNING), reply(200, SUCCEEDED))
    run = timed_client(server, clock).runs.wait("run_01JXYZ123")
    assert isinstance(run, Run) and run.status == "succeeded"
    assert len(server.requests) == 3 and clock.sleeps == [1.0, 1.0]
    assert all(
        r.method == "GET" and r.url.path == "/v1/runs/run_01JXYZ123" for r in server.requests
    )


def test_wait_checks_at_the_interval_it_was_given() -> None:
    clock = FakeTime()
    server = Server(reply(200, QUEUED), reply(200, QUEUED), reply(200, SUCCEEDED))
    timed_client(server, clock).runs.wait("run_1", poll_interval=0.25)
    assert clock.sleeps == [0.25, 0.25]


def test_a_run_that_is_already_finished_costs_one_request() -> None:
    clock = FakeTime()
    server = Server(reply(200, SUCCEEDED))
    timed_client(server, clock).runs.wait("run_1")
    assert len(server.requests) == 1 and clock.sleeps == []


def test_a_failed_run_is_returned_not_raised() -> None:
    server = Server(reply(200, example("RunFailedExample")))
    run = timed_client(server, FakeTime()).runs.wait("run_01JXYZ150")
    assert run.status == "failed" and run.failure is not None and run.failure.code == "STEP_FAILED"


def test_a_cancelled_run_is_returned_too() -> None:
    cancelled = run_in(
        "cancelled", completed_at="2026-11-22T18:15:03Z", cancel_requested_at="2026-11-22T18:15:02Z"
    )
    run = timed_client(Server(reply(200, cancelled)), FakeTime()).runs.wait("run_1")
    assert run.status == "cancelled"


def test_a_cancel_that_was_only_requested_is_not_the_end() -> None:
    pending = example("RunCancelRequestedExample")
    cancelled = run_in(
        "cancelled",
        completed_at="2026-11-22T18:15:04Z",
        cancel_requested_at=pending["cancel_requested_at"],
    )
    clock = FakeTime()
    server = Server(reply(200, pending), reply(200, cancelled))
    run = timed_client(server, clock).runs.wait("run_1")
    assert run.status == "cancelled" and len(server.requests) == 2


def test_wait_gives_up_at_the_deadline_and_reports_what_it_last_saw() -> None:
    clock = FakeTime()
    server = Server(*[reply(200, QUEUED) for _ in range(4)])
    with pytest.raises(RunWaitTimeoutError) as caught:
        timed_client(server, clock).runs.wait("run_9", timeout=3, poll_interval=1)
    assert caught.value.run is not None and caught.value.run.status == "queued"
    assert caught.value.timeout == 3 and "run_9" in str(caught.value)
    assert len(server.requests) == 4 and clock.sleeps == [1.0, 1.0, 1.0]


def test_the_last_wait_is_cut_short_so_the_deadline_is_not_overshot() -> None:
    clock = FakeTime()
    server = Server(*[reply(200, QUEUED) for _ in range(4)])
    with pytest.raises(RunWaitTimeoutError):
        timed_client(server, clock).runs.wait("run_1", timeout=2.5, poll_interval=1)
    assert clock.sleeps == [1.0, 1.0, 0.5] and clock.now == 2.5


def test_errors_from_the_server_are_raised_not_swallowed() -> None:
    server = Server(reply(200, QUEUED), reply(404, error_example("NotFound")))
    with pytest.raises(NotFoundError):
        timed_client(server, FakeTime()).runs.wait("run_1")


@pytest.mark.parametrize(("timeout", "interval"), [(0, 1), (-5, 1), (10, 0), (10, -1)])
def test_a_deadline_or_interval_that_makes_no_sense_is_refused(
    timeout: float, interval: float
) -> None:
    server = Server()
    with pytest.raises(ValueError, match="greater than zero"):
        timed_client(server, FakeTime()).runs.wait("run_1", timeout=timeout, poll_interval=interval)
    assert server.requests == []


def test_create_and_wait_starts_the_run_and_waits_for_it() -> None:
    clock = FakeTime()
    server = Server(reply(202, QUEUED), reply(200, RUNNING), reply(200, SUCCEEDED))
    run = timed_client(server, clock).runs.create_and_wait(
        "wf_customer_onboarding", input={"customer_name": "Alex"}, idempotency_key="onb-1"
    )
    assert run.status == "succeeded"
    assert [r.method for r in server.requests] == ["POST", "GET", "GET"]
    assert server.requests[0].url.path == "/v1/workflows/wf_customer_onboarding/runs"
    assert server.requests[0].headers["idempotency-key"] == "onb-1"
    assert server.requests[1].url.path == "/v1/runs/run_01JXYZ123"


def test_create_and_wait_does_not_poll_a_run_that_is_already_finished() -> None:
    server = Server(reply(202, SUCCEEDED))
    run = timed_client(server, FakeTime()).runs.create_and_wait("wf_1", input={})
    assert run.status == "succeeded" and len(server.requests) == 1


def test_create_and_wait_passes_the_deadline_on() -> None:
    server = Server(reply(202, QUEUED), reply(200, QUEUED), reply(200, QUEUED))
    with pytest.raises(RunWaitTimeoutError):
        timed_client(server, FakeTime()).runs.create_and_wait(
            "wf_1", input={}, timeout=1, poll_interval=1
        )
