from doaia_mock.api import MockApi
from doaia_mock.clock import FakeClock
from doaia_mock.http import HttpResponse

from .helpers import call, error_code, get_run, make_world, new_workflow, scenario, start


def cancel(api: MockApi, run_id: str) -> HttpResponse:
    return call(api, "POST", f"/v1/runs/{run_id}/cancel")


def retry(api: MockApi, run_id: str, headers: dict[str, str] | None = None) -> HttpResponse:
    return call(api, "POST", f"/v1/runs/{run_id}/retry", headers=headers)


def failed_run(api: MockApi, clock: FakeClock, workflow: str) -> str:
    run_id = start(api, workflow, scenario("fail-step=tidy_welcome")).body["id"]
    clock.advance(3)
    assert get_run(api, run_id)["status"] == "failed"
    return str(run_id)


# ---- cancel


def test_cancel_is_accepted_but_not_yet_complete() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    response = cancel(api, run_id)
    assert response.status == 202
    assert (
        response.body["status"] == "queued"
        and response.body["cancel_requested_at"] == "2026-01-02T00:00:00Z"
    )
    clock.advance(1)
    final = get_run(api, run_id)
    assert final["status"] == "cancelled" and final["started_at"] is None
    assert final["completed_at"] == "2026-01-02T00:00:01Z"


def test_cancel_a_running_run() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    clock.advance(1.5)
    assert cancel(api, run_id).body["status"] == "running"
    clock.advance(1)
    final = get_run(api, run_id)
    assert final["status"] == "cancelled" and final["started_at"] == "2026-01-02T00:00:01Z"


def test_cancel_twice_while_pending_is_still_202() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    first = cancel(api, run_id).body["cancel_requested_at"]
    clock.advance(0.5)
    second = cancel(api, run_id)
    assert second.status == 202 and second.body["cancel_requested_at"] == first


def test_a_run_that_finishes_before_the_cancel_lands_is_not_cancelled() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    clock.advance(2.5)
    assert cancel(api, run_id).status == 202
    clock.advance(5)
    run = get_run(api, run_id)
    assert run["status"] == "succeeded" and run["cancel_requested_at"] is not None


def test_cancel_after_a_terminal_state_is_409() -> None:
    api, clock = make_world(enable_test_controls=True)
    workflow = new_workflow(api)
    done = start(api, workflow).body["id"]
    failed = start(api, workflow, scenario("fail-step=generate_welcome")).body["id"]
    cancelled = start(api, workflow).body["id"]
    cancel(api, cancelled)
    clock.advance(10)
    for run_id in (done, failed, cancelled):
        response = cancel(api, run_id)
        assert response.status == 409 and error_code(response) == "INVALID_STATE", run_id


# ---- retry


def test_retry_creates_a_new_run_and_keeps_the_original() -> None:
    api, clock = make_world(enable_test_controls=True)
    workflow = new_workflow(api)
    original = failed_run(api, clock, workflow)
    response = retry(api, original)
    assert response.status == 202
    again = response.body
    assert (
        again["id"] != original and again["attempt"] == 2 and again["original_run_id"] == original
    )
    assert again["status"] == "queued" and again["execution_mode"] == "async"
    assert again["workflow_id"] == workflow and again["workflow_version"] == 1
    untouched = get_run(api, original)
    assert (
        untouched["status"] == "failed"
        and untouched["attempt"] == 1
        and untouched["original_run_id"] is None
    )
    clock.advance(3)
    assert get_run(api, again["id"])["status"] == "succeeded"


def test_retry_reuses_the_original_input_and_version() -> None:
    api, clock = make_world(enable_test_controls=True)
    workflow = new_workflow(api)
    original = failed_run(api, clock, workflow)
    call(api, "PATCH", f"/v1/workflows/{workflow}", {"name": "Edited"})
    again = retry(api, original).body["id"]
    clock.advance(3)
    assert get_run(api, again)["workflow_version"] == 1
    results = call(api, "GET", f"/v1/runs/{again}/results")
    assert results.body["result"]["welcome_message"].endswith("Alex")


def test_only_failed_runs_can_be_retried() -> None:
    api, clock = make_world()
    workflow = new_workflow(api)
    running = start(api, workflow).body["id"]
    for _ in range(2):
        response = retry(api, running)
        assert response.status == 409 and error_code(response) == "INVALID_STATE"
    clock.advance(5)
    assert retry(api, running).status == 409
    cancelled = start(api, workflow).body["id"]
    cancel(api, cancelled)
    clock.advance(5)
    assert retry(api, cancelled).status == 409


def test_a_run_can_only_be_retried_once() -> None:
    api, clock = make_world(enable_test_controls=True)
    original = failed_run(api, clock, new_workflow(api))
    assert retry(api, original).status == 202
    second = retry(api, original)
    assert second.status == 409 and "already retried" in second.body["error"]["message"]


def test_attempts_chain_back_to_the_first_run() -> None:
    api, clock = make_world(enable_test_controls=True)
    first = failed_run(api, clock, new_workflow(api))
    second = retry(api, first, scenario("fail-step=tidy_welcome")).body
    clock.advance(3)
    assert get_run(api, second["id"])["status"] == "failed"
    third = retry(api, second["id"]).body
    assert second["attempt"] == 2 and third["attempt"] == 3
    assert second["original_run_id"] == first and third["original_run_id"] == first


def test_retry_is_refused_when_the_workflow_is_archived() -> None:
    api, clock = make_world(enable_test_controls=True)
    workflow = new_workflow(api)
    original = failed_run(api, clock, workflow)
    call(api, "DELETE", f"/v1/workflows/{workflow}")
    response = retry(api, original)
    assert response.status == 409 and error_code(response) == "INVALID_STATE"
